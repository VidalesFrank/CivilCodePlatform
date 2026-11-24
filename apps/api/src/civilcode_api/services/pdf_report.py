"""Memoria de cálculo en PDF para un BeamDesign."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)


def _styles() -> dict[str, ParagraphStyle]:
    s = getSampleStyleSheet()
    cc_blue = colors.HexColor("#1E6FE8")
    cc_navy = colors.HexColor("#0B1E3F")
    styles = {
        "title": ParagraphStyle(
            "title",
            parent=s["Title"],
            textColor=cc_navy,
            fontSize=20,
            leading=24,
            spaceAfter=6,
        ),
        "subtitle": ParagraphStyle(
            "subtitle",
            parent=s["Normal"],
            textColor=cc_blue,
            fontSize=11,
            leading=14,
            spaceAfter=12,
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=s["Heading2"],
            textColor=cc_navy,
            fontSize=14,
            spaceBefore=10,
            spaceAfter=6,
        ),
        "normal": s["Normal"],
        "small": ParagraphStyle("small", parent=s["Normal"], fontSize=8, leading=10),
    }
    return styles


def _header(elements_out: list, styles: dict, design: dict) -> None:
    name = design.get("name", "Diseño de vigas")
    config = design.get("config") or {}
    elements_out.append(Paragraph("CivilCode Studio", styles["subtitle"]))
    elements_out.append(Paragraph(f"Memoria de diseño — {name}", styles["title"]))
    today = datetime.now().strftime("%Y-%m-%d %H:%M")
    elements_out.append(
        Paragraph(
            f"Fecha de emisión: {today}  ·  Norma: NSR-10 (flexión + cortante simplificado)",
            styles["small"],
        )
    )
    elements_out.append(Spacer(1, 10))

    data = [
        ["f'c (MPa)", str(config.get("fc_mpa", "—"))],
        ["fy (MPa)", str(config.get("fy_mpa", "—"))],
        ["Recubrimiento (mm)", str(config.get("cover_mm", "—"))],
        ["Ductilidad", str(config.get("ductility", "—"))],
        ["Carga viva (kN/m²)", str(config.get("live_load_kN_m2", "—"))],
        ["Carga muerta extra (kN/m²)", str(config.get("dead_extra_kN_m2", "—"))],
        ["Ancho aferente (m)", str(config.get("tributary_width_m", "—"))],
    ]
    t = Table(data, colWidths=[70 * mm, 50 * mm])
    t.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#ECF1F7")),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#0B1E3F")),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#BDC9D9")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements_out.append(t)
    elements_out.append(Spacer(1, 12))


def _summary_block(elements_out: list, styles: dict, summary: dict) -> None:
    elements_out.append(Paragraph("Resumen global", styles["h2"]))
    data = [
        ["N° de vigas diseñadas", str(summary.get("n_elements", 0))],
        ["Vigas OK (sin warnings)", f"{summary.get('n_elements_ok', 0)}/{summary.get('n_elements', 0)}"],
        ["Longitud total de vigas (m)", f"{summary.get('total_length_m', 0):.2f}"],
        ["As prom. apoyo (cm²)", f"{summary.get('total_as_top_cm2_avg', 0):.2f}"],
        ["As prom. centro (cm²)", f"{summary.get('total_as_bot_cm2_avg', 0):.2f}"],
        ["Warnings totales", str(summary.get("total_warnings", 0))],
    ]
    t = Table(data, colWidths=[90 * mm, 50 * mm])
    t.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#ECF1F7")),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#BDC9D9")),
            ]
        )
    )
    elements_out.append(t)
    elements_out.append(Spacer(1, 12))


def _rebar_schedule(elements_out: list, styles: dict, elems: list[dict]) -> None:
    elements_out.append(Paragraph("Cuadro de despiece", styles["h2"]))
    head = [
        "Tag",
        "Sección",
        "L (m)",
        "wu (kN/m)",
        "Mu⁻\n(kN·m)",
        "Barra\napoyo",
        "φMn⁻",
        "Barra\ncentro",
        "φMn+",
        "Vu",
        "Estribo",
        "φVn",
        "Chk",
    ]
    data = [head]
    for e in elems:
        if not e or e.get("error"):
            continue
        geom = e.get("geom") or {}
        loads = e.get("loads") or {}
        dem = e.get("demands") or {}
        cap = e.get("capacity") or {}
        sh = e.get("shear") or {}
        stir = sh.get("stirrup") or {}
        data.append(
            [
                str(e.get("tag", "—")),
                (e.get("section_name") or "—")[:28],
                f"{geom.get('length_m', 0):.2f}",
                f"{loads.get('wu_kN_m', 0):.2f}",
                f"{dem.get('mu_apoyo_kNm', 0):.2f}",
                f"{cap.get('bar_apoyo', {}).get('n', '—')}{cap.get('bar_apoyo', {}).get('bar', '')}",
                f"{cap.get('phi_mn_apoyo_kNm', 0):.2f}",
                f"{cap.get('bar_centro', {}).get('n', '—')}{cap.get('bar_centro', {}).get('bar', '')}",
                f"{cap.get('phi_mn_centro_kNm', 0):.2f}",
                f"{sh.get('vu_at_d_kN', 0):.2f}",
                (
                    f"E{stir.get('bar', '#3')} @{stir.get('s_gen_cm', 0)}cm"
                    if sh.get("needs_stirrups")
                    else f"E{stir.get('bar', '#3')} min"
                ),
                f"{stir.get('phi_vn_kN', 0):.2f}",
                "OK" if e.get("ok") else "!",
            ]
        )
    t = Table(data, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 7),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E6FE8")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.2, colors.HexColor("#BDC9D9")),
                ("ALIGN", (2, 1), (-2, -1), "RIGHT"),
                ("ALIGN", (-1, 1), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F9FC")]),
            ]
        )
    )
    elements_out.append(t)
    elements_out.append(Spacer(1, 10))


def _warnings_block(elements_out: list, styles: dict, elems: list[dict]) -> None:
    wlist: list[str] = []
    for e in elems:
        tag = e.get("tag", "?")
        for w in e.get("warnings", []) or []:
            wlist.append(f"V-{tag}: {w}")
    if not wlist:
        return
    elements_out.append(PageBreak())
    elements_out.append(Paragraph("Advertencias", styles["h2"]))
    for w in wlist[:300]:  # cap
        elements_out.append(Paragraph(w, styles["small"]))
    elements_out.append(Spacer(1, 8))


def generate_beam_design_pdf(design: dict[str, Any], summary: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        title=f"Memoria - {design.get('name', 'Viga')}",
        author="CivilCode Studio",
    )
    styles = _styles()
    story: list = []

    _header(story, styles, design)
    _summary_block(story, styles, summary)
    _rebar_schedule(story, styles, summary.get("elements") or [])
    _warnings_block(story, styles, summary.get("elements") or [])

    doc.build(story)
    return buf.getvalue()


# ═══════════════════════════════════════════════════════════════════════════
# PDF para columnas
# ═══════════════════════════════════════════════════════════════════════════

def _column_header(elements_out: list, styles: dict, design: dict, mode: str) -> None:
    name = design.get("name", "Diseño de columnas")
    config = design.get("config") or {}
    elements_out.append(Paragraph("CivilCode Studio", styles["subtitle"]))
    elements_out.append(Paragraph(f"Memoria de diseño — {name}", styles["title"]))
    today = datetime.now().strftime("%Y-%m-%d %H:%M")
    elements_out.append(
        Paragraph(
            f"Fecha: {today}  ·  Norma: NSR-10  ·  Modo: {mode.upper()}  ·  Flexo-compresión biaxial (Bresler α=1)",
            styles["small"],
        )
    )
    elements_out.append(Spacer(1, 10))

    data = [
        ["f'c (MPa)", str(config.get("fc_mpa", "—"))],
        ["fy (MPa)", str(config.get("fy_mpa", "—"))],
        ["Recubrimiento (mm)", str(config.get("cover_mm", "—"))],
        ["Ductilidad", str(config.get("ductility", "—"))],
        ["ρ longitudinal objetivo", str(config.get("rho_long_target", "—"))],
    ]
    if not config.get("use_forces"):
        data += [
            ["Área aferente (m²)", str(config.get("tributary_area_m2", "—"))],
            ["Niveles encima", str(config.get("levels_above", "—"))],
            ["CM losa (kN/m²)", str(config.get("dead_slab_kN_m2", "—"))],
            ["CV (kN/m²)", str(config.get("live_kN_m2", "—"))],
        ]
    t = Table(data, colWidths=[70 * mm, 50 * mm])
    t.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#ECF1F7")),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#0B1E3F")),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#BDC9D9")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements_out.append(t)
    elements_out.append(Spacer(1, 12))


def _column_summary_block(
    elements_out: list, styles: dict, summary: dict, mode: str
) -> None:
    elements_out.append(Paragraph("Resumen global", styles["h2"]))
    results = summary.get("stacks") or summary.get("columns") or []
    total_weight = sum(
        (r.get("layout") or {}).get("weight_total_kg", 0) or 0 for r in results
    )
    total_long = sum(
        (r.get("layout") or {}).get("weight_long_kg", 0) or 0 for r in results
    )
    total_stir = sum(
        (r.get("layout") or {}).get("weight_stirrup_kg", 0) or 0 for r in results
    )
    data = [
        [
            "N° de " + ("stacks" if mode == "envelope" else "columnas"),
            str(summary.get("n_stacks", summary.get("n_elements", 0))),
        ],
        [
            "OK (sin warnings)",
            f"{summary.get('n_stacks_ok', summary.get('n_elements_ok', 0))}/{summary.get('n_stacks', summary.get('n_elements', 0))}",
        ],
        ["Warnings totales", str(summary.get("total_warnings", 0))],
        ["Acero longitudinal (kg)", f"{total_long:.1f}"],
        ["Acero estribos (kg)", f"{total_stir:.1f}"],
        ["Acero TOTAL (kg)", f"{total_weight:.1f}"],
    ]
    t = Table(data, colWidths=[90 * mm, 50 * mm])
    t.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#ECF1F7")),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#DDE9F5")),
                ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 9),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#BDC9D9")),
            ]
        )
    )
    elements_out.append(t)
    elements_out.append(Spacer(1, 12))


def _column_schedule(
    elements_out: list, styles: dict, results: list[dict], mode: str
) -> None:
    elements_out.append(Paragraph("Cuadro de despiece", styles["h2"]))
    head = [
        "ID",
        "Pisos",
        "Sección",
        "Pu\n(kN)",
        "Mu\n(kN·m)",
        "As long.",
        "ρ (%)",
        "φPn_max",
        "P-util",
        "Bresler",
        "Estribo",
        "Peso\n(kg)",
        "Chk",
    ]
    data = [head]
    for r in results:
        if not r or r.get("error"):
            data.append([
                r.get("stack_id") or r.get("tag") or "?",
                "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", "—",
                "✗",
            ])
            continue
        geom = r.get("geom") or {}
        dem = r.get("demands_worst") or r.get("demands") or {}
        cap = r.get("capacity") or {}
        long_ = r.get("longitudinal") or {}
        sh = r.get("shear") or {}
        stir = sh.get("stirrup") or {}
        lay = r.get("layout") or {}
        sec = f"{int(geom.get('b_cm', 0))}×{int(geom.get('h_cm', 0))}"
        data.append([
            r.get("stack_id") or r.get("tag") or "—",
            str(r.get("n_stories", "—")),
            sec,
            f"{dem.get('Pu_kN', 0):.0f}",
            f"{max(dem.get('Mux_kNm', 0), dem.get('Muy_kNm', 0)):.0f}",
            f"{long_.get('n', '?')}{long_.get('bar', '')}",
            f"{(long_.get('rho_prov', 0) * 100):.2f}",
            f"{cap.get('phi_Pn_max_kN', 0):.0f}",
            f"{cap.get('axial_utilization', 0):.2f}",
            f"{cap.get('bresler', 0):.2f}" if cap.get("bresler") is not None else "—",
            f"E{stir.get('bar', '#3')} @{int(stir.get('s_gen_mm', 150))/10:.1f}cm",
            f"{lay.get('weight_total_kg', 0):.0f}",
            "OK" if r.get("ok") else "!",
        ])
    t = Table(data, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 7),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E6FE8")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.2, colors.HexColor("#BDC9D9")),
                ("ALIGN", (3, 1), (-2, -1), "RIGHT"),
                ("ALIGN", (-1, 1), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F9FC")]),
            ]
        )
    )
    elements_out.append(t)
    elements_out.append(Spacer(1, 10))


def _column_warnings_block(elements_out: list, styles: dict, results: list[dict]) -> None:
    wlist: list[str] = []
    for r in results:
        rid = r.get("stack_id") or r.get("tag") or "?"
        for w in r.get("warnings", []) or []:
            wlist.append(f"{rid}: {w}")
    if not wlist:
        return
    elements_out.append(PageBreak())
    elements_out.append(Paragraph("Advertencias", styles["h2"]))
    for w in wlist[:300]:
        elements_out.append(Paragraph(w, styles["small"]))
    elements_out.append(Spacer(1, 8))


def _column_nsr10_notes(elements_out: list, styles: dict) -> None:
    elements_out.append(PageBreak())
    elements_out.append(Paragraph("Notas NSR-10", styles["h2"]))
    notes = [
        "<b>C.21.6.3.1</b> Cuantía longitudinal 1% ≤ ρ ≤ 6% (recomendado hasta 4%). Mínimo 4 barras.",
        "<b>C.22.4.2.2</b> φPn_max = 0.80 · φ · [0.85·f'c·(Ag − Ast) + fy·Ast]  con φ = 0.65 (estribos).",
        "<b>C.21.6.4.1</b> Zona de confinamiento lo = max(h, Ln/6, 450 mm) en ambos extremos de cada tramo.",
        "<b>C.21.6.4.3</b> Spacing en zona lo: DES s_o = min(6·db_long, b/4, 100 mm); DMO s_o = min(8·db_long, b/4, 150 mm).",
        "<b>C.21.6.4.5</b> Spacing en zona general: s_gen = min(16·db_long, 48·db_estribo, b, h, 150 mm).",
        "<b>C.12.3</b> Longitud de desarrollo en compresión ld_c = max(0.24·fy·db/√f'c, 0.043·fy·db) con ld_c ≥ 200 mm.",
        "<b>C.12.15.1</b> Traslapo clase B = 1.3·ld_c. Empalmes SOLO en el tercio central del tramo (fuera de zona lo).",
        "<b>Bresler α=1</b> Verificación biaxial: Mux/φMnx + Muy/φMny ≤ 1 (conservador).",
    ]
    for n in notes:
        elements_out.append(Paragraph(f"• {n}", styles["small"]))
        elements_out.append(Spacer(1, 3))


def generate_column_design_pdf(design: dict[str, Any], summary: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        title=f"Memoria - {design.get('name', 'Columnas')}",
        author="CivilCode Studio",
    )
    styles = _styles()
    story: list = []
    mode = str(summary.get("mode") or "tributary")
    results = summary.get("stacks") or summary.get("columns") or []

    _column_header(story, styles, design, mode)
    _column_summary_block(story, styles, summary, mode)
    _column_schedule(story, styles, results, mode)
    _column_warnings_block(story, styles, results)
    _column_nsr10_notes(story, styles)

    doc.build(story)
    return buf.getvalue()
