"""
Carga VOLUMEN e HISTORIA sobre el escenario de guardia (ver `seed_guardia`).

`seed_guardia` construye la estructura —áreas, staff, grupos, boxes, formularios y
los 8 flujos publicados— pero **borra los casos y no crea ninguno**. Sin casos, la
bandeja, las filas, la pantalla de llamados y el tablero se ven vacíos: no se puede
demostrar el sistema ni diseñar contra él (no hay densidad, ni tablas largas, ni
curvas). Este comando llena ese hueco.

Cómo funciona
-------------
Los casos **se recorren con el motor real** (`apps.casos.motor`), no se inventan
filas en la base. Eso garantiza que los datos sean coherentes: cada caso tiene su
trazabilidad, sus valores de campo, sus ítems de fila, su historia clínica y sus
derivaciones tal como los habría dejado la operación real.

El problema de hacerlo así es que todo quedaría fechado *ahora*. Por eso el
recorrido lleva un **reloj propio** (`Reloj`): cada acción del motor avanza el reloj
una cantidad de minutos plausible y, al terminar, los objetos creados en ese tramo
se refechan con `.update()` (que no dispara `auto_now_add` / `auto_now`).

Eso es lo que hace que el tablero muestre métricas reales, porque las calcula así:
    espera     = ItemFila.llamado_at − ingreso
    atención   = ItemFila.atendido_at − llamado_at
    resolución = Caso.actualizado − Caso.creado

Determinista: con la misma `--semilla` produce exactamente los mismos datos, así la
demo se puede resetear y queda idéntica.

También deja lo que depende de esos turnos y esas colas: un bloqueo de agenda que
pisa turnos ya dados y el token de la pantalla pública de llamados de cada cola
con pacientes. Requiere `ENTORNO` distinto de `produccion`.

    python manage.py seed_volumen --rehacer     # reset completo de la demo (un comando)
    python manage.py seed_volumen               # agrega volumen al escenario existente
    python manage.py seed_volumen --casos 500 --dias 120
"""
import random
import secrets
import unicodedata
from datetime import datetime, time, timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.casos import motor
from apps.casos.models import Caso, EventoCaso, ItemFila, Notificacion
from apps.demo.entorno import exigir_entorno_de_prueba
from apps.flujos.models import Flujo, Nodo, VersionFlujo
from apps.formularios.models import Campo, Formulario
from apps.instituciones.models import Area, Box, Cama, EstadiaCama, Institucion
from apps.registros import integridad
from apps.registros.models import Ciudadano, EntradaHistoria, Estudio, HistoriaClinica, Receta

# --------------------------------------------------------------------------- #
# Padrón de pacientes
# --------------------------------------------------------------------------- #
NOMBRES_F = [
    "María", "Ana", "Lucía", "Sofía", "Valentina", "Camila", "Carmen", "Rosa",
    "Julieta", "Florencia", "Mercedes", "Beatriz", "Norma", "Silvia", "Gabriela",
    "Marta", "Elena", "Paula", "Daniela", "Verónica",
]
NOMBRES_M = [
    "Juan", "Carlos", "Jorge", "Miguel", "Roberto", "Luis", "Diego", "Martín",
    "Alberto", "Héctor", "Rubén", "Sergio", "Fernando", "Ricardo", "Osvaldo",
    "Matías", "Nicolás", "Facundo", "Gustavo", "Raúl",
]
APELLIDOS = [
    "González", "Rodríguez", "Fernández", "López", "Martínez", "Pérez", "Gómez",
    "Sánchez", "Romero", "Díaz", "Álvarez", "Torres", "Ruiz", "Ramírez", "Flores",
    "Benítez", "Acosta", "Medina", "Herrera", "Aguirre", "Sosa", "Giménez",
    "Molina", "Silva", "Castro", "Ortiz", "Núñez", "Luna", "Cabrera", "Rojas",
    "Vega", "Quiroga", "Ledesma", "Villalba", "Peralta", "Ojeda", "Maldonado",
    "Figueroa", "Suárez", "Escobar",
]
OBRAS_SOCIALES = [
    "PAMI", "IOMA", "OSDE", "Swiss Medical", "OSECAC", "Galeno", "Medifé",
    "Sancor Salud", "Unión Personal", "", "", "",  # sin cobertura: ~25 %
]
ALERGIAS = [
    "", "", "", "", "Penicilina", "AINEs", "Iodo", "Látex", "Sulfamidas",
    "Polen / ácaros",
]
CONDICIONES = [
    "", "", "", "Hipertensión arterial", "Diabetes tipo 2", "Asma",
    "Hipotiroidismo", "EPOC", "Insuficiencia cardíaca", "Artrosis",
    "Hipertensión arterial · Diabetes tipo 2", "Anticoagulado (dicumarínicos)",
]

MOTIVOS = [
    "Dolor abdominal de 6 horas de evolución, sin fiebre.",
    "Dolor torácico opresivo irradiado a brazo izquierdo.",
    "Caída de propia altura con dolor e impotencia funcional en muñeca derecha.",
    "Fiebre de 38.5 °C y odinofagia desde hace dos días.",
    "Cefalea intensa de comienzo súbito.",
    "Dificultad respiratoria progresiva en las últimas horas.",
    "Traumatismo de tobillo jugando al fútbol.",
    "Vómitos y diarrea desde anoche, sin sangre.",
    "Mareos y sensación de desvanecimiento al incorporarse.",
    "Corte en mano izquierda con elemento cortante, sangrado controlado.",
    "Crisis de angustia con palpitaciones y sensación de ahogo.",
    "Lumbalgia aguda tras esfuerzo, sin déficit motor.",
    "Descompensación de tensión arterial, registro 180/110.",
    "Convulsión tónico-clónica presenciada, ya recuperado.",
    "Herida contusa en cuero cabelludo por golpe con objeto romo.",
    "Dolor en fosa lumbar derecha con disuria.",
]
LLEGADAS = ["Ambulancia", "Por sus medios", "Derivado de otro centro"]
DOLOR = ["Sin dolor", "Leve", "Moderado", "Severo"]

# Distribución tipo Manchester (el nivel fija la prioridad del caso).
TRIAGE = [
    ("Rojo - Emergencia", 3),
    ("Naranja - Muy urgente", 10),
    ("Amarillo - Urgente", 27),
    ("Verde - Poco urgente", 42),
    ("Azul - No urgente", 18),
]
CONDUCTAS = [("Alta", 55), ("Derivar a especialidad", 25), ("Internación", 12), ("Observación", 8)]
ESPECIALIDADES = [("Traumatología", 35), ("Cardiología", 30), ("Salud mental", 20), ("Neurología", 15)]

DIAGNOSTICOS = [
    "Gastroenteritis aguda", "Faringitis aguda", "Contusión de partes blandas",
    "Cólico renal", "Crisis hipertensiva", "Lumbalgia mecánica", "Cefalea tensional",
    "Síndrome febril sin foco", "Esguince de tobillo grado I", "Angina inestable a descartar",
    "Crisis de ansiedad", "Herida cortante superficial", "Bronquitis aguda",
]
ESTUDIOS_LAB = ["Hemograma completo", "Troponinas", "Función renal", "Hepatograma", "Coagulograma"]
ESTUDIOS_IMG = ["Radiografía de tórax", "Radiografía de muñeca", "Ecografía abdominal", "TAC de cerebro"]
RECETAS = [
    "Ibuprofeno 400 mg — 1 comprimido cada 8 h por 3 días.",
    "Paracetamol 1 g — 1 comprimido cada 8 h si dolor o fiebre.",
    "Amoxicilina 500 mg — 1 comprimido cada 8 h por 7 días.",
    "Diclofenac 75 mg — 1 comprimido cada 12 h por 5 días.",
    "Omeprazol 20 mg — 1 comprimido en ayunas por 14 días.",
]
SECTORES = ["Clínica médica", "Terapia intensiva", "Unidad coronaria"]

# Puntos donde puede quedar detenido un caso en curso (para poblar bandejas y filas),
# con la antigüedad plausible del ingreso en minutos. Cuanto más temprano el paso, más
# reciente tiene que ser: un paciente esperando en la sala hace 30 horas no es creíble.
PARADAS = {
    "admision": (2, 40),        # recién llegó, todavía en el mostrador
    "triage": (10, 90),         # admitido, esperando a enfermería
    "sala": (20, 90),          # en la sala de espera
    "atencion": (40, 120),      # llamado a un box, en atención
    "conducta": (60, 150),      # atendido, falta cerrar la conducta
    "completo": (60, 180),      # cerró en guardia; sus derivaciones pueden seguir abiertas
}


def elegir(opciones, az=random):
    """Elige entre `[(valor, peso), …]`. `az` permite usar otra corriente de azar."""
    total = sum(p for _, p in opciones)
    r = az.uniform(0, total)
    acum = 0
    for valor, peso in opciones:
        acum += peso
        if r <= acum:
            return valor
    return opciones[-1][0]


def sin_tildes(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


class Reloj:
    """
    Tiempo simulado del recorrido de un caso.

    Tiene techo en «ahora» porque el recorrido consume más minutos simulados que
    los que el punto de detención tiene de ventana: un activo de «admisión»
    arranca en `ahora - 2..40 min` (ver `PARADAS`) y el paseo por el motor le
    suma varios pasos, así que se pasaba de la hora actual. El síntoma es un
    paciente que ingresó a la cola dentro de 75 minutos, y en la pantalla de
    llamados eso se lee como una espera negativa.
    """

    def __init__(self, t0, tope=None):
        self.t = t0
        self.tope = tope or timezone.now()

    def mas(self, minimo, maximo=None):
        avance = timedelta(minutes=random.randint(minimo, maximo if maximo is not None else minimo))
        self.t = min(self.t + avance, self.tope)
        return self.t


class Command(BaseCommand):
    help = "Genera pacientes y casos con historia sobre el escenario de guardia."

    def add_arguments(self, parser):
        parser.add_argument("--casos", type=int, default=300, help="Casos históricos, ya cerrados (por defecto 300).")
        parser.add_argument("--activos", type=int, default=42, help="Casos en curso, de las últimas horas (por defecto 42).")
        parser.add_argument("--pacientes", type=int, default=40, help="Pacientes del padrón (por defecto 40).")
        parser.add_argument("--dias", type=int, default=90, help="Ventana histórica hacia atrás (por defecto 90).")
        parser.add_argument("--semilla", type=int, default=2026, help="Semilla del azar (misma semilla = mismos datos).")
        parser.add_argument("--limpiar", action="store_true", help="Borra los casos existentes antes de generar.")
        parser.add_argument("--rehacer", action="store_true",
                            help="Corre seed_guardia primero: deja la demo impecable con un solo comando.")

    @transaction.atomic
    def handle(self, *args, **opciones):
        exigir_entorno_de_prueba("seed_volumen")
        random.seed(opciones["semilla"])
        # Corriente de azar SEPARADA para las fechas de ingreso.
        #
        # `_momento_de_ingreso` sortea por rechazo (descarta días según el peso
        # del día de la semana), así que consume una cantidad VARIABLE de números
        # según qué días caen en la ventana. Si saliera de la corriente principal,
        # correr el seed un martes y un miércoles desplazaría toda la secuencia
        # posterior y cambiaría hasta el total de casos — que fue exactamente lo
        # que pasó: 531 un día, 533 al siguiente, con la misma semilla.
        self.azar_fechas = random.Random(opciones["semilla"] + 1)

        if opciones["rehacer"]:
            call_command("seed_guardia", verbosity=0)
            # Si el demo tiene red, se rehace también.
            #
            # `seed_guardia` borra los casos, y con ellos se van los traslados
            # (cuelgan del caso de origen). El segundo establecimiento y la red
            # sobreviven, así que sin esto el reset dejaba una red configurada
            # con cero traslados: peor que las dos puntas, porque parece que la
            # función existe y no anda.
            self._rehacer_red = Institucion.objects.count() > 1
            self.stdout.write("Escenario de guardia recreado.")

        self.inst = Institucion.objects.filter(nombre="Hospital Central").first()
        if self.inst is None:
            raise CommandError("No existe «Hospital Central». Corré primero: python manage.py seed_guardia")

        self.ver_ingreso = (
            VersionFlujo.objects
            .filter(flujo__institucion=self.inst, flujo__titulo="Ingreso a Guardia",
                    estado=VersionFlujo.Estado.PUBLICADA)
            .first()
        )
        if self.ver_ingreso is None:
            raise CommandError("No hay una versión publicada de «Ingreso a Guardia». Corré: python manage.py seed_guardia")

        if opciones["limpiar"] or opciones["rehacer"]:
            self._limpiar()

        self._cargar_referencias()

        pacientes = self._crear_pacientes(opciones["pacientes"])
        self.stdout.write(f"Padrón: {len(pacientes)} pacientes.")

        # Cursor de sellado: los objetos con pk mayor a estos son "nuevos" y hay
        # que refecharlos. Se toma antes de generar para no tocar datos previos.
        self.cursor_evento = EventoCaso.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        self.cursor_entrada = EntradaHistoria.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        self.cursor_estadia = EstadiaCama.objects.order_by("-pk").values_list("pk", flat=True).first() or 0

        ahora = timezone.localtime()
        # Un caso solo puede quedar EN CURSO si es reciente: nadie espera tres meses
        # sentado en una sala. Sin este límite, el tablero informa demoras de 80 días.
        self.limite_cola = ahora - timedelta(hours=3)         # filas y estudios pendientes
        self.limite_internacion = ahora - timedelta(days=15)  # una internación sí dura días
        self.ventana_internados = ahora - timedelta(days=30)  # de dónde salen los internados de hoy

        hechos = {"cerrados": 0, "en_curso": 0, "derivados": 0, "estudios": 0, "internados": 0}

        # 1. Histórico: casos completos repartidos por toda la ventana. Alimentan el
        #    tablero (curvas, tiempos promedio) y la historia clínica.
        for i, t0 in enumerate(sorted(self._momento_de_ingreso(ahora, opciones["dias"])
                                      for _ in range(opciones["casos"]))):
            try:
                self._recorrer_ingreso(self._paciente_disponible(pacientes), t0, "completo", hechos)
            except motor.ErrorMotor as e:
                self.stderr.write(f"  histórico {i}: {e}")

        # 2. Ningún equipo sin trabajo: lo que el histórico dejó sin casos abiertos
        #    se completa con un ingreso reciente dirigido a esa área. Va ANTES de
        #    la carga viva, que ocupa todos los consultorios de la guardia: sin
        #    uno libre, a este ingreso no se lo podría atender.
        # La actividad reciente acompaña la carga viva: evitar un pico artificial
        # de hoy contra seis días sin actividad comparable.
        for dias_atras in range(1, min(7, opciones["dias"] + 1)):
            for _ in range(max(1, opciones["activos"] // 2 + dias_atras % 3)):
                t0 = ahora - timedelta(days=dias_atras, minutes=random.randint(30, 240))
                self._recorrer_ingreso(self._paciente_disponible(pacientes), t0, "completo", hechos,
                                       forzar={"conducta": "Alta"})
        self._asegurar_trabajo_por_area(pacientes, hechos, ahora)
        self._asegurar_pediatria(pacientes, hechos, ahora)

        # 3. Carga viva: lo que se ve al abrir la app. Se rota por las paradas (en vez
        #    de sortearlas) para garantizar que ninguna bandeja ni fila quede vacía, y
        #    cada una usa su propia ventana de antigüedad.
        paradas = list(PARADAS)
        for i in range(opciones["activos"]):
            parada = paradas[i % len(paradas)]
            t0 = ahora - timedelta(minutes=random.randint(*PARADAS[parada]))
            try:
                self._recorrer_ingreso(self._paciente_disponible(pacientes), t0, parada, hechos)
            except motor.ErrorMotor as e:
                self.stderr.write(f"  activo {i}: {e}")

        self._sellar_notificaciones(ahora)
        self._poner_al_dia_la_higiene()
        if getattr(self, "_rehacer_red", False):
            call_command("seed_red", verbosity=0)
        self._sembrar_turnos(pacientes, hechos)
        sellados = self._sellar_historias()
        consentimientos = self._sembrar_consentimientos(pacientes)
        contactos, comunicaciones = self._sembrar_comunicaciones(pacientes)
        self._dejar_consultorios_libres()
        self._ordenar_las_colas()
        bloqueo = self._bloqueo_de_agenda()
        pantallas = self._pantallas_de_llamados()

        activos = Caso.objects.filter(institucion=self.inst).exclude(
            estado__in=[Caso.Estado.CERRADO, Caso.Estado.CANCELADO]).count()
        en_cola = ItemFila.objects.filter(caso__institucion=self.inst, atendido=False).count()

        self.stdout.write(self.style.SUCCESS(
            f"\nVolumen cargado en «Hospital Central» ({opciones['dias']} días de historia):\n"
            f"  {Caso.objects.filter(institucion=self.inst).count()} casos en total "
            f"({hechos['cerrados']} cerrados · {hechos['en_curso']} en curso)\n"
            f"  {hechos['derivados']} derivaciones a especialidad · {hechos['estudios']} estudios "
            f"· {hechos['internados']} internaciones\n"
            f"  {activos} casos activos ahora · {en_cola} pacientes esperando en filas\n"
            f"  {EntradaHistoria.objects.count()} entradas de historia clínica "
            f"({sellados} selladas)\n"
            f"  {consentimientos} consentimientos de datos\n"
            f"  {contactos} contactos y {comunicaciones} consentimientos de comunicaciones\n"
            f"  {bloqueo}\n"
            f"  {len(pantallas)} pantallas de llamados: {', '.join(pantallas)}\n"
            f"\nReproducible: misma --semilla ({opciones['semilla']}) = mismos datos."
        ))

    def _asegurar_trabajo_por_area(self, pacientes, hechos, ahora):
        """
        Al menos un caso abierto en cada área con equipo propio.

        La carga viva rota por las paradas de la guardia, pero lo que llega a
        cada especialidad o a cada servicio de estudios depende del azar de las
        conductas: en una corrida Neurología o Laboratorio podían quedar sin un
        solo caso, y su profesional entraba a una bandeja vacía. Se completa con
        un ingreso de las últimas horas que la guardia deriva a esa área —o, para
        estudios, a Cardiología, que pide el estudio y lo deja pendiente—.
        """
        especialidades = [nombre for nombre, _ in ESPECIALIDADES]
        destinos = {
            **{nombre: {"dejar_en_fila": True} for nombre in especialidades},
            "Laboratorio": {"estudio": "laboratorio"},
            "Diagnóstico por imágenes": {"estudio": "imagenes"},
        }
        for nombre, forzar in destinos.items():
            area = self.areas.get(nombre)
            abiertos = Caso.objects.filter(area_actual=area).exclude(
                estado__in=[Caso.Estado.CERRADO, Caso.Estado.CANCELADO])
            if area is None or abiertos.exists():
                continue
            # Una especialidad deja al paciente en su propia fila. Un estudio lo
            # pide una especialidad que tenga un consultorio libre: sin él no se
            # lo puede atender, y los recientes que esperan un estudio los ocupan.
            if forzar.get("estudio"):
                candidatas = [e for e in especialidades if self._consultorio_libre(self.areas.get(e))]
            else:
                candidatas = [nombre]
            if not candidatas:
                self.stderr.write(f"  trabajo para {nombre}: ninguna especialidad con consultorio libre")
                continue
            t0 = ahora - timedelta(minutes=random.randint(90, 150))
            try:
                self._recorrer_ingreso(self._paciente_disponible(pacientes), t0, "completo", hechos, forzar={
                    "conducta": "Derivar a especialidad", "especialidad": candidatas[0], **forzar})
            except motor.ErrorMotor as e:
                self.stderr.write(f"  trabajo para {nombre}: {e}")

    def _paciente_disponible(self, pacientes):
        ocupados = set(Caso.objects.filter(institucion=self.inst).exclude(
            estado__in=Caso.ESTADOS_FINALIZADOS).values_list("ciudadano_id", flat=True))
        disponibles = [p for p in pacientes if p.pk not in ocupados]
        if not disponibles:
            disponibles = self._crear_pacientes(1)
            pacientes.extend(disponibles)
        return random.choice(disponibles)

    def _asegurar_pediatria(self, pacientes, hechos, ahora):
        if Cama.objects.filter(subarea__area__institucion=self.inst, subarea__nombre="Pediatría", caso__isnull=False).exists():
            return
        # El circuito asigna primero una cama de Clínica y luego hace el pase.
        # La higiene histórica no debe impedir preparar la escena pediátrica.
        self._poner_al_dia_la_higiene()
        paciente = self._crear_pacientes(1)[0]
        paciente.fecha_nacimiento = timezone.localdate() - timedelta(days=8 * 365)
        paciente.save(update_fields=["fecha_nacimiento"])
        pacientes.append(paciente)
        self._recorrer_ingreso(paciente, ahora - timedelta(days=1), "completo", hechos,
                               forzar={"conducta": "Internación", "pediatria": True})

    def _consultorio_libre(self, area):
        boxes = self.boxes.get(area.id, []) if area else []
        ocupados = set(ItemFila.objects.filter(box__in=boxes, atendido=False).values_list("box_id", flat=True))
        return any(box.id not in ocupados for box in boxes)

    def _bloqueo_de_agenda(self):
        """
        Un bloqueo que pisa turnos ya dados.

        Se elige el rango a partir de turnos futuros reales para que
        `turnos_en_rango` devuelva algo: un bloqueo sobre una franja vacía no
        muestra la funcionalidad que importa, que es enterarse de a quién hay
        que reprogramar.
        """
        from apps.agenda import motor as agenda_motor
        from apps.agenda.models import Bloqueo, Turno

        turno = (Turno.objects
                 .filter(agenda__institucion=self.inst,
                         estado__in=[Turno.Estado.RESERVADO, Turno.Estado.CONFIRMADO],
                         inicio__gt=timezone.now())
                 .select_related("agenda")
                 .order_by("inicio")
                 .first())
        if not turno:
            return "sin bloqueo de agenda: no hay turnos futuros vigentes"
        agenda = turno.agenda
        # Arranca media hora ANTES del turno y termina dentro de su duración: así
        # el solape es parcial, que es el caso que el cálculo por hora de inicio
        # dejaba pasar.
        desde = turno.inicio - timedelta(minutes=30)
        hasta = turno.inicio + timedelta(hours=3)
        Bloqueo.objects.filter(agenda=agenda, desde=desde, hasta=hasta).delete()
        Bloqueo.objects.create(agenda=agenda, desde=desde, hasta=hasta,
                               motivo="Mantenimiento del equipo · demo")
        afectados = agenda_motor.turnos_en_rango(agenda, desde, hasta)
        return (f"agenda «{agenda}» bloqueada {timezone.localtime(desde):%d/%m %H:%M}–"
                f"{timezone.localtime(hasta):%H:%M} · turnos afectados: {len(afectados)}")

    def _pantallas_de_llamados(self):
        """
        Token de la pantalla pública de llamados, para los nodos que hoy tienen cola.

        La pantalla vive en `/pantalla/<token>` y no pide login, pero el token se
        genera a pedido desde el editor: recién sembrado no existe ninguno, así
        que la pantalla de sala de espera —de las que más se muestran— no se
        puede abrir sin ir antes a generarlo.
        """
        con_cola = (ItemFila.objects
                    .filter(caso__institucion=self.inst, atendido=False, ausente=False)
                    .values_list("nodo_id", flat=True))
        rutas = []
        for nodo in Nodo.objects.filter(pk__in=set(con_cola)).order_by("pk"):
            if not nodo.pantalla_token:
                nodo.pantalla_token = secrets.token_urlsafe(12)
                nodo.save(update_fields=["pantalla_token"])
            rutas.append(f"«{nodo.titulo}» /pantalla/{nodo.pantalla_token}")
        return rutas

    def _dejar_consultorios_libres(self):
        """
        Deja como mucho UN consultorio ocupado por área.

        Desde que no se puede llamar a un box con alguien adentro, un área con
        todos —o casi todos— los consultorios llenos deja la pantalla de Fila sin
        una sola acción posible: se ve como si el sistema estuviera roto, y basta
        con llamar a una persona para trabarla del todo.

        Tampoco es un estado sostenible de verdad: si los consultorios
        estuvieran siempre llenos, nadie podría ser llamado nunca. Uno ocupado
        muestra la función —el box con paciente adentro, con su nombre— sin
        dejar el demo en un callejón.

        Los que sobran vuelven a la cola, que es lo que pasa cuando alguien los
        llamó por error o tuvo que salir a una urgencia.
        """
        from apps.casos.models import ItemFila
        from apps.instituciones.models import Area, Box

        devueltos = 0
        for area in Area.objects.filter(institucion=self.inst):
            boxes = list(Box.objects.filter(area=area, activo=True).values_list("id", flat=True))
            if not boxes:
                continue
            # Ningún profesional queda «parado» en un consultorio.
            #
            # `Box.ocupado_por` lo toma quien atiende y lo suelta al salir; si una
            # sesión se corta en el medio, queda tomado para siempre. Al rehacer
            # el demo aparecía un médico «Atendiendo en Consultorio 1» sin que
            # nadie lo hubiera ocupado en esta corrida.
            Box.objects.filter(id__in=boxes).update(ocupado_por=None)

            dentro = list(
                ItemFila.objects.filter(atendido=False, box_id__in=boxes)
                .select_related("caso").order_by("llamado_at", "id")
            )
            # Se conserva el más viejo —el que lleva más rato adentro, que es el
            # más creíble— y vuelven a la cola los demás.
            for it in dentro[1:]:
                try:
                    motor.devolver_a_la_cola(
                        it.caso, autor=self.admin, motivo="se liberó el consultorio"
                    )
                except motor.ErrorMotor:
                    ItemFila.objects.filter(pk=it.pk).update(box=None)
                devueltos += 1
        return devueltos

    def _ordenar_las_colas(self):
        """
        Renumera `orden` para que siga a `ingreso` en cada cola.

        `orden` se asigna al encolar y `ingreso` se corrige DESPUÉS —el seed
        recorre con el motor y refecha al final—, así que quedaban
        desincronizados: en la pantalla de Fila, entre dos urgentes, el que
        esperó dos horas aparecía debajo del que esperó una. En la operación real
        no pasa, porque los dos se fijan en el mismo momento; en el demo sí, y el
        demo es lo que se muestra.

        No se toca el orden como concepto —el reordenamiento manual sigue
        mandando sobre la llegada—: acá simplemente se lo alinea con la línea de
        tiempo que el seed acaba de inventar.
        """
        from apps.casos.models import ItemFila

        nodos = ItemFila.objects.filter(atendido=False).values_list("nodo_id", flat=True).distinct()
        tocados = 0
        for nodo_id in nodos:
            items = ItemFila.objects.filter(nodo_id=nodo_id, atendido=False).order_by("ingreso", "id")
            for i, it in enumerate(items):
                if it.orden != i:
                    ItemFila.objects.filter(pk=it.pk).update(orden=i)
                    tocados += 1
        return tocados

    def _sembrar_consentimientos(self, pacientes):
        """
        Consentimientos del padrón, con las TRES situaciones que existen.

        No alcanza con ponerle «otorgado» a todos: la pantalla distingue tres
        estados y el que más importa es el tercero —sin registro no es lo mismo
        que revocado—. Un demo donde nunca se ve esa diferencia enseña la
        función al revés.

        Una revocación es una fila nueva sobre un consentimiento previo, que es
        como funciona de verdad: primero se otorga y después se retira.
        """
        from apps.accounts.models import Usuario
        from apps.registros.models import ConsentimientoDatos

        ConsentimientoDatos.objects.filter(institucion=self.inst).delete()
        admin = Usuario.objects.filter(
            membresias__institucion=self.inst, membresias__rol="administrativo"
        ).first()

        for i, p in enumerate(pacientes):
            if i % 7 == 6:
                continue  # sin registro: nunca se le pidió
            ConsentimientoDatos.objects.create(
                ciudadano=p, institucion=self.inst, otorgado=True,
                modo=[ConsentimientoDatos.Modo.ESCRITO, ConsentimientoDatos.Modo.VERBAL,
                      ConsentimientoDatos.Modo.DIGITAL][i % 3],
                alcance="Atención y tratamiento de datos de salud",
                tomado_por=admin,
            )
            if i % 11 == 5:
                ConsentimientoDatos.objects.create(
                    ciudadano=p, institucion=self.inst, otorgado=False,
                    modo=ConsentimientoDatos.Modo.ESCRITO,
                    alcance="El paciente retira el consentimiento",
                    tomado_por=admin,
                )
        return ConsentimientoDatos.objects.filter(institucion=self.inst).count()

    def _sembrar_comunicaciones(self, pacientes):
        """
        Contactos y consentimiento de comunicaciones para PARTE del padrón.

        Determinístico por posición (sin azar), para que dos corridas con la misma
        semilla dejen lo mismo. Deja a propósito los casos que la ficha tiene que
        mostrar: sin contactos, contacto sin verificar, verificado en mostrador,
        un número reemplazado (el viejo inactivo) y un consentimiento revocado.
        Los pacientes sin documento (NN) quedan afuera: no pueden tener contacto
        verificado ni consentimiento. Los números son ficticios (rango 5555-0xxx)
        y los correos van bajo `example.org` (RFC 2606): no existe nadie detrás.
        """
        from django.utils import timezone

        from apps.accounts.models import Usuario
        from apps.registros.models import (
            ConsentimientoComunicaciones, ConsentimientoDatos, ContactoCiudadano, es_nn,
        )

        ContactoCiudadano.objects.filter(ciudadano__institucion=self.inst).delete()
        ConsentimientoComunicaciones.objects.filter(institucion=self.inst).delete()
        admin = Usuario.objects.filter(
            membresias__institucion=self.inst, membresias__rol="administrativo"
        ).first()
        alcances = [["turnos", "llamados", "resultados"], ["turnos", "llamados"], ["turnos"]]
        modos = [ConsentimientoDatos.Modo.VERBAL, ConsentimientoDatos.Modo.ESCRITO,
                 ConsentimientoDatos.Modo.DIGITAL]

        for i, p in enumerate(pacientes):
            if es_nn(p) or i % 5 == 4:
                continue  # NN no puede; uno de cada cinco, nunca se le pidió
            celular = ContactoCiudadano.objects.create(
                ciudadano=p, tipo="celular", valor=f"+54115555{i % 10000:04d}", preferido=True,
                **({"verificado": True, "verificado_at": timezone.now(),
                    "verificado_via": "mostrador", "verificado_por": admin} if i % 2 == 0 else {}),
            )
            if i % 13 == 4:
                # El paciente cambió de número: el viejo queda inactivo, el nuevo sin verificar.
                celular.activo = False
                celular.preferido = False
                celular.save(update_fields=["activo", "preferido"])
                ContactoCiudadano.objects.create(
                    ciudadano=p, tipo="celular", valor=f"+54115556{i % 10000:04d}", preferido=True)
            if i % 3 == 0:
                ContactoCiudadano.objects.create(
                    ciudadano=p, tipo="correo", valor=f"paciente{p.pk}@example.org", preferido=True)
            ConsentimientoComunicaciones.objects.create(
                ciudadano=p, institucion=self.inst, otorgado=True, modo=modos[i % 3],
                alcance=alcances[i % 3], tomado_por=admin,
            )
            if i % 17 == 3:
                ConsentimientoComunicaciones.objects.create(
                    ciudadano=p, institucion=self.inst, otorgado=False, modo=modos[i % 3],
                    alcance=[], tomado_por=admin, observaciones="El paciente retira el consentimiento",
                )
        return (
            ContactoCiudadano.objects.filter(ciudadano__institucion=self.inst).count(),
            ConsentimientoComunicaciones.objects.filter(institucion=self.inst).count(),
        )

    def _sellar_historias(self):
        """
        Sella las entradas firmadas, al final y en orden de fecha.

        Va acá y no al crearlas por dos razones. El sello cubre la fecha, y las
        fechas se corrigen después (`_sellar`): sellar antes daría una historia
        entera que se verifica como alterada. Y la cadena encadena cada entrada
        con la anterior, así que hay que recorrerlas en el orden en que quedaron,
        no en el que se crearon.

        Sin esto el demo mostraba «0 de 11 entradas selladas» en cada paciente:
        la comprobación de integridad existía pero no había nada que comprobar,
        que es la peor forma de enseñar una función.
        """
        firmadas = EntradaHistoria.objects.filter(
            historia__ciudadano__institucion=self.inst, firmada=True
        )
        # Se borran TODOS los sellos antes de empezar, no uno por uno al pasar.
        # `sellar` busca la entrada anterior entre las que ya tienen sello, y en
        # una segunda corrida las posteriores todavía conservan el de la corrida
        # previa: encadenaría cada entrada con una que viene después.
        firmadas.update(sello="", sello_previo="")

        entradas = list(firmadas.order_by("historia_id", "fecha", "id"))
        for e in entradas:
            e.sello = e.sello_previo = ""
            e.firmada_at = e.fecha
            integridad.sellar(e)
        return len(entradas)

    def _limpiar(self):
        """Deja la institución sin datos de operación previos.

        Ojo con los registros clínicos: `seed_guardia` borra los casos, pero
        `EntradaHistoria.caso` es `SET_NULL`, así que las entradas, estudios y recetas
        **sobreviven huérfanos** y se acumulan en cada corrida (la historia de un
        paciente termina con la misma atención repetida N veces). Hay que borrarlos
        explícitamente.
        """
        casos = Caso.objects.filter(institucion=self.inst)
        historias = HistoriaClinica.objects.filter(ciudadano__institucion=self.inst)
        n_casos = casos.count()
        n_entradas = EntradaHistoria.objects.filter(historia__in=historias).count()

        casos.delete()  # cascada: valores, ítems de fila, eventos, notificaciones
        EntradaHistoria.objects.filter(historia__in=historias).delete()
        Estudio.objects.filter(historia__in=historias).delete()
        Receta.objects.filter(historia__in=historias).delete()
        Notificacion.objects.filter(caso__isnull=True).delete()

        self.stdout.write(f"Limpieza: {n_casos} casos y {n_entradas} registros clínicos previos.")

    # ----------------------------------------------------------------- #
    # Referencias del escenario (áreas, flujos, campos, staff, boxes)
    # ----------------------------------------------------------------- #
    def _cargar_referencias(self):
        self.areas = {a.nombre: a for a in Area.objects.filter(institucion=self.inst)}
        self.boxes = {}
        for box in Box.objects.filter(area__institucion=self.inst):
            self.boxes.setdefault(box.area_id, []).append(box)

        # Campos por (título de formulario, label) → id, para armar los `valores`.
        self.campos = {}
        for campo in Campo.objects.filter(formulario__institucion=self.inst).select_related("formulario"):
            self.campos[(campo.formulario.titulo, campo.label)] = campo.id

        self.admin = None
        from apps.accounts.models import Usuario
        self.admin = Usuario.objects.filter(is_superuser=True).first()

    def campo(self, formulario, label):
        try:
            return self.campos[(formulario, label)]
        except KeyError:
            raise CommandError(f"Falta el campo «{label}» en «{formulario}». ¿Corriste seed_guardia?")

    def _autor(self, caso):
        """Quién opera el paso actual: un integrante del grupo responsable del nodo."""
        nodo = caso.nodo_actual
        if nodo is not None:
            for grupo in nodo.grupos.all():
                miembro = grupo.miembros.first()
                if miembro:
                    return miembro
        return self.admin

    def _box(self, caso):
        """Un consultorio del área, libre si hay alguno.

        El motor no deja llamar a un consultorio con un paciente adentro. Sortear
        entre todos hacía fallar el llamado cada vez que tocaba uno ocupado,
        aunque hubiera otro libre, y el caso quedaba a mitad de camino. Con todos
        ocupados falla igual, que es lo que pasa en la guardia: no se llama a
        nadie a un consultorio lleno, y sin consultorio no se lo puede atender.
        """
        opciones = self.boxes.get(caso.area_actual_id or 0, [])
        ocupados = set(ItemFila.objects.filter(box__in=opciones, atendido=False).values_list("box_id", flat=True))
        libres = [box for box in opciones if box.id not in ocupados]
        return random.choice(libres or opciones).id if opciones else None

    # ----------------------------------------------------------------- #
    # Padrón
    # ----------------------------------------------------------------- #
    def _crear_pacientes(self, cantidad):
        pacientes = []
        hoy = timezone.localdate()
        usados = set()
        nombres = set(Ciudadano.objects.filter(institucion=self.inst).values_list("nombre", "apellido"))
        base_codigo = Ciudadano.objects.filter(institucion=self.inst).count()
        for i in range(cantidad):
            mujer = random.random() < 0.52
            nombre = random.choice(NOMBRES_F if mujer else NOMBRES_M)
            apellido = random.choice(APELLIDOS)
            intentos = 0
            while (nombre, apellido) in nombres and intentos < 40:
                nombre = random.choice(NOMBRES_F if mujer else NOMBRES_M)
                apellido = random.choice(APELLIDOS)
                intentos += 1
            if (nombre, apellido) in nombres:
                apellido = f"{apellido} Demo {base_codigo + i + 1}"
            nombres.add((nombre, apellido))
            # Pirámide etaria con sesgo a adultos y adultos mayores (perfil de guardia).
            edad = random.choice([random.randint(1, 17), random.randint(18, 64),
                                  random.randint(18, 64), random.randint(65, 92)])
            # Del 90 al 99 millones: tiene forma de DNI pero todavía no se asignó
            # a nadie. En el rango de los documentos vigentes, un número al azar
            # puede ser el de una persona real.
            documento = str(random.randint(90_000_000, 99_999_999))
            while documento in usados or Ciudadano.objects.filter(institucion=self.inst, documento=documento).exists():
                documento = str(random.randint(90_000_000, 99_999_999))
            usados.add(documento)

            ciu, _ = Ciudadano.objects.get_or_create(
                institucion=self.inst, documento=documento,
                defaults={
                    "nombre": nombre,
                    "apellido": apellido,
                    "fecha_nacimiento": hoy - timedelta(days=edad * 365 + random.randint(0, 364)),
                    "codigo": f"CIU-{base_codigo + i + 1:04d}",
                    "domicilio": f"{random.choice(['Av. San Martín', 'Belgrano', 'Rivadavia', 'Sarmiento', 'Mitre', 'Alberdi'])} {random.randint(100, 4800)}",
                },
            )
            hc, _ = HistoriaClinica.objects.get_or_create(ciudadano=ciu)
            # Los mayores concentran los antecedentes, como en la realidad.
            if edad >= 60 or random.random() < 0.3:
                hc.alergias = random.choice(ALERGIAS)
                hc.condiciones = random.choice(CONDICIONES)
                hc.save(update_fields=["alergias", "condiciones"])
            pacientes.append(ciu)
        return pacientes

    # ----------------------------------------------------------------- #
    # Curva de llegadas
    # ----------------------------------------------------------------- #
    def _momento_de_ingreso(self, ahora, dias):
        """Un instante de ingreso plausible: menos los fines de semana y con los
        dos picos típicos de una guardia (media mañana y primera hora de la noche).

        Todo el azar de acá sale de `azar_fechas`, no de la corriente principal
        (ver el comentario en `handle`).
        """
        az = self.azar_fechas
        while True:
            dia = ahora.date() - timedelta(days=az.randint(0, dias - 1))
            peso = {5: 0.8, 6: 0.7}.get(dia.weekday(), 1.0)
            if az.random() <= peso:
                break
        hora = elegir([(h, p) for h, p in zip(
            range(24),
            [3, 2, 2, 1, 1, 1, 2, 4, 7, 10, 11, 10, 8, 7, 6, 6, 7, 9, 11, 10, 8, 6, 5, 4],
        )], az)
        momento = datetime.combine(dia, time(hora, az.randint(0, 59), az.randint(0, 59)))
        if timezone.is_naive(momento):
            momento = timezone.make_aware(momento, timezone.get_current_timezone())
        return min(momento, ahora - timedelta(minutes=2))

    # ----------------------------------------------------------------- #
    # Sellado de tiempos
    # ----------------------------------------------------------------- #
    def _sellar(self, t):
        """Refecha los eventos y entradas de historia creados desde la última marca.

        Se usa `.update()` a propósito: `save()` volvería a poner la fecha real por
        los `auto_now_add`. Se separan unos segundos entre sí para que la línea de
        tiempo tenga un orden estable (EventoCaso ordena por fecha).
        """
        nuevos = list(EventoCaso.objects.filter(pk__gt=self.cursor_evento).order_by("pk").values_list("pk", flat=True))
        # Con el reloj en su techo («ahora»), los segundos de separación dejaban
        # los últimos eventos del tramo en el futuro: se corre el tramo hacia atrás.
        t = min(t, timezone.now() - timedelta(seconds=7 * max(len(nuevos) - 1, 0)))
        for i, pk in enumerate(nuevos):
            EventoCaso.objects.filter(pk=pk).update(fecha=t + timedelta(seconds=i * 7))
        if nuevos:
            self.cursor_evento = nuevos[-1]

        entradas = list(EntradaHistoria.objects.filter(pk__gt=self.cursor_entrada).order_by("pk").values_list("pk", flat=True))
        for pk in entradas:
            EntradaHistoria.objects.filter(pk=pk).update(fecha=t)
        if entradas:
            self.cursor_entrada = entradas[-1]

        # Las estadías en cama también viven en la línea de tiempo. Sin esto, una
        # internación de cuatro días figuraba como «internado hace 11 minutos»:
        # todas las camas mostraban la hora en que corrió el seed, no la del
        # ingreso, y el tablero perdía justo el dato que se mira.
        estadias = list(
            EstadiaCama.objects.filter(pk__gt=self.cursor_estadia).order_by("pk").values_list("pk", flat=True)
        )
        for pk in estadias:
            EstadiaCama.objects.filter(pk=pk).update(desde=t)
            # `Cama.desde` es la antigüedad que muestra el tablero: mientras la
            # estadía siga abierta tienen que decir lo mismo.
            Cama.objects.filter(estadias__pk=pk, estado=Cama.Estado.OCUPADA).update(desde=t)
        if estadias:
            self.cursor_estadia = estadias[-1]
        # Los egresos del tramo (una estadía que se cerró ahora) y las camas que
        # quedaron esperando higiene.
        EstadiaCama.objects.filter(hasta__gt=t).update(hasta=t)
        Cama.objects.filter(estado=Cama.Estado.HIGIENE, desde__gt=t).update(desde=t)

    def _sembrar_turnos(self, pacientes, hechos):
        """
        Turnos programados: pasados con su desenlace y futuros por atender.

        Los pasados importan tanto como los futuros. El ausentismo es EL
        indicador de una agenda —cuánta hora de profesional se perdió— y con
        una grilla que arranca vacía hacia atrás no se puede mostrar.
        """
        from apps.agenda import motor as motor_agenda
        from apps.agenda.models import Agenda, Turno

        hoy = timezone.localdate()
        dados = 0
        for agenda in Agenda.objects.filter(institucion=self.inst, activa=True):
            # Tres semanas para atrás y dos para adelante.
            for delta in range(-21, 15):
                dia = hoy + timedelta(days=delta)
                horarios = motor_agenda.horarios_del_dia(agenda, dia)
                if not horarios:
                    continue
                # Ni la agenda llena ni vacía: una ocupación creíble.
                for h in horarios:
                    if random.random() > 0.55:
                        continue
                    try:
                        t = motor_agenda.reservar(
                            agenda, random.choice(pacientes), h["inicio"],
                            origen=elegir([("mostrador", 60), ("telefono", 30), ("derivacion", 10)]),
                        )
                    except motor_agenda.ErrorAgenda:
                        continue  # el paciente ya tenía turno ese día
                    dados += 1
                    if delta >= 0:
                        # Futuro: algunos ya confirmaron el recordatorio.
                        if random.random() < 0.35:
                            motor_agenda.confirmar(t)
                        continue
                    # Pasado: cada turno tuvo un desenlace. El ~14 % de
                    # ausentismo es el orden de magnitud real de un hospital
                    # público, y es el número que el tablero tiene que poder
                    # mostrar sin que parezca un error.
                    suerte = elegir([("presente", 78), ("ausente", 14), ("cancelado", 8)])
                    if suerte == "presente":
                        # Sólo los de los últimos días abren el caso de verdad.
                        #
                        # `registrar_llegada` arranca el flujo, y el flujo de
                        # especialidad empieza con una fila. Con tres semanas de
                        # turnos atendidos eso deja cientos de personas esperando
                        # a alguien que nunca los va a llamar: la fila de la
                        # guardia pasaba de 16 a 109 y dejaba de ser creíble.
                        # Los recientes sí lo abren, para que el vínculo entre
                        # turno y caso se vea en el demo.
                        if delta >= -2:
                            try:
                                motor_agenda.registrar_llegada(t)
                                continue
                            except motor_agenda.ErrorAgenda:
                                pass
                        t.estado = Turno.Estado.PRESENTE
                        t.save(update_fields=["estado"])
                    elif suerte == "ausente":
                        motor_agenda.marcar_ausente(t)
                    else:
                        motor_agenda.cancelar(t, motivo="Avisó que no podía venir")
        hechos["turnos"] = dados

    def _poner_al_dia_la_higiene(self):
        """Deja como mucho dos camas esperando higiene por sector.

        Cada alta deja una cama sucia y el recorrido genera decenas a lo largo de
        noventa días. Con todas acumuladas el demo abría con sectores enteros
        inutilizables por altas de hace tres meses, y en particular sin ninguna
        cama libre donde internar al siguiente paciente.

        Se dejan dos: es un estado que existe todo el día en un hospital y si no
        se ve, nadie sabe que está.
        """
        from apps.instituciones.models import Subarea

        for sub in Subarea.objects.filter(area__institucion=self.inst, camas__isnull=False).distinct():
            sucias = list(
                Cama.objects.filter(subarea=sub, estado=Cama.Estado.HIGIENE).order_by("-desde")
            )
            for cama in sucias[2:]:
                cama.estado = Cama.Estado.LIBRE
                cama.desde = None
                cama.save(update_fields=["estado", "desde"])
            # Las que quedan esperan desde hace un rato, no desde el alta
            # simulada: el tablero mostraba «esperando higiene hace 69 días»,
            # que además de absurdo tapa el dato que importa —hace cuánto que
            # esa cama no se puede usar—.
            for cama in sucias[:2]:
                cama.desde = timezone.now() - timedelta(minutes=random.randint(15, 190))
                cama.save(update_fields=["desde"])

    def _sellar_arbol(self, raiz):
        """Fecha cada caso del árbol (raíz + derivados) según sus propios eventos."""
        pendientes, arbol = [raiz.pk], []
        while pendientes:
            arbol.extend(pendientes)
            pendientes = list(Caso.objects.filter(origen_id__in=pendientes).values_list("pk", flat=True))
        for pk in arbol:
            fechas = list(EventoCaso.objects.filter(caso_id=pk).order_by("fecha").values_list("fecha", flat=True))
            if fechas:
                Caso.objects.filter(pk=pk).update(creado=fechas[0], actualizado=fechas[-1])

            # El ingreso a la fila se toma del evento que encoló el caso. Es
            # indispensable para los que quedan ESPERANDO: si no, su `ingreso`
            # conserva el `auto_now_add` (el momento en que corrió el seed) y la
            # pantalla de filas muestra a todos con la misma espera al minuto.
            for item_pk, nodo_id in ItemFila.objects.filter(caso_id=pk).values_list("pk", "nodo_id"):
                entrada = (EventoCaso.objects.filter(caso_id=pk, nodo_id=nodo_id)
                           .order_by("fecha").values_list("fecha", flat=True).first())
                if entrada:
                    ItemFila.objects.filter(pk=item_pk).update(ingreso=entrada)
        # Los estudios llevan fecha (DateField): alinearlos con su caso.
        for pk in arbol:
            caso = Caso.objects.filter(pk=pk).values("estudio_id", "actualizado").first()
            if caso and caso["estudio_id"]:
                Estudio.objects.filter(pk=caso["estudio_id"]).update(
                    fecha=timezone.localtime(caso["actualizado"]).date())

    def _sellar_notificaciones(self, ahora):
        """Las notificaciones nacen con la fecha real: se alinean al caso y se marcan
        leídas salvo las de los últimos dos días (si no, la campana muestra cientos)."""
        for n in Notificacion.objects.filter(caso__isnull=False).select_related("caso").iterator():
            Notificacion.objects.filter(pk=n.pk).update(
                creada=n.caso.actualizado,
                leida=n.caso.actualizado < ahora - timedelta(days=2),
            )

    # ----------------------------------------------------------------- #
    # Recorrido de un ingreso a guardia
    # ----------------------------------------------------------------- #
    def _recorrer_ingreso(self, paciente, t0, parada, hechos, forzar=None):
        """`forzar` fija decisiones que de otro modo se sortean: conducta, especialidad,
        si la especialidad lo deja en fila y qué estudio pide (ver
        `_asegurar_trabajo_por_area`)."""
        forzar = forzar or {}
        reloj = Reloj(t0)
        guardia = self.areas["Guardia"]

        caso = Caso.objects.create(
            institucion=self.inst, version=self.ver_ingreso,
            ciudadano=paciente, area_actual=guardia,
        )
        motor.iniciar(caso, autor=self._autor(caso))
        self._sellar(reloj.t)

        if parada == "admision":
            return self._cerrar_tramo(caso, hechos, en_curso=True)

        # 1. Admisión administrativa -------------------------------------
        reloj.mas(4, 14)
        motor.avanzar(caso, {"valores": {
            self.campo("Admisión administrativa", "Motivo de consulta"): random.choice(MOTIVOS),
            self.campo("Admisión administrativa", "Forma de llegada"): elegir([(LLEGADAS[0], 20), (LLEGADAS[1], 70), (LLEGADAS[2], 10)]),
            self.campo("Admisión administrativa", "Obra social / cobertura"): random.choice(OBRAS_SOCIALES),
            self.campo("Admisión administrativa", "Acompañante"): random.choice(["", "", "Familiar directo", "Cónyuge", "Hijo/a"]),
        }}, autor=self._autor(caso))
        self._sellar(reloj.t)

        if parada == "triage":
            return self._cerrar_tramo(caso, hechos, en_curso=True)

        # 2. Triage de enfermería (fija la prioridad del caso) -----------
        reloj.mas(5, 20)
        nivel = elegir(TRIAGE)
        motor.avanzar(caso, {"valores": {
            self.campo("Triage de enfermería", "Tensión arterial"): f"{random.randint(95, 185)}/{random.randint(55, 110)}",
            self.campo("Triage de enfermería", "Frecuencia cardíaca"): str(random.randint(52, 128)),
            self.campo("Triage de enfermería", "Temperatura"): f"{random.uniform(35.8, 39.4):.1f}",
            # Sin el «%»: la unidad ahora es del CAMPO, y dentro del valor lo
            # volvería no comparable para las Decisiones de orden.
            self.campo("Triage de enfermería", "Saturación de O₂"): str(random.randint(88, 99)),
            self.campo("Triage de enfermería", "Escala de dolor"): random.choice(DOLOR),
            self.campo("Triage de enfermería", "Nivel de triage"): nivel,
            self.campo("Triage de enfermería", "Observaciones de enfermería"): random.choice(
                ["", "", "Paciente lúcido, orientado en tiempo y espacio.",
                 "Refiere el cuadro desde hace 48 h.", "Acompañado por familiar.",
                 "Se coloca vía periférica en miembro superior izquierdo."]),
        }}, autor=self._autor(caso))
        self._sellar(reloj.t)
        caso.refresh_from_db()

        if parada == "sala":
            # Queda esperando en la sala: es lo que puebla la fila y la pantalla de TV.
            return self._cerrar_tramo(caso, hechos, en_curso=True)

        # 3. Sala de espera: el médico ocupa un box y llama --------------
        espera = {
            Caso.Prioridad.URGENTE: (3, 12),
            Caso.Prioridad.ALTA: (15, 45),
        }.get(caso.prioridad, (40, 150))
        reloj.mas(*espera)
        medico = self._autor(caso)
        motor.llamar(caso, box_id=self._box(caso), autor=medico)
        self._marcar_llamado(caso, reloj.t)
        self._sellar(reloj.t)

        if parada == "atencion":
            return self._cerrar_tramo(caso, hechos, en_curso=True)

        # 4. Atención en el box ------------------------------------------
        reloj.mas(8, 30)
        caso.refresh_from_db()
        nodo_fila = caso.nodo_actual
        motor.avanzar(caso, {
            "titulo": "Atención en guardia",
            "contenido": f"Se evalúa al paciente. {random.choice(MOTIVOS)} Examen físico sin otros hallazgos relevantes.",
            "firmada": True,
        }, autor=medico)
        self._marcar_atendido(caso, nodo_fila, reloj.t)
        self._sellar(reloj.t)

        if parada == "conducta":
            return self._cerrar_tramo(caso, hechos, en_curso=True)

        # 5. Conducta médica ---------------------------------------------
        reloj.mas(5, 18)
        caso.refresh_from_db()
        conducta = forzar.get("conducta") or elegir(CONDUCTAS)
        especialidad = (forzar.get("especialidad") or elegir(ESPECIALIDADES)) if conducta == "Derivar a especialidad" else ""
        motor.avanzar(caso, {"valores": {
            self.campo("Conducta médica de guardia", "Diagnóstico presuntivo"): random.choice(DIAGNOSTICOS),
            self.campo("Conducta médica de guardia", "Conducta"): conducta,
            self.campo("Conducta médica de guardia", "Especialidad de derivación"): especialidad,
        }}, autor=self._autor(caso))
        self._sellar(reloj.t)
        caso.refresh_from_db()

        # 5.b Observación: espera unas horas y se reevalúa (loop del flujo).
        if conducta == "Observación":
            reloj.mas(120, 360)
            motor.avanzar(caso, {}, autor=self._autor(caso))
            self._sellar(reloj.t)
            caso.refresh_from_db()
            # Tras la observación vuelve a Conducta: esta vez se resuelve.
            reloj.mas(6, 20)
            motor.avanzar(caso, {"valores": {
                self.campo("Conducta médica de guardia", "Diagnóstico presuntivo"): random.choice(DIAGNOSTICOS),
                self.campo("Conducta médica de guardia", "Conducta"): elegir([("Alta", 75), ("Internación", 25)]),
                self.campo("Conducta médica de guardia", "Especialidad de derivación"): "",
            }}, autor=self._autor(caso))
            self._sellar(reloj.t)
            caso.refresh_from_db()

        # 6. Sub-casos generados por la conducta -------------------------
        for sub in Caso.objects.filter(origen=caso).order_by("pk"):
            if sub.version.flujo.titulo == "Internación":
                hechos["internados"] += 1
                self._recorrer_internacion(sub, reloj, hechos, pediatria=forzar.get("pediatria", False))
            else:
                hechos["derivados"] += 1
                self._recorrer_especialidad(sub, reloj, hechos, forzar)

        self._cerrar_tramo(caso, hechos, en_curso=False)

    # ----------------------------------------------------------------- #
    # Sub-flujos
    # ----------------------------------------------------------------- #
    def _recorrer_especialidad(self, caso, reloj, hechos, forzar=None):
        """Atención con fila → (estudio opcional) → conducta → alta o internación."""
        forzar = forzar or {}
        # Una parte se deja en curso para que las filas de las especialidades no queden
        # vacías, pero solo si el caso es reciente (ver `limite_cola`).
        # Con un estudio forzado no se sortea: el caso tiene que llegar a pedirlo.
        if forzar.get("dejar_en_fila") or (
                not forzar.get("estudio") and reloj.t >= self.limite_cola and random.random() < 0.45):
            return

        reloj.mas(20, 90)
        medico = self._autor(caso)
        motor.llamar(caso, box_id=self._box(caso), autor=medico)
        self._marcar_llamado(caso, reloj.t)
        self._sellar(reloj.t)
        caso.refresh_from_db()

        # Durante la atención el médico puede pedir un estudio (ida y vuelta).
        if forzar.get("estudio") or random.random() < 0.4:
            reloj.mas(3, 10)
            a_laboratorio = forzar["estudio"] == "laboratorio" if forzar.get("estudio") else random.random() < 0.55
            area = self.areas["Laboratorio" if a_laboratorio else "Diagnóstico por imágenes"]
            tipo = random.choice(ESTUDIOS_LAB if a_laboratorio else ESTUDIOS_IMG)
            sub = motor.solicitar_estudio_derivado(caso, tipo, area, autor=medico)
            self._sellar(reloj.t)
            hechos["estudios"] += 1
            if forzar.get("estudio"):
                return  # el estudio queda pendiente: es el trabajo que se quería dejar
            if not self._recorrer_estudio(sub, reloj, a_laboratorio):
                return  # el estudio quedó pendiente: el caso sigue esperando
            caso.refresh_from_db()

        if random.random() < 0.35:
            motor.agregar_receta(caso, random.choice(RECETAS), autor=medico)
            Receta.objects.filter(historia__ciudadano=caso.ciudadano).update(
                fecha=timezone.localtime(reloj.t).date())

        reloj.mas(10, 35)
        titulo_flujo = caso.version.flujo.titulo
        nodo_fila = caso.nodo_actual
        motor.avanzar(caso, {
            "titulo": f"Atención · {caso.area_actual.nombre if caso.area_actual else titulo_flujo}",
            "contenido": "Se evalúa al paciente derivado desde guardia. Se indica conducta según hallazgos.",
            "firmada": True,
        }, autor=medico)
        self._marcar_atendido(caso, nodo_fila, reloj.t)
        self._sellar(reloj.t)
        caso.refresh_from_db()

        # Conducta de la especialidad (el formulario varía por área).
        form = caso.nodo_actual.formulario if caso.nodo_actual else None
        if form is None:
            return
        clinico = next((c for c in form.campos.all()
                        if c.label not in ("Diagnóstico", "Disposición")), None)
        disposicion = elegir([("Alta", 70), ("Internación", 30)])
        valores = {
            self.campo(form.titulo, "Diagnóstico"): random.choice(DIAGNOSTICOS),
            self.campo(form.titulo, "Disposición"): disposicion,
        }
        if clinico is not None and clinico.opciones:
            valores[clinico.id] = random.choice(clinico.opciones)

        reloj.mas(4, 12)
        motor.avanzar(caso, {"valores": valores}, autor=self._autor(caso))
        self._sellar(reloj.t)

        for sub in Caso.objects.filter(origen=caso, version__flujo__titulo="Internación"):
            hechos["internados"] += 1
            self._recorrer_internacion(sub, reloj, hechos)

    def _recorrer_estudio(self, caso, reloj, es_laboratorio):
        """Laboratorio / Imágenes: toma o recepción → informe → vuelve al que lo pidió."""
        reciente = reloj.t >= self.limite_cola
        if reciente and random.random() < 0.35:
            return False  # queda pendiente: alimenta la bandeja de lab/imágenes

        reloj.mas(10, 40)
        if es_laboratorio:
            valores = {
                self.campo("Toma de muestra", "Tipo de muestra"): random.choice(["Sangre", "Orina", "Hisopado"]),
                self.campo("Toma de muestra", "Observaciones"): random.choice(["", "", "Muestra en ayunas."]),
            }
        else:
            valores = {
                self.campo("Recepción de imágenes", "Estudio a realizar"): random.choice(ESTUDIOS_IMG),
                self.campo("Recepción de imágenes", "Preparación"): random.choice(["Ninguna", "Ayuno", "Contraste"]),
            }
        motor.avanzar(caso, {"valores": valores}, autor=self._autor(caso))
        self._sellar(reloj.t)
        caso.refresh_from_db()

        if reciente and random.random() < 0.3:
            return False  # informe pendiente

        reloj.mas(25, 180)
        motor.avanzar(caso, {
            "titulo": "Informe del estudio",
            "contenido": "Se procesa la muestra y se emite el informe correspondiente."
            if es_laboratorio else "Se realiza el estudio y se emite el informe.",
            "firmada": True,
            "resultado": elegir([("normal", 68), ("alterado", 32)]),
        }, autor=self._autor(caso))
        self._sellar(reloj.t)
        return True

    def _recorrer_internacion(self, caso, reloj, hechos, pediatria=False):
        """Asignar cama → evolución diaria (loop) → alta médica."""
        reloj.mas(20, 70)
        # Se interna en una cama REAL. Si el sector está lleno el caso se queda
        # esperando cama, que es exactamente lo que pasa en un hospital lleno y
        # lo que el tablero tiene que mostrar.
        libre = motor.camas_disponibles(caso.nodo_actual).order_by("?").first()
        if libre is None:
            hechos["sin_cama"] = hechos.get("sin_cama", 0) + 1
            # Sólo los recientes siguen esperando. Uno de hace meses no espera
            # más: se lo derivó a otro efector, y dejarlo abierto sumaba a la
            # bandeja de internación pacientes que llevaban medio año sin cama.
            if reloj.t < self.limite_cola:
                motor.cancelar_caso(caso, autor=self.admin,
                                    motivo="Sin cama disponible: se deriva a otro efector de la red.")
                self._sellar(reloj.t)
            return
        motor.asignar_cama(caso, libre.id, autor=self._autor(caso))
        self._sellar(reloj.t)
        caso.refresh_from_db()

        # Uno de cada seis se descompensa y pasa a UTI. Además de ser lo que
        # pasa, es lo que hace que el tablero muestre los tres sectores: sin
        # pases, UTI y Pediatría figuran siempre vacías y el demo sugiere que la
        # ocupación se mira de a un sector.
        if pediatria:
            cama = Cama.objects.filter(subarea__area__institucion=self.inst,
                subarea__nombre="Pediatría", estado=Cama.Estado.LIBRE, activa=True).order_by("pk").first()
            if cama:
                motor.pasar_de_sector(caso, cama.id, autor=self._autor(caso), motivo="Internación pediátrica")
                self._sellar(reloj.t)
                caso.refresh_from_db()
        if not pediatria and random.random() < 0.17:
            reloj.mas(180, 900)
            uti = Cama.objects.filter(
                subarea__nombre="UTI", estado=Cama.Estado.LIBRE, activa=True
            ).order_by("?").first()
            if uti:
                motor.pasar_de_sector(caso, uti.id, autor=self._autor(caso),
                                      motivo="Descompensación hemodinámica")
                self._sellar(reloj.t)
                caso.refresh_from_db()
                hechos["pases_uti"] = hechos.get("pases_uti", 0) + 1
                self._higienizar(caso, reloj)

        # Una parte queda internada AHORA: son los pacientes que ocupan las camas
        # que muestra el tablero, y sin ellos la pantalla arranca vacía.
        #
        # Los casos que llegan a internarse son los que completaron todo el
        # circuito de guardia, y entre los muy recientes casi no hay: quedan
        # detenidos antes (en la sala, en atención). Por eso no se exige que la
        # internación sea de hoy: se elige entre las del último mes y se la
        # refecha a una ventana reciente y plausible, que es la misma operación
        # que el seed ya hace con eventos e historia clínica.
        #
        # El mes importa. Ocupan su cama desde que se eligen hasta el final de la
        # carga, y sin ventana, con un año de historia, los primeros doce la
        # tenían tomada desde el primer mes: el resto del año casi nadie
        # conseguía cama y el sector terminaba con cien pacientes esperando.
        if pediatria or (reloj.t >= self.ventana_internados and hechos.get("internados_ahora", 0) < 12
                         and random.random() < 0.6):
            # Los primeros tres van a UTI. Librado al azar del pase general
            # (uno de cada seis, y sólo si además le toca quedar en curso) UTI
            # salía vacía en casi todas las corridas, y un tablero donde un
            # sector nunca se usa sugiere que la ocupación se mira de a uno.
            if not pediatria and hechos.get("en_uti", 0) < 3:
                uti = Cama.objects.filter(
                    subarea__nombre="UTI", estado=Cama.Estado.LIBRE, activa=True
                ).order_by("?").first()
                if uti:
                    motor.pasar_de_sector(caso, uti.id, autor=self._autor(caso),
                                          motivo="Descompensación hemodinámica")
                    caso.refresh_from_db()
                    hechos["en_uti"] = hechos.get("en_uti", 0) + 1
            # Se sella el tramo ANTES de refechar: si no, la estadía de UTI queda
            # después del cursor y el `_sellar` del caso siguiente le pone la
            # fecha de ese otro caso. Así quedaban camas de UTI «ocupadas desde
            # hace seis meses».
            self._sellar(reloj.t)
            ingreso = timezone.now() - timedelta(
                days=random.randint(0, 7), hours=random.randint(1, 23)
            )
            EstadiaCama.objects.filter(caso=caso, hasta__isnull=True).update(desde=ingreso)
            Cama.objects.filter(caso=caso).update(desde=ingreso)
            hechos["internados_ahora"] = hechos.get("internados_ahora", 0) + 1
            return

        for dia in range(random.randint(1, 4)):
            if caso.nodo_actual is None or caso.estado == Caso.Estado.CERRADO:
                break
            reloj.mas(600, 1200)  # una evolución por día
            motor.avanzar(caso, {
                "titulo": f"Evolución día {dia + 1}",
                "contenido": random.choice([
                    "Paciente hemodinámicamente estable, afebril. Continúa tratamiento indicado.",
                    "Buena evolución clínica. Tolera dieta. Se reduce analgesia.",
                    "Persiste con dolor moderado. Se ajusta esquema analgésico.",
                    "Sin intercurrencias en las últimas 24 h.",
                ]),
                "firmada": True,
            }, autor=self._autor(caso))
            self._sellar(reloj.t)
            caso.refresh_from_db()
            if caso.nodo_actual is None:
                break

            ultimo = dia == 3 or random.random() < 0.45
            reloj.mas(15, 45)
            motor.avanzar(caso, {"valores": {
                self.campo("Evolución diaria", "Evolución"): "Evolución favorable." if ultimo else "Continúa en observación clínica.",
                self.campo("Evolución diaria", "Decisión"): "Alta médica" if ultimo else "Continúa internado",
            }}, autor=self._autor(caso))
            self._sellar(reloj.t)
            caso.refresh_from_db()
            if ultimo:
                break

        # Los casos viejos tienen que terminar de resolverse.
        #
        # El bucle de evolución puede agotarse sin llegar al alta, y ahí la cama
        # queda ocupada para siempre: el tablero mostraba pacientes «internados
        # hace 76 días». Sólo las internaciones recientes siguen en curso; el
        # resto se cierra.
        if caso.estado != Caso.Estado.CERRADO and reloj.t < self.limite_internacion:
            reloj.mas(600, 1200)
            for _ in range(4):
                if caso.nodo_actual is None or caso.estado == Caso.Estado.CERRADO:
                    break
                motor.avanzar(caso, {
                    "titulo": "Evolución final", "contenido": "Evolución favorable. Se otorga el alta.",
                    "firmada": True,
                    "valores": {
                        self.campo("Evolución diaria", "Evolución"): "Evolución favorable.",
                        self.campo("Evolución diaria", "Decisión"): "Alta médica",
                    },
                }, autor=self._autor(caso))
                caso.refresh_from_db()
            self._sellar(reloj.t)

        # Alguien higieniza la cama después del alta.
        #
        # El alta la deja en higiene —a propósito: entre un paciente y el
        # siguiente no se puede ofrecer— pero en el hospital eso dura un rato,
        # no noventa días. Sin este paso el demo terminaba con casi todas las
        # camas sucias y el tablero mostraba un sector inutilizable.
        #
        # Las de las últimas horas se dejan sucias: es el estado que hay que
        # poder ver en el tablero, y si se limpian todas no se ve nunca.
        self._higienizar(caso, reloj)

    def _higienizar(self, caso, reloj):
        """Deja libres TODAS las camas que el caso dejó en higiene, no sólo la última.

        Un pase a UTI deja sucia la cama de Clínica médica que se desocupa. Si
        sólo se limpiaba la de la última estadía, cada pase dejaba una cama de
        Clínica fuera de uso para el resto de la carga: con un año de historia el
        sector se quedaba sin camas a las pocas semanas y casi todas las
        internaciones posteriores terminaban sin lugar.
        """
        if reloj.t >= self.limite_cola:
            return
        for estadia in caso.estadias.select_related("cama").exclude(hasta__isnull=True).order_by("desde"):
            if estadia.cama.estado == Cama.Estado.HIGIENE:
                reloj.mas(25, 70)
                motor.cambiar_estado_cama(estadia.cama, Cama.Estado.LIBRE)

    # ----------------------------------------------------------------- #
    # Auxiliares de fila y cierre
    # ----------------------------------------------------------------- #
    def _marcar_llamado(self, caso, t):
        """Fecha el llamado (con el ingreso, da la espera que informa el tablero).

        El `ingreso` no se toca acá: lo fija `_sellar_arbol` para todos los ítems por
        igual, hayan sido llamados o no.
        """
        item = caso.en_filas.filter(nodo=caso.nodo_actual).order_by("-pk").first()
        if item is not None:
            ItemFila.objects.filter(pk=item.pk).update(llamado_at=t)

    def _marcar_atendido(self, caso, nodo, t):
        """Fecha el fin de la atención (de ahí sale el tiempo de atención del tablero).

        El nodo se recibe por parámetro a propósito: para cuando esto se llama, el
        motor ya movió `caso.nodo_actual` al paso siguiente y buscar el ítem por el
        nodo actual no encontraría nada.
        """
        item = caso.en_filas.filter(nodo=nodo).order_by("-pk").first()
        if item is not None:
            ItemFila.objects.filter(pk=item.pk).update(atendido_at=t)

    def _cerrar_tramo(self, caso, hechos, en_curso):
        self._sellar_arbol(caso)
        hechos["en_curso" if en_curso else "cerrados"] += 1
        return caso
