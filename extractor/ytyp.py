"""Lectura de archivos .ytyp (binarios RSC7 y XML de CodeWalker).

El ytyp es el que declara que arquetipos son MLO. Se usa para saber si una
entidad de un ymap es la colocacion de un interior (MLO) o un prop normal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional
from xml.etree import ElementTree as ET

from .joaat import (
    HASH_CMAPTYPES,
    HASH_CMLOARCHETYPEDEF,
    HASHES_ARQUETIPOS,
    hash_arquetipo,
)
from .rsc7 import (
    Rsc7Error,
    decode_meta_pointer,
    meta_array_records,
    prepare_rsc7,
    read_meta_blocks,
    u16,
    u32,
    u64,
)
from .ymap import _hijo, _hijos, _local, _texto, _valor_int


class YtypError(Exception):
    """Error al leer un ytyp."""


@dataclass
class ArquetipoInfo:
    name_hash: int
    nombre: Optional[str] = None
    es_mlo: bool = False
    source_file: str = ""


@dataclass
class YtypFile:
    source_file: str
    arquetipos: dict[int, ArquetipoInfo] = field(default_factory=dict)
    formato: str = "binario"

    @property
    def mlo_hashes(self) -> set[int]:
        return {h for h, a in self.arquetipos.items() if a.es_mlo}

    @property
    def mlo_nombres(self) -> dict[int, str]:
        return {
            h: a.nombre
            for h, a in self.arquetipos.items()
            if a.es_mlo and a.nombre
        }


# ---------------------------------------------------------------------------
# Parser binario
# ---------------------------------------------------------------------------


def _parsear_ytyp_binario(datos: bytes, source_file: str) -> YtypFile:
    system, graphics = prepare_rsc7(datos)
    bloques = read_meta_blocks(system, graphics)

    bloque_mapa = next(
        (b for b in bloques if b.name_hash == HASH_CMAPTYPES), None
    )
    if bloque_mapa is None:
        raise YtypError("No se encontro el bloque CMapTypes en el ytyp.")

    d = bloque_mapa.data
    if len(d) < 40:
        raise YtypError("El bloque CMapTypes es demasiado corto.")

    # CMapTypes.archetypes: puntero Meta en offset 24, count u16 en 32.
    puntero = u64(d, 24)
    cantidad = u16(d, 32)

    resultado = YtypFile(source_file=source_file, formato="binario")
    if not puntero or not cantidad:
        return resultado

    decodificado = decode_meta_pointer(puntero)
    if decodificado is None:
        return resultado
    idx_array, off_array = decodificado
    if idx_array < 0 or idx_array >= len(bloques):
        return resultado

    array = bloques[idx_array].data
    for i in range(cantidad):
        inicio = off_array + i * 8
        if inicio + 8 > len(array):
            break
        ptr = u64(array, inicio)
        dec = decode_meta_pointer(ptr)
        if dec is None:
            continue
        idx_bloque, off_bloque = dec
        if idx_bloque < 0 or idx_bloque >= len(bloques):
            continue
        bloque = bloques[idx_bloque]
        if bloque.name_hash not in HASHES_ARQUETIPOS:
            continue

        base = bloque.data[off_bloque : off_bloque + 144]
        if len(base) < 144:
            continue

        name_hash = u32(base, 88)
        if name_hash == 0:
            name_hash = u32(base, 112)
        if name_hash == 0:
            continue

        es_mlo = bloque.name_hash == HASH_CMLOARCHETYPEDEF
        resultado.arquetipos[name_hash] = ArquetipoInfo(
            name_hash=name_hash,
            nombre=None,
            es_mlo=es_mlo,
            source_file=source_file,
        )

    return resultado


# ---------------------------------------------------------------------------
# Parser XML
# ---------------------------------------------------------------------------


def _parsear_ytyp_xml(datos: bytes, source_file: str) -> YtypFile:
    try:
        root = ET.fromstring(datos)
    except ET.ParseError as exc:
        raise YtypError(f"XML invalido: {exc}") from exc

    if _local(root.tag) != "CMapTypes":
        candidato = None
        for elem in root.iter():
            if _local(elem.tag) == "CMapTypes":
                candidato = elem
                break
        if candidato is None:
            raise YtypError("El XML no contiene un nodo CMapTypes.")
        root = candidato

    resultado = YtypFile(source_file=source_file, formato="xml")
    contenedor = _hijo(root, "archetypes")
    if contenedor is None:
        return resultado

    for item in _hijos(contenedor, "Item"):
        tipo = item.get("type", "CBaseArchetypeDef")
        nombre = _texto(item, "name")
        if not nombre:
            nombre = _texto(item, "assetName")
        if not nombre:
            continue

        name_hash = hash_arquetipo(nombre)
        es_mlo = tipo == "CMloArchetypeDef"
        resultado.arquetipos[name_hash] = ArquetipoInfo(
            name_hash=name_hash,
            nombre=nombre,
            es_mlo=es_mlo,
            source_file=source_file,
        )

    return resultado


# ---------------------------------------------------------------------------
# Entrada publica
# ---------------------------------------------------------------------------


def parse_ytyp(datos: bytes, source_file: str = "") -> YtypFile:
    """Detecta el formato y parsea un .ytyp binario o XML."""

    if len(datos) < 4:
        raise YtypError("El archivo esta vacio o es demasiado corto.")

    if datos[:4] in (b"RSC7", b"RSC8"):
        try:
            return _parsear_ytyp_binario(datos, source_file)
        except Rsc7Error as exc:
            raise YtypError(str(exc)) from exc

    encabezado = datos.lstrip()
    if encabezado.startswith(b"<") or datos[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return _parsear_ytyp_xml(datos, source_file)

    if encabezado.startswith(b"\xef\xbb\xbf<"):
        return _parsear_ytyp_xml(encabezado[3:], source_file)

    raise YtypError(
        "Formato de ytyp no reconocido. Se esperaba RSC7 o XML."
    )
