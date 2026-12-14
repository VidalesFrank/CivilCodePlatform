"""Detección y lectura de tablas de resultados ETABS en un `.xlsx` exportado.

ETABS exporta una hoja por tabla: fila 1 = título («TABLE:  Pier Forces»), fila 2 = nombres
de columnas, fila 3 = unidades, datos desde la fila 4. El nombre de la hoja es el de la tabla
(Excel lo corta a 31 caracteres). Se detecta por el nombre de la hoja o por el título de la fila 1.

Las fuerzas se convierten a kN y kN·m según la fila de unidades (kN, N, tonf, kgf, kip, lb con
m, cm, mm, ft, in); sin fila de unidades se suponen kN-m. Signos: tal como ETABS.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

# Tabla ETABS → clave interna. Orden = prioridad de detección.
KNOWN_TABLES: dict[str, str] = {
    "Element Forces - Beams": "element_forces_beams",
    "Element Forces - Columns": "element_forces_columns",
    "Pier Forces": "pier_forces",
    "Joint Reactions": "joint_reactions",
    "Story Drifts": "story_drifts",
    "Diaphragm Center of Mass Displacements": "diaphragm_cm_displacements",
}
# Exportaciones viejas: las fuerzas de vigas venían en «Element Forces - Frames».
_ALIASES = {"element forces - frames": "Element Forces - Beams"}

_FORCE = {"kn": 1.0, "n": 1e-3, "tonf": 9.80665, "ton": 9.80665, "kgf": 9.80665e-3, "kip": 4.4482216,
          "lb": 4.4482216e-3, "lbf": 4.4482216e-3, "mn": 1e3}
_LENGTH = {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "ft": 0.3048, "in": 0.0254}


def _norm(s: Any) -> str:
    s = str(s or "").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


def table_for(sheet_name: str, title: Any = None) -> str | None:
    """Nombre ETABS de la tabla de una hoja (por nombre de hoja o por el título «TABLE:  …»)."""
    candidates = [_norm(sheet_name)]
    t = _norm(title)
    if t.startswith("table:"):
        candidates.insert(0, t.split(":", 1)[1].strip().strip('"').strip())
    for cand in candidates:
        if not cand:
            continue
        if cand in _ALIASES:
            return _ALIASES[cand]
        for name in KNOWN_TABLES:
            low = name.lower()
            # Excel corta el nombre de la hoja a 31 caracteres
            if cand == low or (len(cand) >= 28 and low.startswith(cand)):
                return name
    return None


def unit_factor(unit: Any, kind: str) -> float:
    """Factor a kN (kind='force') o kN·m (kind='moment') desde el texto de unidades ETABS."""
    u = _norm(unit).replace("·", "-").replace(" ", "")
    if not u or u in ("nan", "none"):
        return 1.0
    if kind == "force":
        return _FORCE.get(u, 1.0)
    parts = re.split(r"[-*]", u)
    if len(parts) == 2:
        return _FORCE.get(parts[0], 1.0) * _LENGTH.get(parts[1], 1.0)
    return 1.0


@dataclass
class SheetTable:
    table: str
    sheet: str
    columns: list[str]
    units: dict[str, Any]
    rows: list[dict[str, Any]]  # columna original → valor


def detect_tables(xlsx_path: str) -> dict[str, str]:
    """{tabla ETABS: hoja} de las tablas conocidas presentes en el archivo."""
    from openpyxl import load_workbook

    found: dict[str, str] = {}
    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            title = None
            for row in ws.iter_rows(min_row=1, max_row=1, max_col=1, values_only=True):
                title = row[0] if row else None
            name = table_for(ws.title, title)
            if name and name not in found:
                found[name] = ws.title
    finally:
        wb.close()
    return found


def read_sheet(xlsx_path: str, sheet: str) -> SheetTable:
    """Lee una hoja con el formato de ETABS (título / columnas / unidades / datos)."""
    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        values = [list(r) for r in wb[sheet].iter_rows(values_only=True)]
    finally:
        wb.close()
    # encabezado: primera fila (de las 5 primeras) con ≥ 3 celdas de texto, sin el título
    h = 0
    for i, r in enumerate(values[:5]):
        texts = [c for c in r if isinstance(c, str) and c.strip()]
        if len(texts) >= 3 and not _norm(texts[0]).startswith("table:"):
            h = i
            break
    header = [str(c).strip() if c is not None else "" for c in (values[h] if values else [])]
    body = values[h + 1:]
    units: dict[str, Any] = {}
    if body and _looks_like_units(body[0], header):
        units = {header[j]: body[0][j] for j in range(min(len(header), len(body[0]))) if header[j]}
        body = body[1:]
    rows = []
    for r in body:
        if not any(c not in (None, "") for c in r):
            continue
        rows.append({header[j]: r[j] for j in range(min(len(header), len(r))) if header[j]})
    return SheetTable(table=table_for(sheet) or sheet, sheet=sheet, columns=header, units=units, rows=rows)


def _looks_like_units(row: list[Any], header: list[str]) -> bool:
    """Fila de unidades de ETABS: sin números, celdas cortas tipo «kN», «kN-m», «m» (las de texto vacías)."""
    cells = [c for c in row if c not in (None, "")]
    if not cells or any(isinstance(c, (int, float)) and not isinstance(c, bool) for c in cells):
        return False
    return all(isinstance(c, str) and len(c.strip()) <= 12 and re.fullmatch(r"[A-Za-z%]+([-·*/][A-Za-z]+)?", c.strip())
               for c in cells)


# =============================================================================== parsers


def _col(table: SheetTable, *aliases: str) -> str | None:
    lookup = {}
    for c in table.columns:
        n = _norm(c)
        lookup.setdefault(n, c)
        lookup.setdefault(re.sub(r"\s*\(.*\)$", "", n), c)  # "P (kN)" → "p"
    for a in aliases:
        if a in lookup:
            return lookup[a]
    return None


def _tag(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        return str(int(v)) if v.is_integer() else str(v)
    s = str(v).strip()
    return s[:-2] if s.endswith(".0") and s[:-2].lstrip("-").isdigit() else s


def _num(v: Any) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if f == f else 0.0


_CASE = ("output case", "load case/combo", "load case", "outputcase", "case", "combo", "load")


def _require(table: SheetTable, cols: dict[str, str | None], needed: tuple[str, ...]) -> None:
    missing = [k for k in needed if cols.get(k) is None]
    if missing:
        raise ValueError(
            f"«{table.table}» (hoja '{table.sheet}'): faltan columnas {missing}. "
            f"Columnas: {', '.join(c for c in table.columns if c)[:300]}"
        )


def _factors(table: SheetTable, cols: dict[str, str | None], forces: tuple[str, ...]) -> dict[str, float]:
    out = {}
    for k, c in cols.items():
        if c is None:
            continue
        if k in forces:
            out[k] = unit_factor(table.units.get(c), "force")
        else:
            out[k] = unit_factor(table.units.get(c), "moment")
    return out


def parse_pier_forces(table: SheetTable) -> list[dict[str, Any]]:
    """Pier Forces: Story, Pier, Output Case, Case Type, Step Type, Location, P, V2, V3, T, M2, M3."""
    cols = {
        "story": _col(table, "story"), "pier": _col(table, "pier", "pier label", "label"),
        "case": _col(table, *_CASE), "case_type": _col(table, "case type", "casetype"),
        "step_type": _col(table, "step type", "steptype"), "location": _col(table, "location", "loc"),
    }
    num = {k: _col(table, k) for k in ("p", "v2", "v3", "t", "m2", "m3")}
    _require(table, {**cols, **num}, ("story", "pier", "case", "location", "p", "v2", "m3"))
    f = _factors(table, num, ("p", "v2", "v3"))
    out = []
    for r in table.rows:
        pier = _tag(r.get(cols["pier"]))
        case = _tag(r.get(cols["case"]))
        if not pier or not case:
            continue
        loc = _tag(r.get(cols["location"])).lower()
        out.append({
            "story": _tag(r.get(cols["story"])), "pier": pier, "output_case": case,
            "case_type": _tag(r.get(cols["case_type"])) if cols["case_type"] else "",
            "step_type": _tag(r.get(cols["step_type"])) if cols["step_type"] else "",
            "location": "Top" if loc.startswith("t") else "Bottom",
            **{f"{k}_{'kn' if k in ('p', 'v2', 'v3') else 'knm'}": (_num(r.get(c)) * f[k] if c else 0.0)
               for k, c in num.items()},
        })
    return out


def parse_joint_reactions(table: SheetTable) -> list[dict[str, Any]]:
    """Joint Reactions: Story, Label, Unique Name, Output Case, Case Type, Step Type, FX…MZ
    (o F1…M3 en exportaciones viejas)."""
    cols = {
        "story": _col(table, "story"), "label": _col(table, "label", "joint label", "joint", "point", "point label"),
        "unique": _col(table, "unique name", "uniquename"),
        "case": _col(table, *_CASE), "case_type": _col(table, "case type", "casetype"),
        "step_type": _col(table, "step type", "steptype"),
    }
    num = {
        "fx": _col(table, "fx", "f1"), "fy": _col(table, "fy", "f2"), "fz": _col(table, "fz", "f3"),
        "mx": _col(table, "mx", "m1"), "my": _col(table, "my", "m2"), "mz": _col(table, "mz", "m3"),
    }
    if cols["label"] is None and cols["unique"] is None:
        raise ValueError(f"«{table.table}» (hoja '{table.sheet}'): falta la columna Label / Unique Name del nudo")
    _require(table, {**cols, **num}, ("case", "fz"))
    f = _factors(table, num, ("fx", "fy", "fz"))
    out = []
    for r in table.rows:
        case = _tag(r.get(cols["case"]))
        label = _tag(r.get(cols["label"])) if cols["label"] else ""
        unique = _tag(r.get(cols["unique"])) if cols["unique"] else ""
        if not case or not (label or unique):
            continue
        out.append({
            "story": _tag(r.get(cols["story"])) if cols["story"] else "",
            "joint_label": label, "unique_name": unique, "output_case": case,
            "case_type": _tag(r.get(cols["case_type"])) if cols["case_type"] else "",
            "step_type": _tag(r.get(cols["step_type"])) if cols["step_type"] else "",
            **{f"{k}_{'kn' if k.startswith('f') else 'knm'}": (_num(r.get(c)) * f[k] if c else 0.0)
               for k, c in num.items()},
        })
    return out


def count_rows(table: SheetTable) -> int:
    return len(table.rows)
