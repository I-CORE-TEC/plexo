"""
Normalización de contactos del paciente (canal con el paciente, RN1).

Un número se compara y se usa para enviar como E.164 (`+541155551234`), no como
lo escribió el administrativo: «11 5555-1234», «(011) 5555 1234» y
«+54 11 5555-1234» son la misma persona. Lo que no se puede interpretar se
rechaza con un mensaje claro en lugar de guardarse sucio: un número malo
guardado es un aviso que no llega y que nadie sabe que no llegó.

Se acepta lo que la librería considera un número válido de la región, sin
exigir que sea «móvil»: en Argentina «11 5555-1234» se parsea como línea fija
porque falta el 15, aunque es lo que la gente dicta como su celular. No se
reescribe el número: «011 15 5555-1234» queda `+5491155551234` y «11 5555-1234»
queda `+541155551234`, tal como lo interpreta la librería.
"""
import phonenumbers
from django.core.exceptions import ValidationError
from django.core.validators import EmailValidator

PAIS_POR_DEFECTO = "AR"
_validar_correo = EmailValidator(message="Ingresá un correo electrónico válido.")


def normalizar_celular(valor, pais=PAIS_POR_DEFECTO) -> str:
    """E.164 del número, o `ValidationError` en castellano."""
    texto = str(valor or "").strip()
    mensaje = "Ingresá un número de teléfono válido (por ejemplo 11 5555-1234)."
    if not texto:
        raise ValidationError(mensaje)
    try:
        numero = phonenumbers.parse(texto, (pais or PAIS_POR_DEFECTO).upper())
    except phonenumbers.NumberParseException:
        raise ValidationError(mensaje)
    if not phonenumbers.is_valid_number(numero):
        raise ValidationError(mensaje)
    return phonenumbers.format_number(numero, phonenumbers.PhoneNumberFormat.E164)


def normalizar_correo(valor) -> str:
    """Correo en minúsculas y validado, o `ValidationError`."""
    texto = str(valor or "").strip().lower()
    _validar_correo(texto)
    return texto


def normalizar_contacto(tipo, valor, pais=PAIS_POR_DEFECTO) -> str:
    if tipo == "celular":
        return normalizar_celular(valor, pais)
    if tipo == "correo":
        return normalizar_correo(valor)
    raise ValidationError("Tipo de contacto no válido.")
