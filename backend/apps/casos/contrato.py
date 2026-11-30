"""
Interfaz publica de Casos para otros modulos (Agenda, Red).

Casos es dueno de sus eventos (`EventoCaso`), de sus filas y de sus camas
(`EstadiaCama`/`Cama`). Los demas modulos solo pueden tocar esos datos a traves
de las funciones de este archivo; nunca llamando funciones privadas de
`apps.casos.motor`.

Todo corre dentro de la transaccion de quien llama: no hay comunicacion
distribuida ni transacciones propias aca. Quien llama es responsable de abrir
su `transaction.atomic` y de tomar sus propios bloqueos; estas funciones se
limitan a delegar en el motor, que conserva exactamente su comportamiento.
"""
from apps.casos import motor
from apps.casos.motor import ErrorMotor
from apps.instituciones.models import EstadiaCama

__all__ = [
    "ErrorMotor",
    "iniciar",
    "cancelar_caso",
    "version_receptora_para_area",
    "registrar_evento",
    "liberar_camas_por_derivacion",
]


def iniciar(caso, autor=None):
    """Coloca el caso en el nodo Inicio de su version y corre hasta la 1a parada.

    Precondiciones:
      - El caso tiene `version` asignada y esa version tiene un nodo Inicio
        (si no, levanta `ErrorMotor`).
      - Se llama dentro de la transaccion de quien llama.

    Efectos:
      - Caso: `nodo_actual` = Inicio, `estado` = RECIBIDO y luego lo que
        resulten los nodos automaticos hasta la primera detencion.
      - EventoCaso: registra "Caso iniciado" y los eventos de los nodos
        automaticos recorridos.
      - Colas/camas: las que definan los nodos automaticos recorridos.
    """
    return motor.iniciar(caso, autor=autor)


def cancelar_caso(caso, autor=None, motivo="", reservas_no_realizadas=None):
    """Cancela un caso, lo saca de las filas y libera sus camas.

    Precondiciones:
      - `motivo` no vacio (si no, `ErrorMotor`).
      - El caso no esta CERRADO ni CANCELADO (si no, `ErrorMotor`).
      - Se llama dentro de la transaccion de quien llama; el motor bloquea la
        fila del caso.

    Efectos:
      - Caso: `estado` = CANCELADO, `esperando` = False; destraba al caso de
        origen si este lo bloqueaba y no quedan otros sub-procesos.
      - Colas: marca como atendidas todas sus filas abiertas.
      - Camas: cierra las estadias abiertas (sin motivo de egreso) y deja las
        camas en higiene.
      - EventoCaso: registra "Caso cancelado" con el motivo.
      - Cancela las pendientes de cobertura del caso (financiadores).
    """
    return motor.cancelar_caso(
        caso, autor=autor, motivo=motivo, reservas_no_realizadas=reservas_no_realizadas
    )


def version_receptora_para_area(area_destino, *, institucion=None):
    """Devuelve la version publicada que puede recibir una derivacion en un area.

    Precondiciones:
      - `area_destino` no es None; si se indica `institucion`, el area le
        pertenece.
      - El area tiene un flujo publicado configurado para recibir derivaciones.
      - Si no se cumple algo de lo anterior, levanta `ErrorMotor`.

    Efectos:
      - Ninguno: es solo lectura. No modifica Caso, eventos, colas ni camas.
    """
    return motor.version_receptora_para_area(area_destino, institucion=institucion)


def registrar_evento(caso, titulo, *, detalle="", autor=None, nodo=None):
    """Agrega un evento al recorrido del caso y lo devuelve.

    Precondiciones:
      - `caso` esta guardado.
      - Se llama dentro de la transaccion de quien llama (el evento se
        confirma o se deshace junto con el resto de su operacion).

    Efectos:
      - EventoCaso: crea exactamente un evento con titulo, detalle, autor y
        nodo.
      - Caso, colas y camas: sin cambios.
    """
    return motor._registrar(caso, titulo, detalle=detalle, autor=autor, nodo=nodo)


def liberar_camas_por_derivacion(caso, *, autor=None):
    """Libera las camas del caso porque el paciente se fue derivado.

    Devuelve cuantas estadias cerro (0 si no tenia ninguna abierta).

    Precondiciones:
      - Se llama dentro del `transaction.atomic` de quien llama y mientras este
        tiene su propio bloqueo (Red bloquea el Traslado). Esta funcion no
        bloquea nada por si misma.

    Efectos:
      - Camas: cierra cada `EstadiaCama` abierta del caso (`hasta` = ahora,
        `motivo_egreso` = DERIVACION) y deja la cama en HIGIENE, sin caso.
      - Colas: NO las toca; quien llama las cierra.
      - Caso: NO cambia `estado`; quien llama lo cierra.
      - EventoCaso: no registra nada; quien llama deja su propio evento.
    """
    return motor._liberar_camas_del_caso(caso, EstadiaCama.Egreso.DERIVACION, autor=autor)
