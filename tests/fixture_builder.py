"""Generadores de archivos .ymap/.ytyp de prueba (RSC7 + Meta)."""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path
from typing import Iterable, Optional

from extractor.joaat import (
    HASH_CMAPDATA,
    HASH_CMAPTYPES,
    HASH_CMLOARCHETYPEDEF,
    HASH_CMLOINSTANCEDEF,
    HASH_CENTITYDEF,
    hash_arquetipo,
)
from extractor.rsc7 import SYSTEM_BASE, build_rsc7


def _put_u16(datos: bytearray, off: int, valor: int) -> None:
    datos[off : off + 2] = struct.pack("<H", valor)


def _put_u32(datos: bytearray, off: int, valor: int) -> None:
    datos[off : off + 4] = struct.pack("<I", valor)


def _put_f32(datos: bytearray, off: int, valor: float) -> None:
    datos[off : off + 4] = struct.pack("<f", valor)


def _put_u64(datos: bytearray, off: int, valor: int) -> None:
    datos[off : off + 8] = struct.pack("<Q", valor)


def _put_vec3(datos: bytearray, off: int, valor: tuple[float, float, float]) -> None:
    _put_f32(datos, off, valor[0])
    _put_f32(datos, off + 4, valor[1])
    _put_f32(datos, off + 8, valor[2])


def _meta_ptr(bloque: int, offset: int = 0) -> int:
    return (bloque + 1) | (offset << 12)


def _put_array(
    datos: bytearray, off: int, bloque: int, offset: int, count: int
) -> None:
    _put_u64(datos, off, _meta_ptr(bloque, offset))
    _put_u16(datos, off + 8, count)


def _layout(
    bloques: list[tuple[int, bytes]],
) -> tuple[bytearray, list[int]]:
    """Construye una seccion Meta con tabla de bloques y datos alineados."""

    tabla_off = 0x70
    cursor = tabla_off + len(bloques) * 16
    cursor = (cursor + 15) & ~15
    offsets: list[int] = []
    for _hash, data in bloques:
        offsets.append(cursor)
        cursor = (cursor + len(data) + 15) & ~15

    system = bytearray(cursor + 0x100)
    _put_u64(system, 0x30, SYSTEM_BASE + tabla_off)
    _put_u16(system, 0x4C, len(bloques))

    for i, ((name_hash, data), off) in enumerate(zip(bloques, offsets)):
        base = tabla_off + i * 16
        _put_u32(system, base, name_hash)
        _put_u32(system, base + 4, len(data))
        _put_u64(system, base + 8, SYSTEM_BASE + off)
        system[off : off + len(data)] = data

    return system, offsets


def build_ymap(
    name: str = "test_map",
    entities: Optional[Iterable[dict]] = None,
    content_flags: int = 1,
    flags: int = 0,
    parent: Optional[str] = None,
) -> bytes:
    """Construye un .ymap binario RSC7 con las entidades indicadas.

    Cada entidad es un dict con: archetype, position, mlo (bool), lod_level,
    group_id, floor_id.
    """

    entities = list(entities or [])
    posiciones = [
        e.get("position", (0.0, 0.0, 0.0)) for e in entities
    ]
    if posiciones:
        lo = tuple(min(p[i] for p in posiciones) for i in range(3))
        hi = tuple(max(p[i] for p in posiciones) for i in range(3))
    else:
        lo = hi = (0.0, 0.0, 0.0)

    mapa = bytearray(368)
    _put_u32(mapa, 8, hash_arquetipo(name))
    if parent:
        _put_u32(mapa, 12, hash_arquetipo(parent))
    _put_u32(mapa, 16, flags)
    _put_u32(mapa, 20, content_flags)
    _put_vec3(mapa, 32, lo)
    _put_vec3(mapa, 48, hi)
    _put_vec3(mapa, 64, lo)
    _put_vec3(mapa, 80, hi)

    bloques: list[tuple[int, bytes]] = [(HASH_CMAPDATA, bytes(mapa))]

    # Bloque de punteros a entidades.
    ptr_array = bytearray(max(8, len(entities) * 8))
    bloques.append((0, bytes(ptr_array)))

    # Bloques de entidades.
    for i, ent in enumerate(entities):
        es_mlo = bool(ent.get("mlo", False))
        tamano = 160 if es_mlo else 128
        data = bytearray(tamano)
        _put_u32(data, 8, hash_arquetipo(str(ent.get("archetype", "prop_test"))))
        _put_u32(data, 12, int(ent.get("flags", 32)))
        _put_vec3(data, 32, tuple(ent.get("position", (0.0, 0.0, 0.0))))
        _put_f32(data, 60, 1.0)  # rotation w
        _put_f32(data, 64, float(ent.get("scale_xy", 1.0)))
        _put_f32(data, 68, float(ent.get("scale_z", 1.0)))
        _put_u32(data, 72, 0xFFFFFFFF)  # parentIndex = -1
        _put_f32(data, 76, float(ent.get("lod_dist", 100.0)))
        _put_f32(data, 80, float(ent.get("child_lod_dist", -1.0)))
        _put_u32(data, 84, int(ent.get("lod_level", 0)))
        _put_u32(data, 88, int(ent.get("num_children", 0)))
        if es_mlo:
            _put_u32(data, 128, int(ent.get("group_id", 0)))
            _put_u32(data, 132, int(ent.get("floor_id", 0)))
            _put_u64(data, 136, 0)
            _put_u16(data, 144, 0)
            _put_u32(data, 152, int(ent.get("num_exit_portals", 0)))
        bloques.append(
            (HASH_CMLOINSTANCEDEF if es_mlo else HASH_CENTITYDEF, bytes(data))
        )

    system, offsets = _layout(bloques)
    # CMapData.entities -> bloque 1
    _put_array(system, offsets[0] + 96, 1, 0, len(entities))
    # Punteros del array -> bloques 2..N
    for i in range(len(entities)):
        _put_u64(system, offsets[1] + i * 8, _meta_ptr(2 + i))

    return build_rsc7(2, bytes(system))


def build_ytyp(
    archetypes: Iterable[dict],
) -> bytes:
    """Construye un .ytyp binario con arquetipos (MLO o normales)."""

    archetypes = list(archetypes)
    cmaptypes = bytearray(80)
    bloques: list[tuple[int, bytes]] = [(HASH_CMAPTYPES, bytes(cmaptypes))]

    ptr_array = bytearray(max(8, len(archetypes) * 8))
    bloques.append((0, bytes(ptr_array)))

    for arq in archetypes:
        es_mlo = bool(arq.get("mlo", False))
        tamano = 240 if es_mlo else 144
        data = bytearray(tamano)
        nombre = str(arq.get("name", "test_mlo"))
        _put_f32(data, 8, float(arq.get("lod_dist", 100.0)))
        _put_vec3(data, 32, tuple(arq.get("bb_min", (0.0, 0.0, 0.0))))
        _put_vec3(data, 48, tuple(arq.get("bb_max", (10.0, 10.0, 4.0))))
        _put_u32(data, 88, hash_arquetipo(nombre))
        _put_u32(data, 92, 0)  # textureDictionary
        _put_u32(data, 100, 0)  # drawableDictionary
        _put_u32(data, 108, 0)  # assetType
        _put_u32(data, 112, hash_arquetipo(nombre))
        if es_mlo:
            # Arrays vacios: entities, rooms, portals, entitySets.
            for campo in (152, 168, 184, 200):
                _put_u64(data, campo, 0)
                _put_u16(data, campo + 8, 0)
        bloques.append(
            (HASH_CMLOARCHETYPEDEF if es_mlo else 2195127427, bytes(data))
        )

    system, offsets = _layout(bloques)
    _put_array(system, offsets[0] + 24, 1, 0, len(archetypes))
    for i in range(len(archetypes)):
        _put_u64(system, offsets[1] + i * 8, _meta_ptr(2 + i))

    return build_rsc7(2, bytes(system))


def build_zip(destino: Path, archivos: dict[str, bytes]) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zf:
        for nombre, datos in archivos.items():
            zf.writestr(nombre, datos)
    return destino


def xml_ymap(
    name: str,
    entities: Iterable[dict],
    content_flags: int = 1,
) -> bytes:
    lineas = [
        "<CMapData>",
        f"  <name>{name}</name>",
        "  <parent/>",
        "  <flags value=\"0\"/>",
        f"  <contentFlags value=\"{content_flags}\"/>",
        "  <streamingExtentsMin x=\"0\" y=\"0\" z=\"0\"/>",
        "  <streamingExtentsMax x=\"0\" y=\"0\" z=\"0\"/>",
        "  <entitiesExtentsMin x=\"0\" y=\"0\" z=\"0\"/>",
        "  <entitiesExtentsMax x=\"0\" y=\"0\" z=\"0\"/>",
        "  <entities>",
    ]
    for ent in entities:
        tipo = "CMloInstanceDef" if ent.get("mlo") else "CEntityDef"
        x, y, z = ent.get("position", (0.0, 0.0, 0.0))
        lineas.extend(
            [
                f"    <Item type=\"{tipo}\">",
                f"      <archetypeName>{ent.get('archetype', 'prop_test')}</archetypeName>",
                "      <flags value=\"32\"/>",
                "      <guid value=\"0\"/>",
                f"      <position x=\"{x}\" y=\"{y}\" z=\"{z}\"/>",
                "      <rotation x=\"0\" y=\"0\" z=\"0\" w=\"1\"/>",
                "      <scaleXY value=\"1\"/>",
                "      <scaleZ value=\"1\"/>",
                "      <parentIndex value=\"-1\"/>",
                "      <lodDist value=\"100\"/>",
                "      <childLodDist value=\"-1\"/>",
                "      <lodLevel>LODTYPES_DEPTH_HD</lodLevel>",
                "      <numChildren value=\"0\"/>",
                "      <priorityLevel>PRI_REQUIRED</priorityLevel>",
                "      <extensions/>",
                "      <ambientOcclusionMultiplier value=\"255\"/>",
                "      <artificialAmbientOcclusion value=\"255\"/>",
                "      <tintValue value=\"0\"/>",
                "    </Item>",
            ]
        )
    lineas.extend(["  </entities>", "</CMapData>"])
    return "\n".join(lineas).encode("utf-8")


def xml_ytyp(archetypes: Iterable[dict]) -> bytes:
    lineas = ["<CMapTypes>", "  <extensions/>", "  <archetypes>"]
    for arq in archetypes:
        tipo = "CMloArchetypeDef" if arq.get("mlo") else "CBaseArchetypeDef"
        nombre = arq.get("name", "test_mlo")
        lineas.extend(
            [
                f"    <Item type=\"{tipo}\">",
                "      <lodDist value=\"100\"/>",
                "      <flags value=\"0\"/>",
                "      <specialAttribute value=\"0\"/>",
                "      <bbMin x=\"0\" y=\"0\" z=\"0\"/>",
                "      <bbMax x=\"10\" y=\"10\" z=\"4\"/>",
                "      <bsCentre x=\"5\" y=\"5\" z=\"2\"/>",
                "      <bsRadius value=\"8\"/>",
                "      <hdTextureDist value=\"10\"/>",
                "      <lodModelName/>",
                "      <textureDictionary/>",
                "      <clipDictionary/>",
                "      <drawableDictionary/>",
                "      <physicsDictionary/>",
                "      <assetType>ASSET_TYPE_DRAWABLE</assetType>",
                f"      <assetName>{nombre}</assetName>",
                "      <extensions/>",
                f"      <name>{nombre}</name>",
            ]
        )
        if tipo == "CMloArchetypeDef":
            lineas.extend(
                [
                    "      <entities/>",
                    "      <rooms/>",
                    "      <portals/>",
                    "      <entitySets/>",
                    "      <timeCycleModifiers/>",
                ]
            )
        lineas.append("    </Item>")
    lineas.extend(["  </archetypes>", "</CMapTypes>"])
    return "\n".join(lineas).encode("utf-8")
