"""Memoria de REVISIÓN estructural en formato Word (.docx).

Genera un documento consolidado por `ElementDesign` con `mode="check"`:
- portada con proyecto / elemento / veredicto,
- trazabilidad (confianza, fuente, referencia de plano),
- refuerzo as-built capturado (renderizado jerárquicamente),
- resultados: chequeos con demanda / capacidad / C/D / ecuación / referencia NSR-10,
- warnings y trace.

Usa `python-docx`. Se genera en memoria y se devuelve como bytes para `StreamingResponse`.
Decisión de diseño: inspirado en `ReporteRevisionService` de ARCO (OpenXml) pero sin
plantillas externas — el documento se construye programáticamente para evitar sincronizar
plantillas .docx con el código. Si en el futuro se quiere branding corporativo con portada
fija, se añade una plantilla y se reemplazan marcadores.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Cm, Pt, RGBColor

# ── Paleta y constantes ───────────────────────────────────────────────────────

CC_NAVY = RGBColor(0x0B, 0x1E, 0x3F)
CC_BLUE = RGBColor(0x1E, 0x6F, 0xE8)
CC_FG = RGBColor(0x1A, 0x1A, 0x1A)
CC_MUTED = RGBColor(0x5A, 0x5A, 0x5A)
CC_SUCCESS = RGBColor(0x1A, 0x7F, 0x37)
CC_WARN = RGBColor(0xB1, 0x7A, 0x00)
CC_DANGER = RGBColor(0xB4, 0x1F, 0x1F)
CC_SURFACE = "F3F6FB"  # hex sin #, para shading
CC_SURFACE_SUBTLE = "FAFBFD"

STATUS_META: dict[str, tuple[str, RGBColor]] = {
    "ok": ("Cumple", CC_SUCCESS),
    "warn": ("Cumple con observaciones", CC_WARN),
    "fail": ("No cumple", CC_DANGER),
    "error": ("Error en el cálculo", CC_DANGER),
    "pending": ("Pendiente", CC_MUTED),
    "running": ("En curso", CC_MUTED),
}

CONFIANZA_META: dict[str, tuple[str, RGBColor]] = {
    "alta": ("Alta — verificada", CC_SUCCESS),
    "normal": ("Normal — legible", CC_BLUE),
    "baja": ("Baja — ambigua / parcial", CC_WARN),
}

FUENTE_LABEL: dict[str, str] = {
    "manual": "Captura manual",
    "import": "Plantilla CSV / JSON",
    "plano": "Extracción desde plano",
}


# ── Helpers docx ──────────────────────────────────────────────────────────────

def _set_cell_shading(cell: Any, hex_color: str) -> None:
    """Fondo de celda; hex_color sin '#' (p. ej. 'F3F6FB')."""
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def _p(doc: Any, text: str, *, bold: bool = False, size: int = 11,
       color: RGBColor | None = None, align: int | None = None,
       space_after: int | None = None) -> Any:
    para = doc.add_paragraph()
    if align is not None:
        para.alignment = align
    if space_after is not None:
        para.paragraph_format.space_after = Pt(space_after)
    run = para.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    return para


def _title(doc: Any, text: str) -> None:
    _p(doc, "CivilCode Studio", bold=True, size=11, color=CC_BLUE, space_after=2)
    _p(doc, text, bold=True, size=20, color=CC_NAVY, space_after=4)


def _h2(doc: Any, text: str) -> None:
    para = doc.add_paragraph()
    para.paragraph_format.space_before = Pt(14)
    para.paragraph_format.space_after = Pt(4)
    run = para.add_run(text)
    run.bold = True
    run.font.size = Pt(13)
    run.font.color.rgb = CC_NAVY


def _kv_table(doc: Any, rows: list[tuple[str, str]], *, col_widths: tuple[float, float] = (5.0, 11.0)) -> None:
    table = doc.add_table(rows=len(rows), cols=2)
    table.autofit = False
    for idx, (k, v) in enumerate(rows):
        row = table.rows[idx]
        c0, c1 = row.cells
        c0.width = Cm(col_widths[0])
        c1.width = Cm(col_widths[1])
        _set_cell_shading(c0, CC_SURFACE_SUBTLE)
        c0.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        c1.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p0 = c0.paragraphs[0]
        r0 = p0.add_run(k)
        r0.bold = True
        r0.font.size = Pt(10)
        r0.font.color.rgb = CC_MUTED
        p1 = c1.paragraphs[0]
        r1 = p1.add_run(v or "—")
        r1.font.size = Pt(10.5)


# ── Formateo de valores ──────────────────────────────────────────────────────

def _fmt_num(v: Any) -> str:
    if v is None:
        return "—"
    if not isinstance(v, (int, float)):
        return str(v)
    if not _is_finite(v):
        return "∞"
    a = abs(v)
    if a >= 1000:
        return f"{v:.0f}"
    if a >= 100:
        return f"{v:.1f}"
    if a >= 1:
        return f"{v:.2f}"
    if a > 0:
        return f"{v:.3g}"
    return "0"


def _is_finite(v: float) -> bool:
    try:
        return v == v and v != float("inf") and v != float("-inf")  # noqa: PLR0124
    except Exception:
        return False


def _fmt_ratio(v: Any) -> str:
    if v is None or not isinstance(v, (int, float)) or not _is_finite(v):
        return "—"
    return f"{v:.2f}"


# ── Refuerzo renderizado ─────────────────────────────────────────────────────

def _render_reinforcement(doc: Any, reinforcement: dict[str, Any] | None) -> None:
    if not reinforcement:
        _p(doc, "No se capturó refuerzo.", color=CC_MUTED, size=10)
        return
    _render_dict(doc, reinforcement, level=0)


def _render_dict(doc: Any, data: dict[str, Any], *, level: int) -> None:
    for key, val in data.items():
        if key == "variant":
            continue
        label = _humanize_key(key)
        if isinstance(val, dict):
            para = doc.add_paragraph()
            para.paragraph_format.space_before = Pt(6 if level == 0 else 2)
            para.paragraph_format.left_indent = Cm(0.4 * level)
            run = para.add_run(label)
            run.bold = True
            run.font.size = Pt(10.5)
            run.font.color.rgb = CC_NAVY if level == 0 else CC_FG
            _render_dict(doc, val, level=level + 1)
        elif isinstance(val, list):
            para = doc.add_paragraph()
            para.paragraph_format.left_indent = Cm(0.4 * level)
            run = para.add_run(f"{label}: ")
            run.bold = True
            run.font.size = Pt(10)
            if val and isinstance(val[0], dict):
                run2 = para.add_run(f"{len(val)} elementos")
                run2.font.size = Pt(10)
                for i, item in enumerate(val):
                    _p(doc, f"[{i + 1}]", bold=True, size=9.5, color=CC_MUTED)
                    _render_dict(doc, item, level=level + 1)
            else:
                run2 = para.add_run(", ".join(str(x) for x in val))
                run2.font.size = Pt(10)
        else:
            para = doc.add_paragraph()
            para.paragraph_format.left_indent = Cm(0.4 * level)
            run = para.add_run(f"{label}: ")
            run.bold = True
            run.font.size = Pt(10)
            val_run = para.add_run(_fmt_val(val))
            val_run.font.size = Pt(10)


def _humanize_key(key: str) -> str:
    # Convenciones del motor: snake_case + sufijos _mm / _MPa / _kN / _kNm
    label = key.replace("_", " ")
    for suffix in ("mm2", "mm", "MPa", "kN", "kNm", "deg"):
        if label.endswith(f" {suffix}"):
            label = label[: -(len(suffix) + 1)] + f" ({suffix})"
            break
    return label[:1].upper() + label[1:]


def _fmt_val(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "Sí" if v else "No"
    if isinstance(v, (int, float)):
        return _fmt_num(v)
    return str(v)


# ── Chequeos ─────────────────────────────────────────────────────────────────

def _checks_table(doc: Any, checks: list[dict[str, Any]]) -> None:
    if not checks:
        _p(doc, "Sin chequeos registrados.", color=CC_MUTED, size=10)
        return
    table = doc.add_table(rows=1 + len(checks), cols=6)
    table.autofit = False
    headers = ["Verificación", "Cláusula", "Demanda", "Capacidad", "C/D", "Estado"]
    widths = (5.5, 2.2, 2.3, 2.3, 1.5, 2.2)
    header_row = table.rows[0]
    for i, h in enumerate(headers):
        c = header_row.cells[i]
        c.width = Cm(widths[i])
        _set_cell_shading(c, "0B1E3F")
        p = c.paragraphs[0]
        r = p.add_run(h)
        r.bold = True
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for idx, chk in enumerate(checks, start=1):
        row = table.rows[idx]
        passes = bool(chk.get("passes", True))
        unit = chk.get("unit") or ""
        cells = row.cells
        for i, w in enumerate(widths):
            cells[i].width = Cm(w)
        _write_cell(cells[0], chk.get("description") or chk.get("id", ""), bold=True, size=9.5)
        _write_cell(cells[1], chk.get("clause", ""), size=9, mono=True, color=CC_MUTED)
        demand = chk.get("demand")
        capacity = chk.get("capacity")
        _write_cell(
            cells[2],
            f"{_fmt_num(demand)} {unit}".strip() if demand is not None else "—",
            size=9.5,
            align=WD_ALIGN_PARAGRAPH.RIGHT,
        )
        _write_cell(
            cells[3],
            f"{_fmt_num(capacity)} {unit}".strip() if capacity is not None else "—",
            size=9.5,
            align=WD_ALIGN_PARAGRAPH.RIGHT,
        )
        _write_cell(
            cells[4],
            _fmt_ratio(chk.get("value")),
            size=9.5,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            bold=True,
        )
        status_txt = "Cumple" if passes else "No cumple"
        status_col = CC_SUCCESS if passes else CC_DANGER
        _write_cell(cells[5], status_txt, size=9.5, color=status_col, bold=True)
        if not passes:
            _set_cell_shading(cells[5], "FBEAEA")
        for c in cells:
            _set_cell_shading_light(c, idx)

        # Ecuación (fila fusionada opcional)
        eq = chk.get("equation")
        if eq:
            para = cells[0].add_paragraph()
            para.paragraph_format.space_before = Pt(2)
            r = para.add_run(eq)
            r.italic = True
            r.font.size = Pt(8.5)
            r.font.color.rgb = CC_MUTED


def _set_cell_shading_light(cell: Any, idx: int) -> None:
    # Alterna ligero
    if idx % 2 == 0:
        _set_cell_shading(cell, CC_SURFACE_SUBTLE)


def _write_cell(cell: Any, text: str, *, bold: bool = False, size: float = 10.0,
                color: RGBColor | None = None, mono: bool = False,
                align: int | None = None) -> None:
    para = cell.paragraphs[0]
    if align is not None:
        para.alignment = align
    run = para.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    if mono:
        run.font.name = "Consolas"


# ── Builder principal ────────────────────────────────────────────────────────

def build_revision_docx(
    *,
    project_name: str,
    project_code: str,
    element_type: str,
    element_type_label: str,
    design_label: str,
    design_mode: str,
    dissipation: str,
    status: str,
    governing: dict[str, Any] | None,
    result: dict[str, Any] | None,
    provided_reinforcement: dict[str, Any] | None,
    confianza: str | None,
    fuente: str | None,
    plano_ref: str | None,
    created_at: datetime | None,
    completed_at: datetime | None,
    building_revision_label: str | None = None,
    module_version: str | None = None,
) -> bytes:
    """Construye la memoria de revisión como bytes de un .docx."""
    doc = Document()

    # Márgenes
    section = doc.sections[0]
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)

    # Encabezado
    _title(doc, f"Memoria de revisión — {element_type_label}")
    status_label, status_color = STATUS_META.get(status, (status, CC_MUTED))
    today = (completed_at or datetime.utcnow()).strftime("%Y-%m-%d %H:%M")
    _p(
        doc,
        f"Veredicto: {status_label}  ·  Emitido: {today}  ·  NSR-10 ({dissipation})"
        + (f"  ·  Motor v{module_version}" if module_version else ""),
        size=10,
        color=status_color,
        space_after=10,
    )

    # Metadatos
    _h2(doc, "Identificación")
    meta_rows: list[tuple[str, str]] = [
        ("Proyecto", f"{project_code} — {project_name}"),
        ("Elemento", f"{element_type_label} · {element_type}"),
        ("Etiqueta", design_label or "—"),
        ("Modo", "Revisión (check)" if design_mode == "check" else design_mode),
    ]
    if building_revision_label:
        meta_rows.append(("Revisión del modelo", building_revision_label))
    _kv_table(doc, meta_rows)

    # Trazabilidad
    _h2(doc, "Trazabilidad")
    conf_label, conf_color = (
        CONFIANZA_META.get(confianza or "", ("— sin declarar —", CC_MUTED))
    )
    _kv_table(
        doc,
        [
            ("Confianza del refuerzo capturado", conf_label),
            ("Fuente", FUENTE_LABEL.get(fuente or "", fuente or "—")),
            ("Plano / referencia", plano_ref or "—"),
            (
                "Creación de la revisión",
                created_at.strftime("%Y-%m-%d %H:%M") if created_at else "—",
            ),
            (
                "Finalización",
                completed_at.strftime("%Y-%m-%d %H:%M") if completed_at else "—",
            ),
        ],
    )
    if confianza == "baja":
        _p(
            doc,
            "La confianza baja indica refuerzo ambiguo o parcial leído del plano; conviene "
            "verificar en campo los chequeos que no cumplen antes de declararlos como "
            "no conformes.",
            size=9.5,
            color=CC_WARN,
            space_after=6,
        )

    # Verificación gobernante
    if governing:
        _h2(doc, "Verificación gobernante")
        _kv_table(
            doc,
            [
                ("ID", governing.get("id", "—")),
                ("Cláusula", governing.get("clause", "—")),
                ("Descripción", governing.get("description", "—")),
                ("Combinación", str(governing.get("governing_combo") or "—")),
                (
                    "Demanda",
                    f"{_fmt_num(governing.get('demand'))} {governing.get('unit') or ''}".strip(),
                ),
                (
                    "Capacidad",
                    f"{_fmt_num(governing.get('capacity'))} {governing.get('unit') or ''}".strip(),
                ),
                ("C/D", _fmt_ratio(governing.get("value"))),
                (
                    "Umbral C/D",
                    _fmt_ratio(governing.get("limit")),
                ),
                ("Estado", "Cumple" if governing.get("passes") else "No cumple"),
            ],
        )
        if governing.get("equation"):
            _p(doc, governing["equation"], size=9.5, color=CC_MUTED, space_after=4)

    # Refuerzo capturado
    _h2(doc, "Refuerzo as-built capturado")
    _render_reinforcement(doc, provided_reinforcement)

    # Chequeos
    checks = (result or {}).get("checks") or []
    _h2(doc, f"Chequeos ({len(checks)})")
    _checks_table(doc, checks)

    # Warnings
    warnings = (result or {}).get("warnings") or []
    if warnings:
        _h2(doc, f"Advertencias ({len(warnings)})")
        for w in warnings:
            _p(doc, f"• {w}", size=10, color=CC_WARN)

    # Trace
    trace = (result or {}).get("trace") or []
    if trace:
        _h2(doc, "Trazabilidad del cálculo")
        for step in trace:
            label = step.get("label") or step.get("id") or "Paso"
            clause = step.get("clause") or ""
            para = doc.add_paragraph()
            r = para.add_run(label)
            r.bold = True
            r.font.size = Pt(10)
            if clause:
                r2 = para.add_run(f"  ({clause})")
                r2.font.size = Pt(9)
                r2.font.color.rgb = CC_MUTED
            eq = step.get("equation")
            res = step.get("result")
            if eq:
                _p(doc, eq, size=9.5, color=CC_MUTED, space_after=2)
            if res:
                _p(doc, f"→ {res}", size=9.5, bold=True, space_after=4)

    # Pie
    _p(
        doc,
        f"Generado por CivilCode Studio — {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        size=8.5,
        color=CC_MUTED,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ─────────────────────────────────────────────────────────────────────────────
# Reporte consolidado por PROYECTO
# ─────────────────────────────────────────────────────────────────────────────

def build_project_revision_docx(
    *,
    project_name: str,
    project_code: str,
    project_client: str | None,
    project_location: str | None,
    revisions: list[dict[str, Any]],
    only_failing: bool = False,
    type_labels: dict[str, str] | None = None,
) -> bytes:
    """Consolidado de TODAS las revisiones de un proyecto en un solo .docx.

    `revisions` es una lista de dicts con las mismas keys que `build_revision_docx`
    (ver el único reporte). `type_labels` es un mapa element_type → nombre bonito
    (p.ej. {"column": "Columna"}); si falta, se usa el element_type crudo.

    Estructura del documento:
      1. Portada de proyecto + resumen de conteos.
      2. Tabla global: una fila por revisión (tipo, label, confianza, status, C/D).
      3. Capítulos por tipo, cada uno con una ficha compacta por revisión y su
         tabla de chequeos. Si `only_failing=True`, sólo entran fail/warn/error.
    """
    if only_failing:
        filtered = [r for r in revisions if r.get("status") in ("fail", "warn", "error")]
    else:
        filtered = revisions

    labels = type_labels or {}
    doc = Document()
    section = doc.sections[0]
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)

    # ── Portada
    _title(doc, "Memoria consolidada de revisión estructural")
    sub = f"{project_code} — {project_name}"
    _p(doc, sub, bold=True, size=13, color=CC_NAVY, space_after=2)
    meta_bits: list[str] = []
    if project_client:
        meta_bits.append(f"Cliente: {project_client}")
    if project_location:
        meta_bits.append(project_location)
    meta_bits.append(datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"))
    _p(doc, "  ·  ".join(meta_bits), size=10, color=CC_MUTED, space_after=10)

    # ── Resumen
    total = len(filtered)
    by_status = {"ok": 0, "warn": 0, "fail": 0, "error": 0, "other": 0}
    for r in filtered:
        s = r.get("status") or "other"
        if s in by_status:
            by_status[s] += 1
        else:
            by_status["other"] += 1

    by_type: dict[str, int] = {}
    for r in filtered:
        et = r.get("element_type") or "—"
        by_type[et] = by_type.get(et, 0) + 1

    _h2(doc, "Resumen")
    scope_label = (
        "Todas las revisiones del proyecto"
        if not only_failing
        else "Revisiones que NO cumplen (fail / warn / error)"
    )
    _p(doc, scope_label, bold=True, size=10, color=CC_FG, space_after=4)
    _kv_table(
        doc,
        [
            ("Total de revisiones", str(total)),
            ("Cumplen", str(by_status["ok"])),
            ("Observaciones", str(by_status["warn"])),
            ("No cumplen", str(by_status["fail"] + by_status["error"])),
        ],
    )
    if by_type:
        tipos_txt = ", ".join(
            f"{labels.get(t, t)} ({n})" for t, n in sorted(by_type.items(), key=lambda kv: -kv[1])
        )
        _p(doc, f"Distribución por tipo: {tipos_txt}", size=10, color=CC_MUTED, space_after=8)

    if not filtered:
        _p(
            doc,
            "No hay revisiones para el filtro seleccionado.",
            italic_hint=False,
            size=11,
            color=CC_MUTED,
            align=WD_ALIGN_PARAGRAPH.CENTER,
        ) if False else _p(doc, "No hay revisiones para el filtro seleccionado.",
                           size=11, color=CC_MUTED, align=WD_ALIGN_PARAGRAPH.CENTER)
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    # ── Tabla global
    _h2(doc, "Índice de revisiones")
    _project_overview_table(doc, filtered, labels)

    # ── Capítulos por tipo
    revisions_by_type: dict[str, list[dict[str, Any]]] = {}
    for r in filtered:
        et = r.get("element_type") or "—"
        revisions_by_type.setdefault(et, []).append(r)

    for et, items in sorted(revisions_by_type.items()):
        doc.add_page_break()
        _h2(doc, f"{labels.get(et, et)}  ({len(items)})")
        for i, r in enumerate(items):
            if i > 0:
                _p(doc, "", size=4, space_after=4)
            _render_revision_summary_block(doc, r)

    # Pie
    _p(
        doc,
        f"Generado por CivilCode Studio — {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        size=8.5,
        color=CC_MUTED,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _project_overview_table(doc: Any, revisions: list[dict[str, Any]],
                            type_labels: dict[str, str]) -> None:
    headers = ["Tipo", "Etiqueta", "Confianza", "Plano", "Estado", "C/D gob."]
    widths = (2.4, 4.6, 2.2, 3.0, 2.5, 1.6)
    table = doc.add_table(rows=1 + len(revisions), cols=len(headers))
    table.autofit = False
    for i, h in enumerate(headers):
        c = table.rows[0].cells[i]
        c.width = Cm(widths[i])
        _set_cell_shading(c, "0B1E3F")
        p = c.paragraphs[0]
        run = p.add_run(h)
        run.bold = True
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for idx, r in enumerate(revisions, start=1):
        row = table.rows[idx].cells
        et = r.get("element_type") or "—"
        _write_cell(row[0], type_labels.get(et, et), size=9.5, bold=True)
        _write_cell(row[1], str(r.get("design_label") or r.get("id", ""))[:48], size=9.5)
        conf = r.get("confianza") or "—"
        conf_label = CONFIANZA_META.get(conf, (conf, CC_MUTED))[0] if conf != "—" else "—"
        _write_cell(row[2], conf_label, size=9)
        _write_cell(row[3], str(r.get("plano_ref") or "—")[:36], size=9, color=CC_MUTED, mono=True)
        status = r.get("status") or "—"
        status_label, status_col = STATUS_META.get(status, (status, CC_MUTED))
        _write_cell(row[4], status_label, size=9.5, color=status_col, bold=True)
        if status in ("fail", "error"):
            _set_cell_shading(row[4], "FBEAEA")
        governing = r.get("governing") or {}
        cd = governing.get("value")
        _write_cell(
            row[5], _fmt_ratio(cd), size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER, bold=True,
        )
        for c in row:
            _set_cell_shading_light(c, idx)


def _render_revision_summary_block(doc: Any, r: dict[str, Any]) -> None:
    """Ficha compacta de UNA revisión dentro del consolidado del proyecto.

    No repite portada ni trazabilidad extensa — sólo lo esencial para el revisor
    que lee el documento completo.
    """
    header = r.get("design_label") or r.get("id", "")[:8]
    para = doc.add_paragraph()
    para.paragraph_format.space_before = Pt(6)
    para.paragraph_format.space_after = Pt(2)
    run = para.add_run(header)
    run.bold = True
    run.font.size = Pt(11.5)
    run.font.color.rgb = CC_NAVY

    status = r.get("status") or "—"
    status_label, status_col = STATUS_META.get(status, (status, CC_MUTED))
    status_run = para.add_run(f"   ·   {status_label}")
    status_run.bold = True
    status_run.font.size = Pt(10)
    status_run.font.color.rgb = status_col

    # Línea compacta: confianza / fuente / plano / disipación
    meta_bits = []
    conf = r.get("confianza")
    if conf:
        meta_bits.append(f"Confianza: {CONFIANZA_META.get(conf, (conf,))[0]}")
    fuente = r.get("fuente")
    if fuente:
        meta_bits.append(FUENTE_LABEL.get(fuente, fuente))
    plano = r.get("plano_ref")
    if plano:
        meta_bits.append(f"Plano: {plano}")
    diss = r.get("dissipation")
    if diss:
        meta_bits.append(f"NSR-10 {diss}")
    if meta_bits:
        _p(doc, "  ·  ".join(meta_bits), size=9.5, color=CC_MUTED, space_after=4)

    # Gobernante en una línea
    governing = r.get("governing")
    if governing:
        clause = governing.get("clause") or ""
        desc = governing.get("description") or ""
        combo = governing.get("governing_combo") or ""
        cd = governing.get("value")
        unit = governing.get("unit") or ""
        para = doc.add_paragraph()
        para.paragraph_format.space_after = Pt(4)
        tag = para.add_run("Gobierna: ")
        tag.bold = True
        tag.font.size = Pt(9.5)
        body = para.add_run(
            f"{clause}  {desc}  · combo {combo or '—'}  · C/D = {_fmt_ratio(cd)}  · "
            f"demanda {_fmt_num(governing.get('demand'))} {unit}  / capacidad "
            f"{_fmt_num(governing.get('capacity'))} {unit}"
        )
        body.font.size = Pt(9.5)

    # Refuerzo (una línea resumen cuando es columna/viga; renderizado completo para otros)
    reinforcement = r.get("provided_reinforcement")
    if reinforcement:
        summary = _one_line_reinforcement(reinforcement)
        if summary:
            para = doc.add_paragraph()
            para.paragraph_format.space_after = Pt(4)
            tag = para.add_run("Refuerzo: ")
            tag.bold = True
            tag.font.size = Pt(9.5)
            val = para.add_run(summary)
            val.font.size = Pt(9.5)
        else:
            # Fallback: render jerárquico compacto
            _render_dict(doc, reinforcement, level=0)

    # Tabla de chequeos (sin ecuación para mantenerlo compacto)
    checks = (r.get("result") or {}).get("checks") or []
    if checks:
        _compact_checks_table(doc, checks)

    warnings = (r.get("result") or {}).get("warnings") or []
    if warnings:
        _p(doc, "Avisos:", bold=True, size=9.5, color=CC_WARN, space_after=1)
        for w in warnings:
            _p(doc, f"• {w}", size=9, color=CC_WARN, space_after=0)


def _one_line_reinforcement(reinforcement: dict[str, Any]) -> str | None:
    """Resumen de una línea para refuerzos conocidos. Devuelve None si no aplica."""
    long_ = reinforcement.get("longitudinal") or {}
    trans = reinforcement.get("transverse") or {}
    if not isinstance(long_, dict) or not isinstance(trans, dict):
        return None
    bits: list[str] = []
    bar = long_.get("bar")
    corner = long_.get("corner_bar")
    n_x = long_.get("n_x")
    n_y = long_.get("n_y")
    n_circ = long_.get("n_circ")
    if n_circ:
        bits.append(f"{n_circ}{bar}")
    elif n_x and n_y:
        total = 2 * int(n_x) + 2 * int(n_y) - 4
        if corner and corner != bar:
            bits.append(f"4{corner}+{total - 4}{bar} ({n_x}×{n_y})")
        else:
            bits.append(f"{total}{bar} ({n_x}×{n_y})")
    elif bar:
        bits.append(str(bar))
    tie = trans.get("bar")
    s_lo = trans.get("s_lo_mm")
    s_mid = trans.get("s_mid_mm")
    legs_x = trans.get("legs_x")
    legs_y = trans.get("legs_y")
    if tie and (s_lo or s_mid):
        legs = f"{legs_y}×{legs_x}" if legs_x and legs_y else ""
        spacing = f"{s_lo or '—'}/{s_mid or '—'} mm"
        bits.append(f"E {tie} {legs} @ {spacing}")
    return " · ".join(bits) if bits else None


def _compact_checks_table(doc: Any, checks: list[dict[str, Any]]) -> None:
    table = doc.add_table(rows=1 + len(checks), cols=5)
    table.autofit = False
    headers = ["Verificación", "Cláusula", "C/D", "Estado", "Observación"]
    widths = (5.4, 2.0, 1.3, 2.0, 5.1)
    for i, h in enumerate(headers):
        c = table.rows[0].cells[i]
        c.width = Cm(widths[i])
        _set_cell_shading(c, "F3F6FB")
        p = c.paragraphs[0]
        run = p.add_run(h)
        run.bold = True
        run.font.size = Pt(9)
        run.font.color.rgb = CC_NAVY
    for idx, chk in enumerate(checks, start=1):
        row = table.rows[idx].cells
        passes = bool(chk.get("passes", True))
        _write_cell(row[0], chk.get("description") or chk.get("id", ""), size=9)
        _write_cell(row[1], chk.get("clause", ""), size=8.5, mono=True, color=CC_MUTED)
        _write_cell(
            row[2],
            _fmt_ratio(chk.get("value")),
            size=9,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            bold=True,
        )
        status_txt = "Cumple" if passes else "No cumple"
        status_col = CC_SUCCESS if passes else CC_DANGER
        _write_cell(row[3], status_txt, size=9, color=status_col, bold=True)
        note = chk.get("note") or chk.get("governing_combo") or ""
        _write_cell(row[4], str(note)[:60], size=8.5, color=CC_MUTED)
        if not passes:
            _set_cell_shading(row[3], "FBEAEA")
