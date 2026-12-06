"""Escaneo de un mapeo y deteccion de las ubicaciones de sus MLO."""

from __future__ import annotations

import math
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .archives import ArchiveError, extraer_archivo
from .joaat import hash_arquetipo
from .ymap import YmapError, YmapFile, YmapEntity, parse_ymap
from .ytyp import YtypError, YtypFile, parse_ytyp

MAX_ARCHIVOS_ESCANEO = 100_000
MAX_BYTES_YMAP = 100 * 1024 * 1024
MAX_BYTES_TEXTO = 2 * 1024 * 1024
MAX_BYTES_XML_SNIFF = 4096

EXTENSIONES_TEXTO = {
    ".lua",
    ".json",
    ".txt",
    ".ini",
    ".cfg",
    ".md",
    ".xml",
    ".yml",
    ".yaml",
}

PALABRAS_GENERICAS = {
    "stream",
    "streams",
    "streaming",
    "data",
    "files",
    "file",
    "resource",
    "resources",
    "client",
    "server",
    "shared",
    "config",
    "configs",
    "fxmanifest",
    "readme",
    "license",
    "meta",
    "metadata",
    "audio",
    "texture",
    "textures",
    "script",
    "scripts",
    "source",
    "src",
    "build",
    "dist",
    "asset",
    "assets",
    "map",
    "maps",
    "mlo",
    "mlos",
    "milo",
    "milos",
    "interior",
    "interiors",
    "int",
    "ext",
    "lod",
    "lods",
    "hd",
    "slod",
    "props",
    "prop",
    "dependencies",
    "dependency",
    "locales",
    "html",
    "css",
    "js",
    "ui",
    "nui",
    "main",
    "index",
    "init",
    "manifest",
    "rpf",
    "ymap",
    "ytyp",
    "ydr",
    "ydd",
    "yft",
    "ybn",
    "ytd",
    "weapons",
    "vehicles",
    "peds",
    "custom",
}

PATRON_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_]{2,63}")

SUFIJOS_VARIANTES = (
    "_milo",
    "_mlo",
    "_interior",
    "_int",
    "_ext",
    "_lod",
    "_hd",
    "_slod1",
    "_slod2",
    "_slod3",
    "_slod4",
    "_props",
    "_prop",
    "_shell",
    "_shells",
    "_static",
    "_stream",
)


class ScanError(Exception):
    """Error general durante el escaneo."""


@dataclass
class MloPlacement:
    name: str
    name_hash: int
    position: tuple[float, float, float]
    source_file: str
    map_name: str = ""
    entity_type: str = "CEntityDef"
    confidence: str = "alta"
    is_lod: bool = False
    map_content_flags: int = 0
    rotation: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    group_id: Optional[int] = None
    floor_id: Optional[int] = None
    default_entity_sets: list[int] = field(default_factory=list)

    @property
    def x(self) -> float:
        return self.position[0]

    @property
    def y(self) -> float:
        return self.position[1]

    @property
    def z(self) -> float:
        return self.position[2]

    @property
    def heading(self) -> float:
        """Rumbo aproximado en grados (0-360)."""

        x, y, z, w = self.rotation
        siny = 2.0 * (w * z + x * y)
        cosy = 1.0 - 2.0 * (y * y + z * z)
        # La rotacion guardada en el ymap es la inversa.
        grados = -math.degrees(math.atan2(siny, cosy))
        return grados % 360.0

    @property
    def tipo_ubicacion(self) -> str:
        if self.is_lod:
            return "LOD"
        if self.entity_type == "CMloInstanceDef":
            return "MLO"
        return "MLO (arquetipo)"


@dataclass
class ScanStats:
    archivos: int = 0
    ymaps: int = 0
    ytyps: int = 0
    entidades: int = 0
    segundos: float = 0.0


@dataclass
class ScanResult:
    source: str
    placements: list[MloPlacement] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: ScanStats = field(default_factory=ScanStats)
    interior_ymaps: list[str] = field(default_factory=list)
    nombres_resueltos: int = 0


def _extraer_anidados(
    raiz: Path,
    profundidad: int = 0,
    max_profundidad: int = 2,
    progreso: Optional[Callable[[str], None]] = None,
) -> None:
    """Extrae ZIP/RAR/7z que esten dentro de la carpeta extraida."""

    if profundidad >= max_profundidad:
        return
    for archivo in list(raiz.rglob("*")):
        if not archivo.is_file():
            continue
        if archivo.suffix.lower() not in (".zip", ".rar", ".7z"):
            continue
        destino = archivo.parent / f"__extraido_{archivo.stem}"
        if destino.exists():
            continue
        try:
            if progreso:
                progreso(f"Extrayendo archivo interno: {archivo.name}")
            extraer_archivo(archivo, destino, progreso)
            _extraer_anidados(destino, profundidad + 1, max_profundidad, progreso)
        except ArchiveError:
            continue


def _leer_tokens(ruta: Path) -> list[str]:
    try:
        if ruta.stat().st_size > MAX_BYTES_TEXTO:
            return []
        datos = ruta.read_bytes()
    except OSError:
        return []

    if b"\x00" in datos[:2048]:
        return []

    texto = datos.decode("utf-8", errors="ignore")
    return PATRON_TOKEN.findall(texto)


def _variantes(nombre: str) -> list[str]:
    resultado = [nombre]
    bajo = nombre.lower()
    for sufijo in SUFIJOS_VARIANTES:
        if bajo.endswith(sufijo) and len(nombre) > len(sufijo) + 2:
            resultado.append(nombre[: -len(sufijo)])
            break
    return resultado


class _TablaNombres:
    """Relaciona hashes con posibles nombres encontrados en el paquete."""

    def __init__(self) -> None:
        self._mejores: dict[int, tuple[int, str]] = {}

    def agregar(self, nombre: str, prioridad: int) -> None:
        nombre = nombre.strip()
        if not nombre or len(nombre) > 80:
            return
        if nombre.lower() in PALABRAS_GENERICAS:
            return
        if not any(c.isalpha() for c in nombre):
            return

        for variante in _variantes(nombre):
            h = hash_arquetipo(variante)
            actual = self._mejores.get(h)
            if actual is None or prioridad < actual[0]:
                self._mejores[h] = (prioridad, variante)

    def obtener(self, h: int) -> Optional[str]:
        valor = self._mejores.get(h)
        return valor[1] if valor else None

    @property
    def cantidad(self) -> int:
        return len(self._mejores)


def _agregar_nombres_de_archivo(tabla: _TablaNombres, ruta: Path, raiz: Path) -> None:
    # Nombre del archivo sin extensiones acumuladas (.ymap.xml -> stem base).
    nombre = ruta.name
    bajo = nombre.lower()
    for sufijo in (".ymap.xml", ".ytyp.xml", ".xml", ".ymap", ".ytyp"):
        if bajo.endswith(sufijo):
            nombre = nombre[: -len(sufijo)]
            break

    if nombre:
        tabla.agregar(nombre, 3)

    # Carpetas: muchas veces la carpeta lleva el nombre del MLO.
    try:
        relativa = ruta.relative_to(raiz)
    except ValueError:
        relativa = Path(ruta.name)
    for parte in relativa.parts[:-1]:
        tabla.agregar(parte, 4)


def _stem(archivo: str, sufijos: tuple[str, ...]) -> str:
    nombre = Path(archivo).name
    bajo = nombre.lower()
    for sufijo in sufijos:
        if bajo.endswith(sufijo):
            nombre = nombre[: -len(sufijo)]
            break
    return nombre


def _nombre_de_archivo(archivo: str, sufijos: tuple[str, ...]) -> Optional[str]:
    """Saca un nombre util del archivo o de su carpeta padre."""

    nombre = _stem(archivo, sufijos)
    if nombre and nombre.lower() not in PALABRAS_GENERICAS:
        return nombre
    partes = Path(archivo).parts
    for parte in reversed(partes[:-1]):
        if parte and parte.lower() not in PALABRAS_GENERICAS:
            return parte
    return nombre or None


def _resolver_nombre(
    tabla: _TablaNombres,
    name_hash: int,
    nombre_xml: Optional[str],
    archivo: str,
    respaldo: Optional[str] = None,
) -> str:
    if nombre_xml:
        return nombre_xml
    if name_hash:
        encontrado = tabla.obtener(name_hash)
        if encontrado:
            return encontrado
        if respaldo and respaldo.lower() not in PALABRAS_GENERICAS:
            return respaldo
        return f"MLO_{name_hash:08X}"
    # Sin hash: usar el nombre del archivo como ultimo recurso.
    return respaldo or _nombre_de_archivo(
        archivo, (".ymap.xml", ".ymap", ".ytyp.xml", ".ytyp", ".xml")
    ) or "MLO_sin_nombre"


def _resolver_mapa(
    tabla: _TablaNombres,
    ymap: YmapFile,
) -> str:
    if ymap.header.name:
        return ymap.header.name
    if ymap.header.name_hash:
        encontrado = tabla.obtener(ymap.header.name_hash)
        if encontrado:
            return encontrado
    stem = Path(ymap.source_file).name
    for sufijo in (".ymap.xml", ".ymap", ".xml"):
        if stem.lower().endswith(sufijo):
            stem = stem[: -len(sufijo)]
            break
    return stem or "ymap"


def _coordenadas_validas(pos: tuple[float, float, float]) -> bool:
    if not all(math.isfinite(v) for v in pos):
        return False
    return all(abs(v) <= 100_000.0 for v in pos)


def _scan_directorio(
    raiz: Path,
    prefijo: str,
    progreso: Optional[Callable[[str], None]] = None,
) -> ScanResult:
    inicio = time.time()
    resultado = ScanResult(source=prefijo)
    stats = resultado.stats

    ymaps: list[YmapFile] = []
    ytyps: list[YtypFile] = []
    tabla = _TablaNombres()

    archivos: list[Path] = []
    for actual, dirs, nombres in os.walk(raiz):
        dirs[:] = [d for d in dirs if d not in ("__MACOSX", ".git", ".svn")]
        for nombre in nombres:
            archivos.append(Path(actual) / nombre)
            if len(archivos) > MAX_ARCHIVOS_ESCANEO:
                resultado.warnings.append(
                    f"Se supero el limite de {MAX_ARCHIVOS_ESCANEO} archivos; "
                    "se ignoro el resto."
                )
                break
        if len(archivos) > MAX_ARCHIVOS_ESCANEO:
            break

    stats.archivos = len(archivos)

    # Primero los ytyp: nos dicen que arquetipos son MLO.
    for ruta in archivos:
        nombre_bajo = ruta.name.lower()
        es_ytyp = nombre_bajo.endswith(".ytyp") or nombre_bajo.endswith(".ytyp.xml")
        es_xml = nombre_bajo.endswith(".xml")

        if not es_ytyp and not es_xml:
            _agregar_nombres_de_archivo(tabla, ruta, raiz)
            continue

        try:
            tamano = ruta.stat().st_size
        except OSError:
            continue
        if tamano > MAX_BYTES_YMAP:
            resultado.warnings.append(
                f"{ruta.name}: archivo demasiado grande, se omitio."
            )
            continue

        try:
            datos = ruta.read_bytes()
        except OSError as exc:
            resultado.warnings.append(f"{ruta.name}: no se pudo leer ({exc}).")
            continue

        if not es_ytyp and es_xml:
            # Solo intentar XML que parezcan ytyp.
            muestra = datos[:MAX_BYTES_XML_SNIFF]
            if b"CMapTypes" not in muestra:
                _agregar_nombres_de_archivo(tabla, ruta, raiz)
                continue

        relativa = f"{prefijo}/{ruta.relative_to(raiz).as_posix()}"
        try:
            ytyp = parse_ytyp(datos, relativa)
            ytyps.append(ytyp)
            stats.ytyps += 1
            for arq in ytyp.arquetipos.values():
                if arq.nombre:
                    tabla.agregar(arq.nombre, 0)
            if progreso:
                progreso(f"Leyendo ytyp: {ruta.name}")
        except (YtypError, Exception) as exc:
            if es_ytyp:
                resultado.warnings.append(f"{ruta.name}: {exc}")

        _agregar_nombres_de_archivo(tabla, ruta, raiz)

    # Nombres de archivos y textos (fxmanifest, etc.).
    for ruta in archivos:
        nombre_bajo = ruta.name.lower()
        if ruta.suffix.lower() in EXTENSIONES_TEXTO:
            for token in _leer_tokens(ruta):
                tabla.agregar(token, 6)
        _agregar_nombres_de_archivo(tabla, ruta, raiz)

    # Despues los ymap.
    for ruta in archivos:
        nombre_bajo = ruta.name.lower()
        es_ymap = nombre_bajo.endswith(".ymap") or nombre_bajo.endswith(".ymap.xml")
        es_xml = nombre_bajo.endswith(".xml")

        if not es_ymap and not es_xml:
            continue

        try:
            tamano = ruta.stat().st_size
        except OSError:
            continue
        if tamano > MAX_BYTES_YMAP:
            resultado.warnings.append(
                f"{ruta.name}: archivo demasiado grande, se omitio."
            )
            continue

        try:
            datos = ruta.read_bytes()
        except OSError as exc:
            resultado.warnings.append(f"{ruta.name}: no se pudo leer ({exc}).")
            continue

        if not es_ymap and es_xml:
            muestra = datos[:MAX_BYTES_XML_SNIFF]
            if b"CMapData" not in muestra:
                continue

        if datos[:4] == b"FXAP":
            resultado.warnings.append(
                f"{ruta.name}: archivo encriptado con FXAP (asset escrow); "
                "no se puede leer."
            )
            continue
        if datos[:4] == b"RSC8":
            resultado.warnings.append(
                f"{ruta.name}: usa RSC8 (Enhanced); no soportado."
            )
            continue

        relativa = f"{prefijo}/{ruta.relative_to(raiz).as_posix()}"
        try:
            ymap = parse_ymap(datos, relativa)
            ymaps.append(ymap)
            stats.ymaps += 1
            stats.entidades += len(ymap.entities)
            if ymap.header.name:
                tabla.agregar(ymap.header.name, 2)
            for entidad in ymap.entities:
                if entidad.archetype_name:
                    tabla.agregar(entidad.archetype_name, 0)
            if progreso:
                progreso(f"Leyendo ymap: {ruta.name}")
        except (YmapError, Exception) as exc:
            if es_ymap:
                resultado.warnings.append(f"{ruta.name}: {exc}")

    mlo_hashes: set[int] = set()
    respaldo_ytyp: dict[int, str] = {}
    for ytyp in ytyps:
        mlo_hashes.update(ytyp.mlo_hashes)
        nombre_ytyp = _nombre_de_archivo(
            ytyp.source_file, (".ytyp.xml", ".ytyp", ".xml")
        )
        if nombre_ytyp:
            for h in ytyp.mlo_hashes:
                respaldo_ytyp.setdefault(h, nombre_ytyp)

    # Si no hay ytyp, igualmente los CMloInstanceDef son MLO seguros.
    if not ytyps:
        resultado.warnings.append(
            "No se encontro ningun .ytyp. Se detectaron MLO por sus "
            "CMloInstanceDef, pero algunos nombres pueden quedar como hash."
        )

    vistos: dict[tuple, MloPlacement] = {}
    for ymap in ymaps:
        mapa_nombre = _resolver_mapa(tabla, ymap)
        tiene_colocacion = False

        for entidad in ymap.entities:
            es_mlo = entidad.is_mlo_instance or (
                entidad.archetype_hash in mlo_hashes
            )
            if (
                not es_mlo
                and entidad.archetype_name
                and hash_arquetipo(entidad.archetype_name) in mlo_hashes
            ):
                es_mlo = True
            if not es_mlo:
                continue

            tiene_colocacion = True
            if not _coordenadas_validas(entidad.position):
                resultado.warnings.append(
                    f"{ymap.source_file}: coordenadas invalidas en "
                    f"{entidad.archetype_name or hex(entidad.archetype_hash)}."
                )
                continue

            respaldo = respaldo_ytyp.get(entidad.archetype_hash)
            if not respaldo:
                respaldo = _nombre_de_archivo(
                    ymap.source_file, (".ymap.xml", ".ymap", ".xml")
                )
            nombre = _resolver_nombre(
                tabla,
                entidad.archetype_hash,
                entidad.archetype_name,
                ymap.source_file,
                respaldo=respaldo,
            )
            es_lod = entidad.lod_level in (1, 2, 3, 4, 6)
            placement = MloPlacement(
                name=nombre,
                name_hash=entidad.archetype_hash,
                position=entidad.position,
                source_file=ymap.source_file,
                map_name=mapa_nombre,
                entity_type=entidad.entity_type,
                confidence="alta",
                is_lod=es_lod,
                map_content_flags=ymap.header.content_flags,
                rotation=entidad.rotation,
                group_id=entidad.group_id,
                floor_id=entidad.floor_id,
                default_entity_sets=list(entidad.default_entity_sets),
            )

            clave = (
                nombre.lower(),
                round(entidad.position[0], 2),
                round(entidad.position[1], 2),
                round(entidad.position[2], 2),
            )
            anterior = vistos.get(clave)
            if anterior is None:
                vistos[clave] = placement
            elif anterior.is_lod and not placement.is_lod:
                # Preferir la entidad HD sobre su LOD si comparten posicion.
                vistos[clave] = placement

        if not tiene_colocacion and (ymap.header.content_flags & 8):
            resultado.interior_ymaps.append(ymap.source_file)

    nombres_hd = {p.name.lower() for p in vistos.values() if not p.is_lod}
    resultado.placements = sorted(
        (
            p
            for p in vistos.values()
            if not (p.is_lod and p.name.lower() in nombres_hd)
        ),
        key=lambda p: (
            p.is_lod,
            p.name.lower(),
            round(p.z, 1),
            round(p.x, 1),
            round(p.y, 1),
        ),
    )
    resultado.nombres_resueltos = sum(
        1 for p in resultado.placements if not p.name.startswith("MLO_")
    )

    if not resultado.placements:
        if resultado.interior_ymaps:
            resultado.warnings.append(
                "Se encontro el interior del MLO, pero no su colocacion en el "
                "mundo. La ubicacion suele estar en otro ymap (por ejemplo "
                "*_milo.ymap) o en el script del servidor."
            )
        elif not ymaps:
            resultado.warnings.append(
                "No se encontraron archivos .ymap dentro del mapeo."
            )
        elif not mlo_hashes:
            resultado.warnings.append(
                "Se encontraron ymap, pero ninguno contiene un MLO colocable "
                "(CMloInstanceDef o un arquetipo CMloArchetypeDef del ytyp)."
            )

    stats.segundos = time.time() - inicio
    return resultado


def scan(
    ruta: str | Path,
    progreso: Optional[Callable[[str], None]] = None,
) -> ScanResult:
    """Escanea una carpeta, ZIP o RAR y devuelve las ubicaciones MLO."""

    ruta = Path(ruta)
    if not ruta.exists():
        raise ScanError(f"No existe la ruta: {ruta}")

    if ruta.is_dir():
        if progreso:
            progreso("Analizando carpeta...")
        return _scan_directorio(ruta, ruta.name, progreso)

    if not ruta.is_file():
        raise ScanError(f"La ruta no es un archivo ni una carpeta: {ruta}")

    if progreso:
        progreso(f"Extrayendo {ruta.name}...")

    with tempfile.TemporaryDirectory(prefix="extractor_ubi_") as tmp:
        destino = Path(tmp)
        try:
            extraer_archivo(ruta, destino, progreso)
        except ArchiveError as exc:
            raise ScanError(str(exc)) from exc

        # Puede haber recursos comprimidos dentro del paquete (ZIP dentro de ZIP).
        _extraer_anidados(destino, progreso=progreso)

        if progreso:
            progreso("Buscando MLO y coordenadas...")
        return _scan_directorio(destino, ruta.name, progreso)
