"""Efecto de historia clínica: alta de la HC, recetas y estudios (#27)."""
from __future__ import annotations

from django.utils import timezone

from apps.registros.models import Estudio, HistoriaClinica, Receta

__all__ = ["asegurar_historia", "historia_de", "emitir_receta", "solicitar_estudio"]


def asegurar_historia(caso) -> None:
    """Garantiza que el paciente del caso tenga su historia clínica (ingreso = HC)."""
    if caso.ciudadano_id:
        HistoriaClinica.objects.get_or_create(ciudadano=caso.ciudadano)


def historia_de(caso) -> HistoriaClinica:
    """Historia clínica del paciente del caso. Precondición: `caso.ciudadano_id` (lo valida el llamador)."""
    asegurar_historia(caso)
    return caso.ciudadano.historia_clinica


def emitir_receta(historia, detalle: str, autor=None) -> Receta:
    """Persiste una receta en la historia clínica."""
    return Receta.objects.create(
        historia=historia, detalle=detalle,
        autor=autor if (autor and autor.is_authenticated) else None,
    )


def solicitar_estudio(historia, tipo: str, autor=None) -> Estudio:
    """Persiste un estudio pendiente en la historia clínica."""
    from apps.simulacion.contexto import autor_real

    # `Estudio.autor` es texto: `pre_save` no lo corrige si se simula un perfil.
    firmante = autor_real(autor)
    return Estudio.objects.create(
        historia=historia, tipo=tipo, fecha=timezone.now().date(),
        autor=(firmante.nombre_completo if (firmante and firmante.is_authenticated) else ""),
    )
