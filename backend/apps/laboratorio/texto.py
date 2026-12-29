import unicodedata


def plano(texto):
    """Minúsculas y sin acentos, para comparar y buscar."""
    descompuesto = unicodedata.normalize("NFKD", str(texto or ""))
    return " ".join("".join(c for c in descompuesto if not unicodedata.combining(c)).lower().split())
