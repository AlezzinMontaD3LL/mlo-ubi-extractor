"""Formatos de salida listos para copiar y pegar."""

from __future__ import annotations

from .scanner import MloPlacement, ScanResult

MODOS = {
    "completo": "Completo (dirección + comandos)",
    "vector3": "Solo vector3(...)",
    "vec3": "Solo vec3(...)",
    "xyz": "Solo X, Y, Z",
    "fivem": "Comando SetEntityCoords",
    "tp": "Comando /tp",
}


def _coordenadas(p: MloPlacement) -> str:
    return f"{p.x:.3f}, {p.y:.3f}, {p.z:.3f}"


def _coordenadas_espacios(p: MloPlacement) -> str:
    return f"{p.x:.3f} {p.y:.3f} {p.z:.3f}"


def formatear_placement(p: MloPlacement, modo: str = "completo") -> str:
    coords = _coordenadas(p)

    if modo == "vector3":
        return f"vector3({coords})"
    if modo == "vec3":
        return f"vec3({coords})"
    if modo == "xyz":
        return coords
    if modo == "fivem":
        return (
            "SetEntityCoords(PlayerPedId(), "
            f"{coords}, false, false, false, true)"
        )
    if modo == "tp":
        return f"/tp {_coordenadas_espacios(p)}"

    lineas = [
        f"MLO: {p.name}",
        f"Archivo: {p.source_file}",
    ]
    if p.map_name:
        lineas.append(f"Mapa: {p.map_name}")
    lineas.append(f"Tipo: {p.tipo_ubicacion}")
    lineas.append(f"Hash del arquetipo: 0x{p.name_hash:08X}")
    if p.is_lod:
        lineas.append(
            "Aviso: esta entidad es LOD. Si existe una versión HD en el "
            "mismo lugar, conviene usar esa."
        )
    lineas.extend(
        [
            "",
            "Ubicación exacta:",
            f"  X = {p.x:.3f}",
            f"  Y = {p.y:.3f}",
            f"  Z = {p.z:.3f}",
            f"  Rumbo aproximado = {p.heading:.1f}°",
            "",
            "Para pegar en tu TXT / script:",
            f"  vector3({coords})",
            f"  vec3({coords})",
            f"  {coords}",
            (
                "  SetEntityCoords(PlayerPedId(), "
                f"{coords}, false, false, false, true)"
            ),
            f"  /tp {_coordenadas_espacios(p)}",
        ]
    )
    return "\n".join(lineas)


def formatear_todo(result: ScanResult, modo: str = "completo") -> str:
    if modo in ("vector3", "vec3", "xyz", "fivem", "tp"):
        if not result.placements:
            return (
                "No se encontró ninguna ubicación MLO.\n\n"
                + "\n".join(f"- {w}" for w in result.warnings)
            )
        return "\n".join(
            formatear_placement(p, modo) for p in result.placements
        )

    lineas: list[str] = []
    lineas.append("=" * 70)
    lineas.append(" EXTRACTOR DE UBI DE MAPEOS - RESULTADO")
    lineas.append("=" * 70)
    lineas.append(f"Origen: {result.source}")
    lineas.append(f"Ubicaciones MLO encontradas: {len(result.placements)}")
    lineas.append(
        f"Archivos escaneados: {result.stats.archivos} | "
        f"ymap: {result.stats.ymaps} | ytyp: {result.stats.ytyps} | "
        f"entidades: {result.stats.entidades}"
    )
    lineas.append(f"Tiempo: {result.stats.segundos:.2f} s")
    lineas.append("")

    if not result.placements:
        lineas.append("No se pudo sacar una ubicación MLO de este mapeo.")
        lineas.append("")
        if result.warnings:
            lineas.append("Avisos:")
            lineas.extend(f"- {w}" for w in result.warnings)
            lineas.append("")
        lineas.append("Sugerencias:")
        lineas.append("- Verifica que el ZIP/RAR incluya la carpeta stream.")
        lineas.append(
            "- Busca un archivo *_milo.ymap: normalmente ahí está la "
            "colocación del MLO en el mundo."
        )
        lineas.append(
            "- Si el ymap solo tiene el interior, la ubicación puede estar "
            "en otro recurso o en el script del servidor."
        )
        return "\n".join(lineas)

    for i, p in enumerate(result.placements, 1):
        lineas.append("-" * 70)
        lineas.append(f"UBICACIÓN #{i}")
        lineas.append("-" * 70)
        lineas.append(formatear_placement(p, "completo"))
        lineas.append("")

    if result.warnings:
        lineas.append("=" * 70)
        lineas.append("AVISOS")
        lineas.append("=" * 70)
        lineas.extend(f"- {w}" for w in result.warnings)

    return "\n".join(lineas).rstrip() + "\n"


def resumen(result: ScanResult) -> str:
    if result.placements:
        if len(result.placements) == 1:
            return "1 ubicación MLO encontrada."
        return f"{len(result.placements)} ubicaciones MLO encontradas."
    return "No se encontraron ubicaciones MLO."
