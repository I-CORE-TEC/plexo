import { expect, test } from "@playwright/test";

import { abrirSesion, paso, pasoActual, tomarDeLaBandeja } from "./guardia/apoyo.js";
import { elegirOpcion, opcionesDe } from "./helpers/combobox";

/**
 * Aceptación E2E del recorrido clínico de Guardia (#5).
 *
 * UN paciente, creado por esta corrida, camina por la interfaz real:
 *
 *   admisión → triage (prioridad) → fila y box (llamada, vuelta a la cola) →
 *   conducta (derivar a Cardiología) → estudio a Laboratorio → retorno del
 *   resultado → internación (cama asignada)
 *
 * Cada paso afirma el EFECTO —prioridad que se ve, box al que se llamó, estado
 * del caso, a quién le toca el paso siguiente—, no sólo que un botón existe. Si
 * algo se rompe, el mensaje arranca con «[Guardia E2E · paso N · nombre]».
 *
 * No hay skips ni precondiciones implícitas: la base la deja en estado conocido
 * e2e/guardia/setup.js, y una precondición faltante falla ahí, con su motivo.
 */

// Cada corrida crea SU paciente: el sufijo sale del reloj, no de la base.
const SUFIJO = Date.now().toString(36).toUpperCase();
const PACIENTE = { nombre: "Aceptacion", apellido: `Guardia${SUFIJO}`, documento: String(Date.now()).slice(-8) };
const NOMBRE = `${PACIENTE.nombre} ${PACIENTE.apellido}`;
const ESTUDIO = `Troponinas ${SUFIJO}`;

/** El valor de una fila «Prioridad · …» de la ficha del caso. */
const prioridadDeLaFicha = (page) => page.locator("dt", { hasText: /^Prioridad$/ }).locator("xpath=following-sibling::dd[1]");
/** La fila de la fila de espera que corresponde al paciente de la corrida. */
const filaDelPaciente = (page) => page.locator("ul li", { hasText: PACIENTE.apellido });
/** La tarjeta de un consultorio, por su nombre. */
const consultorio = (page, nombre) => page.locator("div.rounded-md", { has: page.getByText(nombre, { exact: true }) }).filter({ has: page.locator("text=/Llamar siguiente|Ocupado/") });

test("Guardia: admisión, triage, fila, conducta, estudio, retorno e internación", async ({ browser }) => {
  const contextos = [];
  const como = async (actor) => {
    const s = await abrirSesion(browser, actor);
    contextos.push(s.context);
    return s.page;
  };
  const caso = {}; // ids de los casos que va generando el recorrido

  try {
    // ------------------------------------------------------------------ 1
    await paso(1, "Admisión", async () => {
      const page = await como("admision");
      await page.goto("/bandeja");
      await page.getByRole("button", { name: "Nuevo caso" }).click();
      await page.getByPlaceholder("Nombre, apellido o documento…").fill(NOMBRE);
      await page.getByRole("button", { name: "+ Crear nuevo" }).click();
      await page.getByRole("textbox", { name: "Nombre *" }).fill(PACIENTE.nombre);
      await page.getByRole("textbox", { name: "Apellido", exact: true }).fill(PACIENTE.apellido);
      await page.getByRole("textbox", { name: "Documento", exact: true }).fill(PACIENTE.documento);
      await page.getByRole("button", { name: "Crear y continuar" }).click();
      await expect(page.getByText(`Doc. ${PACIENTE.documento}`), "el paciente nuevo no quedó elegido").toBeVisible();

      const flujo = page.getByLabel("Flujo *");
      const opcionFlujo = (await opcionesDe(flujo)).find((o) => o.label.includes("Ingreso a Guardia"));
      await elegirOpcion(flujo, { value: opcionFlujo.value });
      await page.getByRole("button", { name: "Crear e iniciar" }).click();
      await page.waitForURL(/\/casos\/\d+/);
      caso.guardia = Number(page.url().match(/\/casos\/(\d+)/)[1]);

      await expect(pasoActual(page, "Admisión administrativa"), "el caso nuevo no arrancó en la admisión").toBeVisible();
      await expect(prioridadDeLaFicha(page), "un ingreso recién admitido tiene prioridad normal").toHaveText("Normal");

      await page.getByRole("textbox", { name: "Motivo de consulta *" }).fill("Dolor torácico opresivo de 40 minutos");
      await elegirOpcion(page.getByRole("combobox", { name: "Forma de llegada" }), "Ambulancia");
      await page.getByRole("button", { name: "Completar y avanzar" }).click();

      // El caso pasó a enfermería: el administrativo ya no puede operarlo.
      await expect(page.getByText("Este paso lo realiza"), "tras la admisión el paso debe quedar en manos de enfermería").toBeVisible();
      await expect(page.getByText("Enfermería de triage").first()).toBeVisible();
    });

    // ------------------------------------------------------------------ 2
    await paso(2, "Triage fija la prioridad", async () => {
      const page = await como("enfermeria");
      await tomarDeLaBandeja(page, PACIENTE.apellido);
      await expect(pasoActual(page, "Triage de enfermería")).toBeVisible();
      await expect(prioridadDeLaFicha(page), "antes del triage la prioridad es normal").toHaveText("Normal");

      await elegirOpcion(page.getByRole("combobox", { name: "Nivel de triage *" }), "Rojo - Emergencia");
      await page.getByRole("spinbutton", { name: /Frecuencia cardíaca/ }).fill("118");
      await page.getByRole("button", { name: "Completar y avanzar" }).click();

      // Rojo → urgente: lo dice la ficha, la insignia y la bandeja.
      await expect(prioridadDeLaFicha(page), "el triage Rojo debía dejar el caso en prioridad Urgente").toHaveText("Urgente");
      await expect(page.getByText("sala de espera").first(), "tras el triage el paciente debía quedar en la sala de espera").toBeVisible();

      await page.goto("/bandeja?bandeja=todos");
      const fila = page.getByRole("row", { name: new RegExp(PACIENTE.apellido) });
      await expect(fila, "la bandeja no muestra el caso con prioridad Urgente y en Sala de espera").toContainText("Urgente");
      await expect(fila).toContainText("Sala de espera");
    });

    // ------------------------------------------------------------------ 3
    const medico = await como("medico");
    await paso(3, "Fila y box: llamada y vuelta a la cola", async () => {
      await medico.goto("/filas");
      await expect(medico.getByRole("heading", { name: "Fila de espera" })).toBeVisible();
      const fila = filaDelPaciente(medico);
      await expect(fila, "el paciente triado no aparece en la fila de Guardia").toBeVisible();
      await expect(fila.getByText("urgente"), "en la fila el paciente Rojo debía figurar como urgente").toBeVisible();
      await expect(fila.getByText(/^1$/), "el único paciente en espera debía ir primero").toBeVisible();

      await consultorio(medico, "Consultorio 1").getByRole("button", { name: /Llamar siguiente/ }).click();
      await medico.waitForURL(new RegExp(`/casos/${caso.guardia}$`));
      await expect(medico.getByText(/Paciente llamado a/), "llamar debía dejar al paciente «llamado»").toContainText("Consultorio 1");

      // Con el paciente adentro, la fila queda vacía y el box figura ocupado.
      await medico.goto("/filas");
      await expect(medico.getByText("La fila está vacía"), "el paciente llamado debía salir de la cola").toBeVisible();
      await expect(consultorio(medico, "Consultorio 1"), "Consultorio 1 debía figurar ocupado por el paciente").toContainText(`Ocupado · ${NOMBRE}`);

      // No se presentó a tiempo: vuelve a su lugar en la cola y el box se libera.
      await medico.goto(`/casos/${caso.guardia}`);
      await medico.getByRole("button", { name: "Volver a la cola" }).click();
      await medico.goto("/filas");
      await expect(filaDelPaciente(medico), "«Volver a la cola» debía reubicar al paciente en la fila").toBeVisible();
      await expect(consultorio(medico, "Consultorio 1"), "al volver a la cola el box debía quedar libre").toContainText("Llamar siguiente");
      await expect(filaDelPaciente(medico).getByText("urgente"), "la prioridad se perdió al volver a la cola").toBeVisible();

      await consultorio(medico, "Consultorio 2").getByRole("button", { name: /Llamar siguiente/ }).click();
      await medico.waitForURL(new RegExp(`/casos/${caso.guardia}$`));
      await expect(medico.getByText(/Paciente llamado a/)).toContainText("Consultorio 2");
    });

    // ------------------------------------------------------------------ 4
    await paso(4, "Conducta: derivar a Cardiología", async () => {
      await medico.getByRole("textbox", { name: "Título de la atención" }).fill("Atención de guardia");
      await medico.getByRole("textbox", { name: "Evolución / observaciones" }).fill("Dolor torácico, ECG con cambios.");
      await medico.getByRole("button", { name: "Registrar sin firmar y avanzar" }).click();
      await expect(pasoActual(medico, "Conducta médica"), "tras la atención el caso debía pasar a la conducta médica").toBeVisible();

      await medico.getByRole("textbox", { name: "Diagnóstico presuntivo *" }).fill("Síndrome coronario agudo");
      await elegirOpcion(medico.getByRole("combobox", { name: "Conducta *" }), "Derivar a especialidad");
      await elegirOpcion(medico.getByRole("combobox", { name: "Especialidad de derivación" }), "Cardiología");
      await medico.getByRole("button", { name: "Completar y avanzar" }).click();

      await expect(medico.getByText("Caso cerrado"), "derivar debía cerrar el ingreso de Guardia").toBeVisible();
      const derivado = medico.getByRole("button", { name: /Derivado a/ });
      await expect(derivado, "no figura la derivación a Atención cardiológica").toContainText("Atención cardiológica");
      await derivado.click();
      await medico.waitForURL(/\/casos\/\d+/);
      caso.cardio = Number(medico.url().match(/\/casos\/(\d+)/)[1]);
      expect(caso.cardio, "el caso derivado debía ser otro").not.toBe(caso.guardia);
    });

    // ------------------------------------------------------------------ 5
    const cardiologo = await como("cardiologo");
    await paso(5, "Cardiología: llamada y estudio a Laboratorio", async () => {
      await cardiologo.goto("/filas");
      const fila = filaDelPaciente(cardiologo);
      await expect(fila, "el paciente derivado no llegó a la fila de Cardiología").toBeVisible();
      await expect(fila.getByText("urgente"), "la prioridad urgente se perdió en la derivación").toBeVisible();
      await consultorio(cardiologo, "Box 1").getByRole("button", { name: /Llamar siguiente/ }).click();
      await cardiologo.waitForURL(new RegExp(`/casos/${caso.cardio}$`));
      await expect(cardiologo.getByText(/Paciente llamado a/)).toContainText("Box 1");

      await cardiologo.getByPlaceholder("Ej.: Radiografía de tórax").fill(ESTUDIO);
      await elegirOpcion(cardiologo.getByRole("combobox", { name: "Destino del estudio" }), { label: "Derivar a Laboratorio (el caso espera la vuelta)" });
      await cardiologo.getByRole("button", { name: "Solicitar", exact: true }).click();
      await expect(cardiologo.getByText("esperando el resultado de un estudio"), "pedir el estudio debía dejar el caso esperando").toBeVisible();
    });

    // ------------------------------------------------------------------ 6
    await paso(6, "Laboratorio: resultado alterado", async () => {
      const page = await como("laboratorio");
      await tomarDeLaBandeja(page, PACIENTE.apellido);
      await expect(pasoActual(page, "Toma de muestra")).toBeVisible();
      await elegirOpcion(page.getByRole("combobox", { name: "Tipo de muestra *" }), "Sangre");
      await page.getByRole("button", { name: "Completar y avanzar" }).click();

      await expect(pasoActual(page, "Procesamiento e informe")).toBeVisible();
      await expect(page.getByText(ESTUDIO, { exact: true }), "el laboratorio no ve el estudio que se pidió").toBeVisible();
      await elegirOpcion(page.getByRole("combobox", { name: "Resultado del estudio" }), "alterado");
      await page.getByRole("button", { name: "Registrar sin firmar y cerrar paso" }).click();
      await expect(page.getByText("Caso cerrado"), "informar el resultado debía cerrar el caso de laboratorio").toBeVisible();
    });

    // ------------------------------------------------------------------ 7
    await paso(7, "Retorno: el resultado vuelve a Cardiología", async () => {
      await cardiologo.goto(`/casos/${caso.cardio}`);
      await expect(cardiologo.getByText("esperando el resultado de un estudio"), "el caso de Cardiología debía seguir su atención al volver el estudio").toBeHidden();
      const estudio = cardiologo.locator("li.justify-between", { hasText: ESTUDIO });
      await expect(estudio, "el resultado del estudio no volvió al médico que lo pidió").toContainText("Alterado");
      await expect(estudio).toContainText("realizado");

      await cardiologo.getByRole("textbox", { name: "Título de la atención" }).fill("Control con resultado");
      await cardiologo.getByRole("button", { name: "Registrar sin firmar y avanzar" }).click();
      await expect(pasoActual(cardiologo, "Conducta")).toBeVisible();
    });

    // ------------------------------------------------------------------ 8
    await paso(8, "Internación: cama asignada", async () => {
      await cardiologo.getByRole("textbox", { name: "Diagnóstico *" }).fill("Infarto sin elevación del ST");
      await elegirOpcion(cardiologo.getByRole("combobox", { name: "Disposición *" }), "Internación");
      await cardiologo.getByRole("button", { name: "Completar y avanzar" }).click();
      await expect(cardiologo.getByText("Caso cerrado"), "decidir la internación debía cerrar el caso de Cardiología").toBeVisible();
      await expect(cardiologo.getByRole("button", { name: /Derivado a.*Internación/ }), "no figura la derivación a Internación").toBeVisible();

      const page = await como("internacion");
      await tomarDeLaBandeja(page, PACIENTE.apellido);
      await expect(pasoActual(page, "Asignar cama")).toBeVisible();
      await expect(page.getByText(/Hay \d+ camas? libres? en el sector/)).toBeVisible();
      await page.getByRole("button", { name: /^1\d\d\s*Clínica médica$/ }).first().click();
      await expect(page.getByText(/Internado en la cama/), "asignar una cama debía confirmar la internación").toBeVisible();
      await expect(pasoActual(page, "Evolución médica"), "con la cama asignada el caso debía pasar a la evolución médica").toBeVisible();
      await expect(page.getByRole("heading", { name: "INTERNACIÓN" }), "el caso internado debía mostrar su cama").toBeVisible();
    });
  } finally {
    for (const c of contextos) await c.close();
  }
});
