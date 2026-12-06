"""Extraccion segura de ZIP, RAR y otros formatos soportados por bsdtar.

En Windows 10/11 existe C:\\Windows\\System32\\tar.exe (bsdtar), que puede
leer RAR y 7z. Para ZIP se usa el modulo zipfile de Python, que ademas
permite validar rutas y evitar "zip slip".
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Callable, Optional

MAX_TOTAL_DESCOMPRIMIDO = 8 * 1024 * 1024 * 1024  # 8 GB
MAX_ARCHIVOS = 100_000
TIMEOUT_SEGUNDOS = 600

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class ArchiveError(Exception):
    """Error al extraer un archivo comprimido."""


def _safe_parts(nombre: str) -> list[str]:
    """Convierte una ruta del archivo en partes seguras dentro del destino."""

    nombre = nombre.replace("\\", "/").strip()
    if not nombre:
        return []

    # Rechazar rutas absolutas y unidades de Windows.
    if nombre.startswith("/") or nombre.startswith("//"):
        raise ArchiveError(f"Ruta absoluta no permitida: {nombre!r}")
    if len(nombre) >= 2 and nombre[1] == ":":
        raise ArchiveError(f"Unidad no permitida: {nombre!r}")

    partes: list[str] = []
    for parte in nombre.split("/"):
        if parte in ("", "."):
            continue
        if parte == "..":
            raise ArchiveError(f"Ruta con '..' no permitida: {nombre!r}")
        if "\x00" in parte:
            raise ArchiveError("Nombre de archivo con byte nulo.")
        partes.append(parte)

    if not partes:
        raise ArchiveError(f"Nombre de archivo vacio: {nombre!r}")
    return partes


def _destino_seguro(destino: Path, nombre: str) -> Path:
    partes = _safe_parts(nombre)
    ruta = destino.joinpath(*partes)
    # Comprobacion final: la ruta debe quedar dentro del destino.
    try:
        ruta.resolve().relative_to(destino.resolve())
    except ValueError as exc:
        raise ArchiveError(f"Ruta fuera del destino: {nombre!r}") from exc
    return ruta


def _crear_padres(ruta: Path) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# ZIP
# ---------------------------------------------------------------------------


def _extraer_zip(
    archivo: Path,
    destino: Path,
    progreso: Optional[Callable[[str], None]] = None,
) -> None:
    try:
        zf = zipfile.ZipFile(archivo)
    except zipfile.BadZipFile as exc:
        raise ArchiveError(f"El ZIP esta danado o no es valido: {exc}") from exc

    total = 0
    cantidad = 0
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            cantidad += 1
            if cantidad > MAX_ARCHIVOS:
                raise ArchiveError(
                    f"El ZIP contiene mas de {MAX_ARCHIVOS} archivos."
                )

            # Saltar enlaces simbolicos (no son necesarios para mapeos).
            modo = (info.external_attr >> 16) & 0o170000
            if modo == 0o120000:
                continue

            total += max(0, info.file_size)
            if total > MAX_TOTAL_DESCOMPRIMIDO:
                raise ArchiveError(
                    "El ZIP descomprimido supera el limite de 8 GB."
                )

            ruta = _destino_seguro(destino, info.filename)
            _crear_padres(ruta)
            try:
                with zf.open(info) as origen, open(ruta, "wb") as salida:
                    shutil.copyfileobj(origen, salida, length=1024 * 1024)
            except RuntimeError as exc:
                if "password" in str(exc).lower() or "encrypted" in str(exc).lower():
                    raise ArchiveError(
                        "El ZIP esta protegido con contrasena. "
                        "Descomprimelo manualmente y selecciona la carpeta."
                    ) from exc
                raise ArchiveError(f"No se pudo extraer {info.filename}: {exc}") from exc
            except OSError as exc:
                raise ArchiveError(f"No se pudo escribir {ruta}: {exc}") from exc

            if progreso and cantidad % 50 == 0:
                progreso(f"Extrayendo ZIP... {cantidad} archivos")


# ---------------------------------------------------------------------------
# RAR / 7z / TAR mediante herramientas externas
# ---------------------------------------------------------------------------


def _buscar_tar() -> Optional[str]:
    encontrado = shutil.which("tar")
    if encontrado:
        return encontrado
    candidato = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"
    if candidato.is_file():
        return str(candidato)
    return None


def _buscar_7z() -> Optional[str]:
    for nombre in ("7z", "7zz", "7za"):
        encontrado = shutil.which(nombre)
        if encontrado:
            return encontrado
    for base in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "7-Zip",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "7-Zip",
    ):
        for exe in ("7z.exe", "7zz.exe", "7za.exe"):
            candidato = base / exe
            if candidato.is_file():
                return str(candidato)
    return None


def _buscar_unrar() -> Optional[str]:
    for nombre in ("UnRAR", "unrar"):
        encontrado = shutil.which(nombre)
        if encontrado:
            return encontrado
    for base in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WinRAR",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "WinRAR",
    ):
        candidato = base / "UnRAR.exe"
        if candidato.is_file():
            return str(candidato)
    return None


def _ejecutar(comando: list[str], timeout: int = TIMEOUT_SEGUNDOS) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            comando,
            capture_output=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
    except FileNotFoundError as exc:
        raise ArchiveError(
            f"No se encontro la herramienta: {comando[0]}"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ArchiveError(
            "La extraccion tardo demasiado. El archivo puede estar danado "
            "o protegido con contrasena."
        ) from exc


def _validar_listado_tar(salida: bytes) -> None:
    texto = salida.decode("utf-8", errors="replace")
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea:
            continue
        if linea.startswith("/") or ".." in linea.replace("\\", "/").split("/"):
            raise ArchiveError(f"El archivo contiene una ruta insegura: {linea!r}")


def _extraer_con_tar(archivo: Path, destino: Path) -> None:
    tar = _buscar_tar()
    if not tar:
        raise ArchiveError(
            "No se encontro tar.exe (bsdtar). En Windows 10/11 deberia estar "
            "en C:\\Windows\\System32\\tar.exe."
        )

    listado = _ejecutar([tar, "-tf", str(archivo)])
    if listado.stdout:
        _validar_listado_tar(listado.stdout)

    extraccion = _ejecutar(
        [tar, "-xf", str(archivo), "-C", str(destino)]
    )

    # bsdtar devuelve 1 cuando solo hubo advertencias (por ejemplo, entradas
    # de directorio con nombres vacios). Si se extrajo algo, lo aceptamos.
    archivos = [p for p in destino.rglob("*") if p.is_file()]
    if extraccion.returncode not in (0, 1) and not archivos:
        detalle = extraccion.stderr.decode("utf-8", errors="replace").strip()
        raise ArchiveError(
            "No se pudo extraer el RAR. "
            + (detalle[-500:] if detalle else "Revisa que no este protegido con contrasena.")
        )
    if not archivos and listado.stdout.strip():
        raise ArchiveError(
            "El archivo parece estar vacio o protegido con contrasena."
        )


def _extraer_con_7z(archivo: Path, destino: Path) -> bool:
    exe = _buscar_7z()
    if not exe:
        return False
    resultado = _ejecutar(
        [exe, "x", "-y", f"-o{destino}", str(archivo)]
    )
    if resultado.returncode != 0:
        detalle = resultado.stderr.decode("utf-8", errors="replace").strip()
        raise ArchiveError(
            "No se pudo extraer con 7-Zip. "
            + (detalle[-500:] if detalle else "")
        )
    return True


def _extraer_con_unrar(archivo: Path, destino: Path) -> bool:
    exe = _buscar_unrar()
    if not exe:
        return False
    resultado = _ejecutar(
        [exe, "x", "-o+", str(archivo), str(destino) + os.sep]
    )
    if resultado.returncode != 0:
        detalle = resultado.stderr.decode("utf-8", errors="replace").strip()
        raise ArchiveError(
            "No se pudo extraer con UnRAR. "
            + (detalle[-500:] if detalle else "")
        )
    return True


def _extraer_rar(
    archivo: Path,
    destino: Path,
    progreso: Optional[Callable[[str], None]] = None,
) -> None:
    if progreso:
        progreso("Extrayendo RAR...")

    errores: list[str] = []
    try:
        _extraer_con_tar(archivo, destino)
        return
    except ArchiveError as exc:
        errores.append(str(exc))

    for intento in (_extraer_con_7z, _extraer_con_unrar):
        try:
            if intento(archivo, destino):
                return
        except ArchiveError as exc:
            errores.append(str(exc))

    detalle = " | ".join(errores) if errores else "No hay herramienta disponible."
    raise ArchiveError(
        "No se pudo extraer el RAR. En Windows 10/11 se usa tar.exe (bsdtar). "
        "Si el archivo esta protegido con contrasena, descomprimelo manualmente "
        "y selecciona la carpeta. Detalle: " + detalle
    )


# ---------------------------------------------------------------------------
# Entrada publica
# ---------------------------------------------------------------------------


def extraer_archivo(
    archivo: Path,
    destino: Path,
    progreso: Optional[Callable[[str], None]] = None,
) -> None:
    """Extrae un archivo comprimido dentro de `destino` de forma segura."""

    archivo = Path(archivo)
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)

    if not archivo.is_file():
        raise ArchiveError(f"No existe el archivo: {archivo}")

    extension = archivo.suffix.lower()
    if extension == ".zip":
        _extraer_zip(archivo, destino, progreso)
        return

    if extension == ".rar":
        _extraer_rar(archivo, destino, progreso)
        return

    if extension in (".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz"):
        if progreso:
            progreso(f"Extrayendo {extension}...")
        try:
            _extraer_con_tar(archivo, destino)
            return
        except ArchiveError as exc:
            if _extraer_con_7z(archivo, destino):
                return
            raise ArchiveError(
                f"No se pudo extraer {archivo.name}. Instala 7-Zip o "
                "descomprime el archivo manualmente y selecciona la carpeta."
            ) from exc

    # Ultimo intento: probar como ZIP y luego como RAR.
    try:
        _extraer_zip(archivo, destino, progreso)
        return
    except ArchiveError:
        pass
    _extraer_rar(archivo, destino, progreso)
