"""
Registro de accesos a datos clínicos (Ley 26.529, art. 14 y 15).

La ley le da al paciente el derecho a saber **quién consultó su historia
clínica**. Hasta acá el sistema registraba qué le pasó al caso —quién lo atendió,
qué se escribió— pero no quién lo MIRÓ, que es una pregunta distinta: leer una
historia no deja ninguna marca en ella.

Sin esto, un hospital no puede contestar «¿quién vio la historia de esta
persona?», y esa es la primera pregunta cuando alguien denuncia que su
información circuló.

**Qué se registra y qué no.** Se registra el acceso a datos clínicos: abrir la
historia de un paciente, su listado de estudios, sus recetas. No se registra la
navegación general del sistema —abrir la fila de espera, mirar el tablero— que
no expone la historia de nadie y llenaría el registro de ruido hasta volverlo
inútil.

**Este registro no se edita ni se borra.** Un registro de auditoría que se puede
reescribir no sirve para auditar: es exactamente lo que alguien querría tocar.
"""
from django.db import models


class AccesoClinico(models.Model):
    """
    Una consulta a datos clínicos de una persona.

    Se guarda el paciente y no sólo el objeto mirado porque la pregunta de la
    ley es sobre la PERSONA: «quién vio mi historia», no «quién vio la receta
    número 4812».
    """

    class Tipo(models.TextChoices):
        # Se abrió el registro de una persona concreta.
        DETALLE = "detalle", "Consulta de un registro"
        # Se listó un conjunto. Va como UNA fila con el filtro y la cantidad, no
        # una por resultado: un listado de 200 pacientes generaría 200 filas que
        # esconden los accesos que sí importan.
        LISTADO = "listado", "Consulta de un listado"
        EXPORTACION = "exportacion", "Exportación a archivo"
        FINANCIADOR = "financiador", "Consulta de un financiador"
        # El propio paciente, desde el portal (#121). No hay `usuario`: quien
        # mira es `cuenta_paciente`.
        PACIENTE = "paciente", "Consulta del propio paciente"

    usuario = models.ForeignKey(
        "accounts.Usuario", on_delete=models.PROTECT, related_name="accesos_clinicos",
        null=True, blank=True,
        help_text="No se borra con el usuario: el registro tiene que sobrevivirlo.",
    )
    # Quién miró cuando no es un usuario del sistema. Siempre uno de los dos
    # (ver `acceso_con_un_solo_autor`).
    cuenta_paciente = models.ForeignKey(
        "portal.CuentaPaciente", on_delete=models.PROTECT, null=True, blank=True,
        related_name="accesos_clinicos",
    )
    # A quién se consultó. Nulo en un listado, donde no hay una sola persona.
    ciudadano = models.ForeignKey(
        "registros.Ciudadano", on_delete=models.PROTECT, null=True, blank=True,
        related_name="accesos",
    )
    institucion = models.ForeignKey(
        "instituciones.Institucion", on_delete=models.PROTECT, null=True, blank=True,
        related_name="accesos_clinicos",
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    # Qué se miró: «historias-clinicas», «recetas». Se guarda el nombre del
    # recurso y no una FK genérica porque el registro tiene que seguir siendo
    # legible aunque el objeto se borre.
    recurso = models.CharField(max_length=60)
    objeto_id = models.CharField(max_length=40, blank=True)
    # Con qué filtros, en un listado. Es lo que distingue «buscó a esta persona
    # por documento» de «abrió el padrón del área».
    detalle = models.CharField(max_length=300, blank=True)
    motivo = models.CharField(max_length=500, blank=True)
    variante = models.CharField(max_length=20, blank=True)
    resultados = models.PositiveIntegerField(default=0)

    ip = models.GenericIPAddressField(null=True, blank=True)
    momento = models.DateTimeField(auto_now_add=True, db_index=True)
    # Si el acceso ocurrió simulando un perfil: `usuario` es el superusuario que
    # miró, y la sesión conserva la cuenta, el perfil y el ámbito simulados.
    simulacion = models.ForeignKey(
        "simulacion.SesionSimulacion", on_delete=models.PROTECT, null=True, blank=True,
        related_name="accesos_clinicos",
    )

    class Meta:
        verbose_name = "acceso a datos clínicos"
        verbose_name_plural = "accesos a datos clínicos"
        ordering = ["-momento", "-id"]
        indexes = [
            models.Index(fields=["ciudadano", "-momento"]),
            models.Index(fields=["usuario", "-momento"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(usuario__isnull=False, cuenta_paciente__isnull=True)
                    | models.Q(usuario__isnull=True, cuenta_paciente__isnull=False, tipo="paciente")
                ),
                name="acceso_con_un_solo_autor",
            ),
        ]

    def __str__(self):
        if self.usuario_id:
            quien = self.usuario.nombre_completo
        else:
            quien = "paciente (portal)" if self.cuenta_paciente_id else "?"
        return f"{quien} · {self.recurso} · {self.momento:%d/%m/%Y %H:%M}"


class FalloAuditoria(models.Model):
    """Un acceso clínico que no se pudo registrar (#172, AUD-044).

    La atención sigue aunque falle el registro (regla de oro de `mixins`), pero
    el hueco no puede quedar solo en un log: queda acá y `/api/estado/` responde
    503 hasta que alguien lo marque revisado. No guarda datos clínicos, la IP ni
    el mensaje del error: solo qué se intentaba registrar y el tipo de falla.
    No se edita ni se borra; revisarlo no lo hace desaparecer.
    """

    momento = models.DateTimeField(auto_now_add=True)
    tipo = models.CharField(max_length=20)
    recurso = models.CharField(max_length=80)
    institucion = models.ForeignKey(
        "instituciones.Institucion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    error = models.CharField("tipo de falla", max_length=120)
    revisado_at = models.DateTimeField(null=True, blank=True)
    revisado_por = models.ForeignKey(
        "accounts.Usuario", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        verbose_name = "fallo de registro de acceso"
        verbose_name_plural = "fallos de registro de acceso"
        ordering = ["-momento", "-id"]
        indexes = [models.Index(fields=["revisado_at", "momento"], name="auditoria_fallo_pendiente_idx")]

    def __str__(self):
        return f"{self.recurso} · {self.error} · {self.momento:%d/%m/%Y %H:%M}"


# El latido de los procesos periódicos vive en `latidos.py`, con su explicación.
# Se re-exporta acá para que Django lo descubra como modelo de esta app.
from .latidos import FalloPeriodico, Latido  # noqa: E402,F401
