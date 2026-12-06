"""Hash Jenkins (joaat) usado por GTA V / FiveM.

Las estructuras internas de los .ymap y .ytyp guardan hashes en lugar de
nombres. Este modulo permite comparar nombres de arquetipos y estructuras.
"""

from __future__ import annotations


def joaat(texto: str) -> int:
    """Devuelve el hash joaat (32 bits) de un texto.

    Para nombres de arquetipos GTA V usa el nombre en minusculas.
    Para nombres de estructuras (CMapData, CEntityDef, ...) se usa el
    nombre con mayusculas y minusculas exactas.
    """

    datos = texto.encode("utf-8", errors="replace")
    return joaat_bytes(datos)


def joaat_bytes(datos: bytes) -> int:
    """Version de joaat que trabaja directamente con bytes."""

    h = 0
    for byte in datos:
        h = (h + byte) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    h = (h + (h << 15)) & 0xFFFFFFFF
    return h & 0xFFFFFFFF


def hash_arquetipo(nombre: str) -> int:
    """Hash tal como se guarda para un arquetipo en un ymap/ytyp."""

    return joaat(nombre.strip().lower())


# Hashes de estructuras usados por el formato Meta.
HASH_CMAPDATA = 3545841574
HASH_CENTITYDEF = 3461354627
HASH_CMLOINSTANCEDEF = 164374718
HASH_CMAPTYPES = 3649811809
HASH_CBASEARCHETYPEDEF = 2195127427
HASH_CTIMEARCHETYPEDEF = 1991296364
HASH_CMLOARCHETYPEDEF = 273704021
HASH_CMLOROOMDEF = 186126833
HASH_CMLOPORTALDEF = 2572186314
HASH_CMLOENTITYSET = 3601308153
HASH_STRING = 3358528679

# Tipos de arquetipo que pueden aparecer en la lista de un ytyp.
HASHES_ARQUETIPOS = {
    HASH_CBASEARCHETYPEDEF,
    HASH_CTIMEARCHETYPEDEF,
    HASH_CMLOARCHETYPEDEF,
}
