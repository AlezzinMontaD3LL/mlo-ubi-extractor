"""Lector del contenedor RSC7 y del formato Meta de GTA V.

Los archivos .ymap y .ytyp de FiveM/GTA V son recursos RSC7 comprimidos.
Dentro llevan una tabla de bloques Meta. Este modulo descomprime el recurso,
lee esa tabla y expone utilidades para recorrer punteros, arrays y strings.

La implementacion sigue el formato documentado por CodeWalker y por
rage-formats. No se necesita GTA V instalado.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass, field
from typing import Iterable, Optional

RSC7_MAGIC = 0x37435352  # "RSC7"
RSC8_MAGIC = 0x38435352  # "RSC8" (Enhanced, no soportado)
FXAP_MAGIC = 0x50415846  # "FXAP" (asset escrow de FiveM)

SYSTEM_BASE = 0x50000000
GRAPHICS_BASE = 0x60000000

# Hashes de estructuras que se usan al leer entidades. Deben coincidir con
# joaat.HASH_CENTITYDEF y joaat.HASH_CMLOINSTANCEDEF.
HASH_CENTITYDEF_LOCAL = 3461354627
HASH_CMLOINSTANCEDEF_LOCAL = 164374718

# Limite de seguridad para no descomprimir archivos gigantes por error.
MAX_RECURSO_BYTES = 512 * 1024 * 1024


class Rsc7Error(Exception):
    """Error al leer un recurso RSC7/Meta."""


@dataclass
class MetaBlock:
    """Un bloque de datos Meta (estructura + bytes)."""

    name_hash: int
    data: bytes
    system_offset: Optional[int] = None


@dataclass
class RawEntity:
    """CEntityDef / CMloInstanceDef leido directamente del binario."""

    archetype_hash: int = 0
    flags: int = 0
    guid: int = 0
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    scale_xy: float = 1.0
    scale_z: float = 1.0
    parent_index: int = -1
    lod_dist: float = 0.0
    child_lod_dist: float = -1.0
    lod_level: int = 5
    num_children: int = 0
    is_mlo_instance: bool = False
    group_id: Optional[int] = None
    floor_id: Optional[int] = None
    default_entity_sets: list[int] = field(default_factory=list)
    num_exit_portals: Optional[int] = None


# ---------------------------------------------------------------------------
# Lectura basica little-endian
# ---------------------------------------------------------------------------


def u16(datos: bytes, offset: int) -> int:
    if offset < 0 or offset + 2 > len(datos):
        return 0
    return struct.unpack_from("<H", datos, offset)[0]


def u32(datos: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(datos):
        return 0
    return struct.unpack_from("<I", datos, offset)[0]


def i32(datos: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(datos):
        return 0
    return struct.unpack_from("<i", datos, offset)[0]


def u64(datos: bytes, offset: int) -> int:
    if offset < 0 or offset + 8 > len(datos):
        return 0
    return struct.unpack_from("<Q", datos, offset)[0]


def f32(datos: bytes, offset: int) -> float:
    if offset < 0 or offset + 4 > len(datos):
        return 0.0
    valor = struct.unpack_from("<f", datos, offset)[0]
    return valor if math.isfinite(valor) else 0.0


def vec3(datos: bytes, offset: int) -> tuple[float, float, float]:
    return (f32(datos, offset), f32(datos, offset + 4), f32(datos, offset + 8))


def vec4(datos: bytes, offset: int) -> tuple[float, float, float, float]:
    return (
        f32(datos, offset),
        f32(datos, offset + 4),
        f32(datos, offset + 8),
        f32(datos, offset + 12),
    )


# ---------------------------------------------------------------------------
# RSC7: cabecera, descompresion y secciones
# ---------------------------------------------------------------------------


def resource_size_from_flags(flags: int) -> int:
    """Tamano en bytes descrito por una palabra de flags RSC7."""

    s0 = ((flags >> 27) & 0x1) << 0
    s1 = ((flags >> 26) & 0x1) << 1
    s2 = ((flags >> 25) & 0x1) << 2
    s3 = ((flags >> 24) & 0x1) << 3
    s4 = ((flags >> 17) & 0x7F) << 4
    s5 = ((flags >> 11) & 0x3F) << 5
    s6 = ((flags >> 7) & 0xF) << 6
    s7 = ((flags >> 5) & 0x3) << 7
    s8 = ((flags >> 4) & 0x1) << 8
    ss = flags & 0xF
    base_size = 0x200 << ss
    return base_size * (s0 + s1 + s2 + s3 + s4 + s5 + s6 + s7 + s8)


def es_fxap(datos: bytes) -> bool:
    return len(datos) >= 4 and u32(datos, 0) == FXAP_MAGIC


def es_rsc8(datos: bytes) -> bool:
    return len(datos) >= 4 and u32(datos, 0) == RSC8_MAGIC


def prepare_rsc7(datos: bytes) -> tuple[bytes, bytes]:
    """Descomprime un RSC7 y devuelve (seccion_sistema, seccion_graficos)."""

    if len(datos) < 16:
        raise Rsc7Error("El archivo es demasiado corto para ser un RSC7.")

    magic = u32(datos, 0)
    if magic == FXAP_MAGIC:
        raise Rsc7Error(
            "El archivo esta encriptado con FXAP (asset escrow de FiveM). "
            "No se puede leer sin la clave del recurso."
        )
    if magic == RSC8_MAGIC:
        raise Rsc7Error(
            "El archivo usa el formato RSC8 (GTA V Enhanced). "
            "Esta herramienta trabaja con RSC7 (FiveM / GTA V Legacy)."
        )
    if magic != RSC7_MAGIC:
        raise Rsc7Error(
            f"No es un recurso RSC7 valido (magic = 0x{magic:08X})."
        )

    system_flags = u32(datos, 8)
    graphics_flags = u32(datos, 12)
    sys_size = resource_size_from_flags(system_flags)
    gfx_size = resource_size_from_flags(graphics_flags)
    total = sys_size + gfx_size

    if total <= 0:
        raise Rsc7Error("El recurso declara un tamano de 0 bytes.")
    if total > MAX_RECURSO_BYTES:
        raise Rsc7Error(
            f"El recurso declara {total / (1024 * 1024):.1f} MB; "
            "se rechaza por seguridad."
        )

    cuerpo = datos[16:]

    # La mayoria de recursos usan deflate raw. Unos pocos se guardan sin
    # comprimir; si zlib no produce nada, se interpreta el cuerpo tal cual.
    descomprimido = b""
    try:
        decomp = zlib.decompressobj(-15)
        descomprimido = decomp.decompress(cuerpo, total)
    except zlib.error:
        descomprimido = b""

    if not descomprimido:
        descomprimido = cuerpo[:total]

    if len(descomprimido) < sys_size:
        raise Rsc7Error(
            f"El recurso se descomprimio incompleto: {len(descomprimido)} "
            f"de {sys_size} bytes esperados."
        )

    system = descomprimido[:sys_size]
    graphics = descomprimido[sys_size : sys_size + gfx_size]
    return system, graphics


def resolve_va(
    va: int,
    system: bytes,
    graphics: bytes,
    length: int,
) -> Optional[bytes]:
    """Resuelve una direccion virtual RSC7 (0x5xxxxxxx / 0x6xxxxxxx)."""

    if va == 0 or length < 0:
        return None

    if (va & GRAPHICS_BASE) == GRAPHICS_BASE:
        base = GRAPHICS_BASE
        seccion = graphics
    elif (va & SYSTEM_BASE) == SYSTEM_BASE:
        base = SYSTEM_BASE
        seccion = system
    else:
        return None

    offset = va - base
    if offset < 0 or offset + length > len(seccion):
        return None
    return seccion[offset : offset + length]


def decode_meta_pointer(raw: int) -> Optional[tuple[int, int]]:
    """Decodifica un puntero Meta: (indice_de_bloque, offset).

    El bloque viene en los 12 bits bajos y es 1-based. El offset ocupa los
    siguientes 20 bits.
    """

    block_id = raw & 0xFFF
    if block_id == 0:
        return None
    offset = (raw >> 12) & 0xFFFFF
    return (block_id - 1, offset)


def read_meta_blocks(system: bytes, graphics: bytes) -> list[MetaBlock]:
    """Lee la tabla de bloques Meta del recurso."""

    if len(system) < 0x70:
        raise Rsc7Error("La cabecera Meta no cabe en la seccion de sistema.")

    header = system[:0x70]
    data_blocks_pointer = u64(header, 0x30)
    data_blocks_count = u16(header, 0x4C)

    if data_blocks_pointer == 0 or data_blocks_count == 0:
        raise Rsc7Error("El recurso no contiene bloques Meta.")

    tabla = resolve_va(
        data_blocks_pointer, system, graphics, data_blocks_count * 16
    )
    if tabla is None:
        raise Rsc7Error("La tabla de bloques Meta esta fuera de rango.")

    bloques: list[MetaBlock] = []
    for i in range(data_blocks_count):
        base = i * 16
        name_hash = u32(tabla, base)
        length = u32(tabla, base + 4)
        data_ptr = u64(tabla, base + 8)

        data = resolve_va(data_ptr, system, graphics, length) or b""
        system_offset = None
        if SYSTEM_BASE <= data_ptr < GRAPHICS_BASE:
            system_offset = data_ptr - SYSTEM_BASE

        bloques.append(
            MetaBlock(
                name_hash=name_hash,
                data=data,
                system_offset=system_offset,
            )
        )

    return bloques


# ---------------------------------------------------------------------------
# Arrays, strings y entidades Meta
# ---------------------------------------------------------------------------


def meta_array_records(
    bloques: list[MetaBlock],
    registro: bytes,
    offset: int,
    stride: int,
) -> list[bytes]:
    """Lee un array Meta (puntero empaquetado + count u16 8 bytes despues)."""

    if offset < 0 or offset + 10 > len(registro):
        return []
    count = u16(registro, offset + 8)
    if count == 0:
        return []

    decodificado = decode_meta_pointer(u64(registro, offset))
    if decodificado is None:
        return []
    indice_bloque, offset_bloque = decodificado
    if indice_bloque < 0 or indice_bloque >= len(bloques):
        return []

    data = bloques[indice_bloque].data
    if offset_bloque < 0 or offset_bloque >= len(data):
        return []

    # Nunca leer mas de lo que realmente existe en el bloque.
    disponibles = (len(data) - offset_bloque) // stride if stride > 0 else 0
    count = min(count, disponibles)
    if count <= 0:
        return []

    return [
        data[
            offset_bloque + i * stride : offset_bloque + (i + 1) * stride
        ]
        for i in range(count)
    ]


def read_meta_u32_array(
    bloques: list[MetaBlock], registro: bytes, offset: int
) -> list[int]:
    return [u32(reg, 0) for reg in meta_array_records(bloques, registro, offset, 4)]


def read_meta_string(
    bloques: list[MetaBlock], registro: bytes, offset: int
) -> Optional[str]:
    """Lee un CharPointer Meta (puntero + longitud u16)."""

    if offset < 0 or offset + 10 > len(registro):
        return None
    length = u16(registro, offset + 8)
    if length == 0:
        return ""
    decodificado = decode_meta_pointer(u64(registro, offset))
    if decodificado is None:
        return None
    indice_bloque, offset_bloque = decodificado
    if indice_bloque < 0 or indice_bloque >= len(bloques):
        return None
    data = bloques[indice_bloque].data
    if offset_bloque < 0 or offset_bloque + length > len(data):
        return None
    crudo = data[offset_bloque : offset_bloque + length]
    fin = crudo.find(b"\x00")
    if fin >= 0:
        crudo = crudo[:fin]
    return crudo.decode("utf-8", errors="replace").strip()


def read_entity(datos: bytes, es_instancia_mlo: bool = False) -> RawEntity:
    """Lee un CEntityDef (128 bytes) o CMloInstanceDef (160 bytes)."""

    if len(datos) < 128:
        raise Rsc7Error("La entidad Meta es demasiado corta.")

    entidad = RawEntity(
        archetype_hash=u32(datos, 8),
        flags=u32(datos, 12),
        guid=u32(datos, 16),
        position=vec3(datos, 32),
        rotation=vec4(datos, 48),
        scale_xy=f32(datos, 64),
        scale_z=f32(datos, 68),
        parent_index=i32(datos, 72),
        lod_dist=f32(datos, 76),
        child_lod_dist=f32(datos, 80),
        lod_level=u32(datos, 84),
        num_children=u32(datos, 88),
        is_mlo_instance=es_instancia_mlo,
    )

    if es_instancia_mlo and len(datos) >= 160:
        entidad.group_id = u32(datos, 128)
        entidad.floor_id = u32(datos, 132)
        # defaultEntitySets es un array Meta dentro de los 160 bytes.
        # Se parsea en ymap.py, donde se tienen los bloques.
        entidad.num_exit_portals = u32(datos, 152)

    return entidad


def iter_entity_pointers(
    bloques: list[MetaBlock],
    registro: bytes,
    offset: int,
) -> Iterable[tuple[int, RawEntity]]:
    """Recorre un Array_StructurePointer de entidades y devuelve (hash, entidad)."""

    for ptr_bytes in meta_array_records(bloques, registro, offset, 8):
        decodificado = decode_meta_pointer(u64(ptr_bytes, 0))
        if decodificado is None:
            continue
        indice_bloque, offset_bloque = decodificado
        if indice_bloque < 0 or indice_bloque >= len(bloques):
            continue
        bloque = bloques[indice_bloque]
        if bloque.name_hash not in (HASH_CENTITYDEF_LOCAL, HASH_CMLOINSTANCEDEF_LOCAL):
            continue
        datos = bloque.data[offset_bloque : offset_bloque + 160]
        if len(datos) < 128:
            continue
        es_mlo = bloque.name_hash == HASH_CMLOINSTANCEDEF_LOCAL
        yield bloque.name_hash, read_entity(datos, es_mlo)


# ---------------------------------------------------------------------------
# Escritura RSC7 (solo para tests y generacion de fixtures)
# ---------------------------------------------------------------------------


def rsc7_flags_for_size(size: int) -> int:
    """Palabra de flags que describe el menor conjunto de paginas >= size."""

    if size <= 0:
        size = 1
    for ss in range(16):
        base = 0x200 << ss
        units = (size + base - 1) // base
        campos = [
            (4, 256, 1),
            (5, 128, 3),
            (7, 64, 15),
            (11, 32, 63),
            (17, 16, 127),
            (24, 8, 1),
            (25, 4, 1),
            (26, 2, 1),
            (27, 1, 1),
        ]
        flags = ss
        for shift, page, cap in campos:
            n = min(units // page, cap)
            units -= n * page
            flags |= n << shift
        if units == 0:
            return flags
    raise Rsc7Error(f"{size} bytes es demasiado grande para una seccion RSC7.")


def build_rsc7(version: int, system: bytes, graphics: bytes = b"") -> bytes:
    """Construye un RSC7 comprimido. Utilidad para tests."""

    sys_flags = rsc7_flags_for_size(max(len(system), 1))
    gfx_flags = rsc7_flags_for_size(len(graphics)) if graphics else 0

    sys_flags = (sys_flags & 0x0FFFFFFF) | (((version >> 4) & 0xF) << 28)
    gfx_flags = (gfx_flags & 0x0FFFFFFF) | ((version & 0xF) << 28)

    sys_size = resource_size_from_flags(sys_flags)
    gfx_size = resource_size_from_flags(gfx_flags)

    cuerpo = bytearray(system)
    cuerpo.extend(b"\x00" * max(0, sys_size - len(cuerpo)))
    if graphics:
        cuerpo.extend(graphics)
        cuerpo.extend(b"\x00" * max(0, gfx_size - len(graphics)))

    compresor = zlib.compressobj(9, zlib.DEFLATED, -15)
    comprimido = compresor.compress(bytes(cuerpo)) + compresor.flush()

    cabecera = struct.pack(
        "<IIII", RSC7_MAGIC, version, sys_flags, gfx_flags
    )
    return cabecera + comprimido
