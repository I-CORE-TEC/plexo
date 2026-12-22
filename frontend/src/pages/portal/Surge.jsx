import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { mensajePortal, portal } from "@/api/portal";

import { Alerta, Exito } from "./comun";
import { Boton, Cabecera, Campo, CLASE_CAMPO, Tarjeta } from "./ui";

export function Surge() {
  const [documento, setDocumento] = useState("");
  const [numero, setNumero] = useState("");
  const ingreso = useMutation({
    mutationFn: () => portal.post("/surge/ingreso/", { documento, numero_afiliado: numero }),
  });

  function validar(evento) {
    evento.preventDefault();
    ingreso.mutate();
  }

  return <div className="space-y-4">
    <Cabecera titulo="Solicitudes de cobertura" atras="/mi/inicio">
      Ingresá los datos de tu afiliación para validarla con tu obra social.
    </Cabecera>
    <Tarjeta className="p-4">
      <form onSubmit={validar} className="space-y-4">
        <Campo etiqueta="DNI">
          <input className={CLASE_CAMPO} inputMode="numeric" value={documento} pattern="[0-9. ]+"
            required maxLength={30} disabled={ingreso.isPending} onChange={(e) => {
              setDocumento(e.target.value);
              ingreso.reset();
            }} />
        </Campo>
        <Campo etiqueta="Número de afiliado">
          <input className={CLASE_CAMPO} value={numero} required maxLength={80} disabled={ingreso.isPending}
            onChange={(e) => {
              setNumero(e.target.value);
              ingreso.reset();
            }} />
        </Campo>
        {ingreso.isError && <Alerta>{ingreso.error.status === 429
          ? "Alcanzaste el límite de intentos. Volvé a intentar más tarde."
          : mensajePortal(ingreso.error, "No pudimos validar tu afiliación.")}</Alerta>}
        {ingreso.isSuccess && <Exito>Afiliación activa en {ingreso.data.financiador}.</Exito>}
        <Boton type="submit" disabled={ingreso.isPending}>{ingreso.isPending ? "Validando…" : "Validar afiliación"}</Boton>
      </form>
    </Tarjeta>
  </div>;
}
