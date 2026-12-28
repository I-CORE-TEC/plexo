"""
Referencias a estudios por imágenes guardados en un PACS (#516).

Las imágenes no están en PLEXO: acá queda sólo qué estudio DICOM corresponde a
qué `registros.Estudio`, y quién abrió el visor.
"""
from django.db import models
from django.db.models import Q


class ReferenciaDicom(models.Model):
    class Estado(models.TextChoices):
        CONFIRMADA = "confirmada", "Asociada"
        REVISION = "revision", "Pendiente de revisión"
        RECHAZADA = "rechazada", "Descartada"

    estudio = models.ForeignKey("registros.Estudio", on_delete=models.PROTECT, related_name="imagenes")
    study_uid = models.CharField("StudyInstanceUID", max_length=64)
    modalidad = models.CharField(max_length=40, blank=True)
    descripcion = models.CharField("descripción", max_length=200, blank=True)
    fecha = models.DateField(null=True, blank=True)
    estado = models.CharField(max_length=12, choices=Estado.choices)
    # Códigos de `registros.identidad.DISCREPANCIAS`; nunca los datos recibidos.
    discrepancias = models.JSONField(default=list, blank=True)
    asociada_por = models.ForeignKey(
        "accounts.Usuario", on_delete=models.PROTECT, related_name="imagenes_asociadas")
    asociada_at = models.DateTimeField(auto_now_add=True)
    revisada_por = models.ForeignKey(
        "accounts.Usuario", on_delete=models.PROTECT, null=True, blank=True, related_name="imagenes_revisadas")
    revisada_at = models.DateTimeField(null=True, blank=True)
    motivo = models.CharField("motivo de la revisión", max_length=300, blank=True)

    class Meta:
        verbose_name = "referencia a imágenes"
        verbose_name_plural = "referencias a imágenes"
        ordering = ["-id"]
        constraints = [
            # Un estudio DICOM es de un solo estudio de PLEXO, y al revés. Lo
            # descartado queda como historia y no ocupa el lugar.
            models.UniqueConstraint(fields=["study_uid"], condition=~Q(estado="rechazada"), name="img_uid_unico"),
            models.UniqueConstraint(fields=["estudio"], condition=~Q(estado="rechazada"), name="img_estudio_unico"),
        ]

    def __str__(self):
        return f"Imágenes del estudio {self.estudio_id}"


class AccesoVisor(models.Model):
    """
    Permiso temporal de una persona para ver UN estudio.

    Nace como un ticket de un solo uso (viaja en la URL) y se canjea por una
    cookie. De los dos se guarda sólo la huella.
    """

    referencia = models.ForeignKey(ReferenciaDicom, on_delete=models.CASCADE, related_name="accesos")
    usuario = models.ForeignKey("accounts.Usuario", on_delete=models.CASCADE, related_name="accesos_visor")
    # Cerrar sesión en PLEXO también cierra el visor.
    sesion = models.ForeignKey(
        "accounts.SesionInstitucional", on_delete=models.CASCADE, null=True, blank=True, related_name="accesos_visor")
    ticket_hash = models.CharField(max_length=64, unique=True)
    ticket_vence = models.DateTimeField()
    cookie_hash = models.CharField(max_length=64, unique=True, null=True)
    vence = models.DateTimeField(null=True, db_index=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "acceso al visor"
        verbose_name_plural = "accesos al visor"
        ordering = ["-id"]
