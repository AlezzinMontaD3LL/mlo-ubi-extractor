"""Lectura de archivos .ymap (binarios RSC7 y XML de CodeWalker)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional
from xml.etree import ElementTree as ET

from .joaat import (
    HASH_CENTITYDEF,
    HASH_CMLOINSTANCEDEF,
    HASH_CMAPDATA,
    hash_arquetipo,
)
from .rsc7 import (
    Rsc7Error,
    decode_meta_pointer,
    f32,
    i32,
    meta_array_records,
    prepare_rsc7,
    read_entity,
    read_meta_blocks,
    read_meta_u32_array,
    u16,
    u32,
    u64,
    vec3,
    vec4,
)

NIVELES_LOD = {
    "LODTYPES_DEPTH_HD": 0,
    "LODTYPES_DEPTH_LOD": 1,
    "LODTYPES_DEPTH_SLOD1": 2,
    "LODTYPES_DEPTH_SLOD2": 3,
    "LODTYPES_DEPTH_SLOD3": 4,
    "LODTYPES_DEPTH_ORPHANHD": 5,
    "LODTYPES_DEPTH_SLOD4": 6,
}


class YmapError(Exception):
    """Error al leer un ymap."""


@dataclass
class YmapHeader:
    name_hash: int = 0
    name: Optional[str] = None
    parent_hash: int = 0
    parent: Optional[str] = None
    flags: int = 0
    content_flags: int = 0
    streaming_extents_min: tuple[float, float, float] = (0.0, 0.0, 0.0)
    streaming_extents_max: tuple[float, float, float] = (0.0, 0.0, 0.0)
    entities_extents_min: tuple[float, float, float] = (0.0, 0.0, 0.0)
    entities_extents_max: tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass
class YmapEntity:
    archetype_hash: int = 0
    archetype_name: Optional[str] = None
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
    entity_type: str = "CEntityDef"
    group_id: Optional[int] = None
    floor_id: Optional[int] = None
    default_entity_sets: list[int] = field(default_factory=list)
    num_exit_portals: Optional[int] = None
    source_file: str = ""
    map_name: Optional[str] = None
    map_name_hash: int = 0
    map_content_flags: int = 0


@dataclass
class YmapFile:
    source_file: str
    header: YmapHeader
    entities: list[YmapEntity]
    formato: str  # "binario" o "xml"


# ---------------------------------------------------------------------------
# Utilidades XML
# ---------------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _hijos(elemento: ET.Element, nombre: str) -> list[ET.Element]:
    return [h for h in list(elemento) if _local(h.tag) == nombre]


def _hijo(elemento: ET.Element, nombre: str) -> Optional[ET.Element]:
    for h in list(elemento):
        if _local(h.tag) == nombre:
            return h
    return None


def _texto(elemento: ET.Element, nombre: str, default: str = "") -> str:
    h = _hijo(elemento, nombre)
    if h is None or h.text is None:
        return default
    return h.text.strip()


def _valor_int(elemento: ET.Element, nombre: str, default: int = 0) -> int:
    h = _hijo(elemento, nombre)
    if h is None:
        return default
    crudo = h.get("value")
    if crudo is None:
        crudo = (h.text or "").strip()
    try:
        return int(crudo, 0)
    except (TypeError, ValueError):
        return default


def _valor_float(elemento: ET.Element, nombre: str, default: float = 0.0) -> float:
    h = _hijo(elemento, nombre)
    if h is None:
        return default
    crudo = h.get("value")
    if crudo is None:
        crudo = (h.text or "").strip()
    try:
        valor = float(crudo)
        return valor if math.isfinite(valor) else default
    except (TypeError, ValueError):
        return default


def _vector(
    elemento: ET.Element, nombre: str
) -> Optional[tuple[float, float, float]]:
    h = _hijo(elemento, nombre)
    if h is None:
        return None
    try:
        x = float(h.get("x", "0"))
        y = float(h.get("y", "0"))
        z = float(h.get("z", "0"))
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x, y, z)):
        return None
    return (x, y, z)


def _quaternion(
    elemento: ET.Element, nombre: str
) -> tuple[float, float, float, float]:
    h = _hijo(elemento, nombre)
    if h is None:
        return (0.0, 0.0, 0.0, 1.0)
    try:
        valores = (
            float(h.get("x", "0")),
            float(h.get("y", "0")),
            float(h.get("z", "0")),
            float(h.get("w", "1")),
        )
    except (TypeError, ValueError):
        return (0.0, 0.0, 0.0, 1.0)
    if not all(math.isfinite(v) for v in valores):
        return (0.0, 0.0, 0.0, 1.0)
    return valores


# ---------------------------------------------------------------------------
# Parser XML
# ---------------------------------------------------------------------------


def _parsear_ymap_xml(datos: bytes, source_file: str) -> YmapFile:
    try:
        root = ET.fromstring(datos)
    except ET.ParseError as exc:
        raise YmapError(f"XML invalido: {exc}") from exc

    if _local(root.tag) != "CMapData":
        # Algunos exportadores agregan un nodo contenedor.
        candidato = None
        for elem in root.iter():
            if _local(elem.tag) == "CMapData":
                candidato = elem
                break
        if candidato is None:
            raise YmapError("El XML no contiene un nodo CMapData.")
        root = candidato

    nombre = _texto(root, "name")
    padre = _texto(root, "parent")
    header = YmapHeader(
        name=nombre or None,
        name_hash=hash_arquetipo(nombre) if nombre else 0,
        parent=padre or None,
        parent_hash=hash_arquetipo(padre) if padre else 0,
        flags=_valor_int(root, "flags"),
        content_flags=_valor_int(root, "contentFlags"),
        streaming_extents_min=_vector(root, "streamingExtentsMin")
        or (0.0, 0.0, 0.0),
        streaming_extents_max=_vector(root, "streamingExtentsMax")
        or (0.0, 0.0, 0.0),
        entities_extents_min=_vector(root, "entitiesExtentsMin")
        or (0.0, 0.0, 0.0),
        entities_extents_max=_vector(root, "entitiesExtentsMax")
        or (0.0, 0.0, 0.0),
    )

    entidades: list[YmapEntity] = []
    contenedor = _hijo(root, "entities")
    if contenedor is not None:
        for item in _hijos(contenedor, "Item"):
            tipo = item.get("type", "CEntityDef")
            nombre_arq = _texto(item, "archetypeName")
            posicion = _vector(item, "position")
            if posicion is None:
                continue

            lod_texto = _texto(item, "lodLevel", "LODTYPES_DEPTH_ORPHANHD")
            lod_nivel = NIVELES_LOD.get(lod_texto.upper(), 5)

            escala_xy = _valor_float(item, "scaleXY", 1.0)
            escala_z = _valor_float(item, "scaleZ", 1.0)
            if escala_xy == 0.0:
                escala_xy = 1.0
            if escala_z == 0.0:
                escala_z = 1.0

            entidad = YmapEntity(
                archetype_hash=hash_arquetipo(nombre_arq)
                if nombre_arq
                else 0,
                archetype_name=nombre_arq or None,
                flags=_valor_int(item, "flags"),
                guid=_valor_int(item, "guid"),
                position=posicion,
                rotation=_quaternion(item, "rotation"),
                scale_xy=escala_xy,
                scale_z=escala_z,
                parent_index=_valor_int(item, "parentIndex", -1),
                lod_dist=_valor_float(item, "lodDist"),
                child_lod_dist=_valor_float(item, "childLodDist", -1.0),
                lod_level=lod_nivel,
                num_children=_valor_int(item, "numChildren"),
                is_mlo_instance=tipo == "CMloInstanceDef",
                entity_type=tipo,
                source_file=source_file,
                map_name=header.name,
                map_name_hash=header.name_hash,
                map_content_flags=header.content_flags,
            )

            if tipo == "CMloInstanceDef":
                entidad.group_id = _valor_int(item, "groupId")
                entidad.floor_id = _valor_int(item, "floorId")
                entidad.num_exit_portals = _valor_int(item, "numExitPortals")
                sets = _hijo(item, "defaultEntitySets")
                if sets is not None:
                    for set_item in _hijos(sets, "Item"):
                        texto_set = (set_item.text or "").strip()
                        if texto_set:
                            entidad.default_entity_sets.append(
                                hash_arquetipo(texto_set)
                            )

            entidades.append(entidad)

    return YmapFile(
        source_file=source_file,
        header=header,
        entities=entidades,
        formato="xml",
    )


# ---------------------------------------------------------------------------
# Parser binario
# ---------------------------------------------------------------------------


def _parsear_ymap_binario(datos: bytes, source_file: str) -> YmapFile:
    system, graphics = prepare_rsc7(datos)
    bloques = read_meta_blocks(system, graphics)

    bloque_mapa = next(
        (b for b in bloques if b.name_hash == HASH_CMAPDATA), None
    )
    if bloque_mapa is None:
        raise YmapError("No se encontro el bloque CMapData en el ymap.")

    d = bloque_mapa.data
    if len(d) < 96:
        raise YmapError("El bloque CMapData es demasiado corto.")

    header = YmapHeader(
        name_hash=u32(d, 8),
        parent_hash=u32(d, 12),
        flags=u32(d, 16),
        content_flags=u32(d, 20),
        streaming_extents_min=vec3(d, 32),
        streaming_extents_max=vec3(d, 48),
        entities_extents_min=vec3(d, 64),
        entities_extents_max=vec3(d, 80),
    )

    entidades: list[YmapEntity] = []
    if len(d) >= 112:
        puntero_array = u64(d, 96)
        cantidad = u16(d, 104)
        if puntero_array and cantidad:
            decodificado = decode_meta_pointer(puntero_array)
            if decodificado is not None:
                idx_array, off_array = decodificado
                if 0 <= idx_array < len(bloques):
                    array = bloques[idx_array].data
                    for i in range(cantidad):
                        inicio_ptr = off_array + i * 8
                        if inicio_ptr + 8 > len(array):
                            break
                        ptr_entidad = u64(array, inicio_ptr)
                        dec_ent = decode_meta_pointer(ptr_entidad)
                        if dec_ent is None:
                            continue
                        idx_bloque, off_entidad = dec_ent
                        if idx_bloque < 0 or idx_bloque >= len(bloques):
                            continue
                        bloque = bloques[idx_bloque]
                        if bloque.name_hash not in (
                            HASH_CENTITYDEF,
                            HASH_CMLOINSTANCEDEF,
                        ):
                            continue
                        crudo = bloque.data[off_entidad : off_entidad + 160]
                        if len(crudo) < 128:
                            continue
                        es_mlo = bloque.name_hash == HASH_CMLOINSTANCEDEF
                        base = read_entity(crudo, es_mlo)

                        entidad = YmapEntity(
                            archetype_hash=base.archetype_hash,
                            flags=base.flags,
                            guid=base.guid,
                            position=base.position,
                            rotation=base.rotation,
                            scale_xy=base.scale_xy or 1.0,
                            scale_z=base.scale_z or 1.0,
                            parent_index=base.parent_index,
                            lod_dist=base.lod_dist,
                            child_lod_dist=base.child_lod_dist,
                            lod_level=base.lod_level,
                            num_children=base.num_children,
                            is_mlo_instance=es_mlo,
                            entity_type=(
                                "CMloInstanceDef"
                                if es_mlo
                                else "CEntityDef"
                            ),
                            group_id=base.group_id,
                            floor_id=base.floor_id,
                            num_exit_portals=base.num_exit_portals,
                            source_file=source_file,
                            map_name_hash=header.name_hash,
                            map_content_flags=header.content_flags,
                        )

                        if es_mlo and len(crudo) >= 160:
                            entidad.default_entity_sets = read_meta_u32_array(
                                bloques, crudo, 136
                            )

                        entidades.append(entidad)

    return YmapFile(
        source_file=source_file,
        header=header,
        entities=entidades,
        formato="binario",
    )


# ---------------------------------------------------------------------------
# Entrada publica
# ---------------------------------------------------------------------------


def parse_ymap(datos: bytes, source_file: str = "") -> YmapFile:
    """Detecta el formato y parsea un .ymap binario o XML."""

    if len(datos) < 4:
        raise YmapError("El archivo esta vacio o es demasiado corto.")

    if datos[:4] == b"RSC7" or datos[:4] == b"RSC8":
        try:
            return _parsear_ymap_binario(datos, source_file)
        except Rsc7Error as exc:
            raise YmapError(str(exc)) from exc

    encabezado = datos.lstrip()
    if encabezado.startswith(b"<") or datos[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return _parsear_ymap_xml(datos, source_file)

    # Algunos archivos tienen BOM UTF-8.
    if encabezado.startswith(b"\xef\xbb\xbf<"):
        return _parsear_ymap_xml(encabezado[3:], source_file)

    raise YmapError(
        "Formato de ymap no reconocido. Se esperaba RSC7 o XML."
    )
