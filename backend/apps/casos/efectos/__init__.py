"""
Efectos extraídos del motor de ejecución (#27).

Contrato: un efecto recibe entradas ya validadas, persiste y devuelve lo que
creó. NO autoriza, NO registra `EventoCaso`, NO abre transacciones: eso sigue
siendo del motor (coordinador). Un efecto nunca debe importar
`apps.casos.motor`; el motor depende de `efectos`, no al revés.
"""
