"""Conversión DXF → DWG usando ODA File Converter.

El motor DXF propio emite R2010 válido que AutoCAD abre sin errores, pero el
serializador del clipboard de AutoCAD requiere una estructura mucho más
completa (18+ CLASSES, dictionaries ACAD_MATERIAL, ACAD_VISUALSTYLE, SCALE,
TABLESTYLE…). Reconstruir todo eso byte a byte es inviable. ODA File
Converter — herramienta libre de Open Design Alliance — reserializa el
documento con la estructura completa que AutoCAD espera, haciendo que
copy/paste (Ctrl+C/V) funcione nativamente en el DWG resultante.

Mismo enfoque que `PlataformaDespieceVigas/backend/src/export/dwg-converter.ts`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


# Ruta del ejecutable (configurable por env var).
DEFAULT_ODA_EXE = r"C:\Program Files\ODA\ODAFileConverter 27.10.0\ODAFileConverter.exe"

# Versión de salida. ACAD2018 es la última que ODA Converter 27.10 soporta con
# máxima compatibilidad en AutoCAD moderno.
OUT_VERSION = "ACAD2018"


class ODANotInstalledError(RuntimeError):
    """Se lanza cuando ODA File Converter no está disponible en el host."""


class ODAConversionError(RuntimeError):
    """Se lanza cuando ODA falla al convertir el archivo."""


def oda_executable() -> str:
    """Devuelve la ruta del ejecutable ODA File Converter.

    Orden de búsqueda:
      1. Variable de entorno ODA_FILE_CONVERTER_EXE.
      2. DEFAULT_ODA_EXE (instalación estándar en Windows).
      3. PATH (`ODAFileConverter`).
    """
    env = os.environ.get("ODA_FILE_CONVERTER_EXE")
    if env and Path(env).is_file():
        return env
    if Path(DEFAULT_ODA_EXE).is_file():
        return DEFAULT_ODA_EXE
    which = shutil.which("ODAFileConverter")
    if which:
        return which
    raise ODANotInstalledError(
        "ODA File Converter no está instalado. Descárgalo gratis de "
        "https://www.opendesign.com/guestfiles/oda_file_converter o configura "
        "ODA_FILE_CONVERTER_EXE con la ruta del ejecutable."
    )


def convert_dxf_to_dwg(dxf_content: bytes, *, out_version: str = OUT_VERSION) -> bytes:
    """Convierte el contenido DXF a bytes DWG usando ODA File Converter.

    Crea carpetas temporales, invoca al ejecutable y lee el DWG resultante.
    `audit=1` corrige handles y triangulaciones al convertir.
    """
    exe = oda_executable()

    with tempfile.TemporaryDirectory(prefix="oda-in-") as in_dir, \
         tempfile.TemporaryDirectory(prefix="oda-out-") as out_dir:
        in_file = "input.dxf"
        out_file = "input.dwg"
        in_path = Path(in_dir) / in_file
        out_path = Path(out_dir) / out_file

        # ODA no tolera BOM ni CRLF raros en el DXF — se escribe binario tal cual.
        in_path.write_bytes(dxf_content)

        # ODAFileConverter.exe <inDir> <outDir> <outVer> <outFmt> <recursive> <audit> [filter]
        try:
            result = subprocess.run(
                [
                    exe,
                    str(in_dir),
                    str(out_dir),
                    out_version,
                    "DWG",
                    "0",      # recursive = 0
                    "1",      # audit = 1
                    "*.DXF",  # filter
                ],
                timeout=30.0,
                capture_output=True,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ODAConversionError(
                "ODA File Converter se quedó sin responder (30s)."
            ) from exc

        if not out_path.is_file():
            files = [p.name for p in Path(out_dir).iterdir()]
            raise ODAConversionError(
                f"ODA no produjo '{out_file}'. Contenido de {out_dir}: [{', '.join(files)}]. "
                f"stdout={result.stdout[:200]!r} stderr={result.stderr[:200]!r}"
            )

        return out_path.read_bytes()
