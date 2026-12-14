"""Task Celery — design_columns.run_column_design

Diseño de columnas NSR-10 con dos modos:

1. **Legacy tributaria** (config.use_forces=False): cada columna se diseña
   individualmente estimando Pu por área aferente × niveles × cargas.
2. **Envolvente real** (config.use_forces=True): agrupa columnas en stacks
   verticales, lee demandas P/M2/M3/V2/V3 de `element_forces` y diseña
   cada stack como unidad usando el peor combo.

Chequeos NSR-10:
- Axial: φPn_max = 0.80·φ·[0.85·fc·(Ag − Ast) + fy·Ast]   (C.22.4.2.2)
- Flexo-compresión biaxial: Bresler α=1  Mux/φMnx + Muy/φMny ≤ 1
- Cortante: Vc = 0.17·√fc·b·d, estribos de confinamiento (C.21.6.4)
- Cuantía longitudinal: 0.01 ≤ ρ ≤ 0.04 (recomendado; hasta 0.06 permitido).
- Zona lo = max(h, Ln/6, 450 mm) con spacing s_conf según ductilidad.
- Despiece longitudinal (ld_c, traslapo clase B, piezas comerciales 9m).


.. deprecated:: Fase 3 (2026-12-14)
    Lógica NSR-10 propia del worker, con errores documentados en
    docs/engineering/methodology/README.md ("CivilCode (se corrigen al migrar al motor)").
    Se mantiene solo mientras la UI use los endpoints viejos. Lo nuevo es
    `tasks.design_elements.run_element_design` (orquesta `engine.design`) expuesto en
    `/api/v1/.../element-designs`.
"""

from __future__ import annotations

import math
import traceback
from dataclasses import asdict
from datetime import UTC, datetime
from uuid import UUID

from celery import Task
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from civilcode_api.config import get_settings
from civilcode_api.models.column_design import ColumnDesign
from civilcode_api.models.element import Element
from civilcode_api.models.section import Section
from civilcode_api.models.structure import Node

from ..celery_app import app
from ..services.column_envelope import (
    ColumnDemandSet,
    compute_column_demands,
)
from ..services.column_grouper import ColumnStack, stack_columns
from ..services.column_rebar_layout import (
    _bar_area_cm2,
    build_column_rebar_layout,
    select_longitudinal_arrangement,
)
from ._rc_helpers import (
    PHI_AXIAL_TIED,
    PHI_FLEX,
    PHI_SHEAR,
    REBAR_DB,
    bar_area_cm2,
    phi_mn_kNm,
    vc_kN,
)

CONCRETE_DENSITY_KN_M3 = 24.0


def _resolve_section_dims(
    db: Session, element: Element
) -> tuple[float, float, str | None]:
    """Devuelve (b_m, h_m, section_name) para un elemento columna.

    Intenta en orden:
    1. element.section_id → Section.params.b_m / h_m
    2. element.properties.geometry.base / height (fallback cuando el importer
       no linkeó la sección pero sí hidrató la geometría)
    3. (0, 0, None) si no se puede determinar
    """
    sec_name: str | None = None
    if element.section_id:
        sec = db.get(Section, element.section_id)
        if sec:
            sec_name = sec.name
            if sec.params:
                b = sec.params.get("b_m") or sec.params.get("B") or sec.params.get("base")
                h = sec.params.get("h_m") or sec.params.get("D") or sec.params.get("depth")
                try:
                    bf, hf = float(b or 0), float(h or 0)
                except (TypeError, ValueError):
                    bf, hf = 0.0, 0.0
                if bf > 0 and hf > 0:
                    return bf, hf, sec_name

    # Fallback 1: properties.geometry hidratada por el importer
    props = element.properties or {}
    geom = props.get("geometry") if isinstance(props, dict) else None
    if isinstance(geom, dict):
        b = geom.get("base") or geom.get("b_m")
        h = geom.get("height") or geom.get("h_m")
        try:
            bf, hf = float(b or 0), float(h or 0)
        except (TypeError, ValueError):
            bf, hf = 0.0, 0.0
        if bf > 0 and hf > 0:
            return bf, hf, sec_name or props.get("design_section")

    # Fallback 2: design_section explícito en properties (parsear "C_0.40x0.80")
    design_sec = props.get("design_section") if isinstance(props, dict) else None
    if isinstance(design_sec, str):
        import re
        m = re.search(r"(\d+(?:\.\d+)?)[xX×](\d+(?:\.\d+)?)", design_sec)
        if m:
            try:
                return float(m.group(1)), float(m.group(2)), design_sec
            except ValueError:
                pass

    return 0.0, 0.0, sec_name


def _sync_session_factory() -> sessionmaker[Session]:
    settings = get_settings()
    sync_url = settings.database_url.replace("+asyncpg", "+psycopg")
    engine = create_engine(sync_url, future=True)
    return sessionmaker(engine, expire_on_commit=False, future=True)


# ═══════════════════════════════════════════════════════════════════════════
# Capacidades
# ═══════════════════════════════════════════════════════════════════════════

def _phi_pn_max_kN(ag_cm2: float, ast_cm2: float, fc_mpa: float, fy_mpa: float) -> float:
    """φPn_max = 0.80 · φ · [0.85·fc·(Ag − Ast) + fy·Ast]  (NSR-10 C.22.4.2.2)."""
    pn_N = 0.85 * fc_mpa * (ag_cm2 - ast_cm2) * 100.0 + fy_mpa * ast_cm2 * 100.0
    return 0.80 * PHI_AXIAL_TIED * pn_N / 1000.0


def _column_axial_tributary_pu_kN(
    tributary_area_m2: float,
    levels_above: int,
    dead_slab_kN_m2: float,
    live_kN_m2: float,
    self_weight_kN_m: float,
    story_height_m: float,
) -> float:
    if tributary_area_m2 <= 0 or levels_above <= 0:
        return 0.0
    dead_total = (dead_slab_kN_m2 + 1.0) * tributary_area_m2 * levels_above
    live_total = live_kN_m2 * tributary_area_m2 * levels_above
    sw_column = self_weight_kN_m * story_height_m * levels_above
    return 1.2 * (dead_total + sw_column) + 1.6 * live_total


def _required_as_biaxial(
    pu_kN: float,
    mux_kNm: float,
    muy_kNm: float,
    b_cm: float,
    h_cm: float,
    fc_mpa: float,
    fy_mpa: float,
    cover_cm: float,
    rho_min: float = 0.01,
    rho_max: float = 0.04,
) -> tuple[float, dict]:
    """Determina el As total requerido para cumplir Bresler α=1 iterativamente.

    Devuelve (as_required_cm2, details). Si rho_max no alcanza, devuelve
    as_required_cm2 = rho_max·Ag y marca insufficient=True en details.
    """
    ag_cm2 = b_cm * h_cm
    d_x = h_cm - cover_cm - 1.2  # peralte en dirección "x" (aplica Mux)
    d_y = b_cm - cover_cm - 1.2  # peralte en dirección "y" (aplica Muy)
    details = {"insufficient": False, "iter": 0, "bresler": 0.0, "axial_util": 0.0}

    as_try_cm2 = rho_min * ag_cm2
    as_max_cm2 = rho_max * ag_cm2
    step_cm2 = max(0.5, 0.02 * ag_cm2)

    while as_try_cm2 <= as_max_cm2 + 1e-6:
        phi_pn = _phi_pn_max_kN(ag_cm2, as_try_cm2, fc_mpa, fy_mpa)
        # Asignamos la mitad del As a cada cara extrema para flexión por eje
        as_face = as_try_cm2 / 2.0
        phi_mnx = phi_mn_kNm(as_face, fc_mpa, fy_mpa, b_cm, d_x)
        phi_mny = phi_mn_kNm(as_face, fc_mpa, fy_mpa, h_cm, d_y)
        axial_util = pu_kN / phi_pn if phi_pn > 0 else float("inf")
        bresler_x = (mux_kNm / phi_mnx) if phi_mnx > 0 else (float("inf") if mux_kNm > 0 else 0)
        bresler_y = (muy_kNm / phi_mny) if phi_mny > 0 else (float("inf") if muy_kNm > 0 else 0)
        bresler = bresler_x + bresler_y
        details["iter"] += 1
        details["bresler"] = bresler
        details["axial_util"] = axial_util
        if axial_util <= 1.0 and bresler <= 1.0:
            return as_try_cm2, details
        as_try_cm2 += step_cm2

    details["insufficient"] = True
    return as_max_cm2, details


# ═══════════════════════════════════════════════════════════════════════════
# Modo legacy: diseño por columna individual (tributaria)
# ═══════════════════════════════════════════════════════════════════════════

def _design_single_column(db: Session, element: Element, config: dict) -> dict:
    fc = float(config.get("fc_mpa", 28.0))
    fy = float(config.get("fy_mpa", 420.0))
    cover_mm = float(config.get("cover_mm", 40.0))
    ductility = str(config.get("ductility", "DMO"))
    pu_override = config.get("Pu_kN")
    mux_override = config.get("Mux_kNm")
    muy_override = config.get("Muy_kNm")
    vu_override = config.get("Vu_kN")

    tributary_area_m2 = float(config.get("tributary_area_m2", 20.0))
    levels_above = int(config.get("levels_above", 1))
    dead_slab_kN_m2 = float(config.get("dead_slab_kN_m2", 5.0))
    live_kN_m2 = float(config.get("live_kN_m2", 2.0))

    ni = db.get(Node, element.node_i_id) if element.node_i_id else None
    nj = db.get(Node, element.node_j_id) if element.node_j_id else None
    if not ni or not nj:
        return {"element_id": str(element.id), "ok": False, "error": "nodos no encontrados"}
    dx = nj.x - ni.x
    dy = nj.y - ni.y
    dz = nj.z - ni.z
    length_m = math.sqrt(dx * dx + dy * dy + dz * dz)

    b_m, h_m, sec_name = _resolve_section_dims(db, element)
    used_default = False
    if b_m <= 0 or h_m <= 0:
        # Fallback final: usar dimensiones default del config
        default_b_cm = float(config.get("default_b_cm", 0.0))
        default_h_cm = float(config.get("default_h_cm", 0.0))
        if default_b_cm > 0 and default_h_cm > 0:
            b_m = default_b_cm / 100.0
            h_m = default_h_cm / 100.0
            used_default = True
            sec_name = sec_name or f"default {default_b_cm:.0f}×{default_h_cm:.0f}"
        else:
            return {
                "element_id": str(element.id),
                "tag": element.tag,
                "ok": False,
                "error": "sin sección asignada ni geometría ni default",
            }
    b_cm = b_m * 100.0
    h_cm = h_m * 100.0
    cover_cm = cover_mm / 10.0

    # Demandas
    self_weight_kN_m = b_m * h_m * CONCRETE_DENSITY_KN_M3
    pu_est = _column_axial_tributary_pu_kN(
        tributary_area_m2, levels_above, dead_slab_kN_m2, live_kN_m2,
        self_weight_kN_m, length_m,
    )
    pu = float(pu_override) if pu_override is not None else pu_est
    mux = float(mux_override) if mux_override is not None else 0.0
    muy = float(muy_override) if muy_override is not None else 0.0
    vu = float(vu_override) if vu_override is not None else pu * 0.1

    # Dimensionamiento iterativo con Bresler
    as_req, iter_details = _required_as_biaxial(
        pu, mux, muy, b_cm, h_cm, fc, fy, cover_cm
    )

    # Despiece con layout (1 tramo de longitud length_m)
    layout = build_column_rebar_layout(
        stack_id=f"COL-{element.tag}",
        total_height_m=length_m,
        story_heights_m=[length_m],
        b_cm=b_cm,
        h_cm=h_cm,
        cover_cm=cover_cm,
        fc_mpa=fc,
        fy_mpa=fy,
        fys_mpa=float(config.get("fys_mpa", 420.0)),
        ductility=ductility,
        as_required_cm2=as_req,
    )

    # Capacidades finales con el armado elegido
    as_prov = layout.continuous_count * _bar_area_cm2(layout.continuous_bar)
    phi_pn_max = _phi_pn_max_kN(b_cm * h_cm, as_prov, fc, fy)
    d_x = h_cm - cover_cm - 1.2
    d_y = b_cm - cover_cm - 1.2
    phi_mnx = phi_mn_kNm(as_prov / 2.0, fc, fy, b_cm, d_x)
    phi_mny = phi_mn_kNm(as_prov / 2.0, fc, fy, h_cm, d_y)
    axial_util = pu / phi_pn_max if phi_pn_max > 0 else float("inf")
    bresler = 0.0
    if phi_mnx > 0 and phi_mny > 0:
        bresler = mux / phi_mnx + muy / phi_mny

    # Cortante
    d_eff = h_cm - cover_cm - 1.2
    phi_vc = PHI_SHEAR * vc_kN(fc, b_cm, d_eff)
    av_cm2 = 2.0 * bar_area_cm2(9.52)
    vs_prov_kN = av_cm2 * (fy / 10.0) * d_eff / max(layout.s_gen_mm / 10.0, 1.0)
    phi_vn = PHI_SHEAR * (vc_kN(fc, b_cm, d_eff) + vs_prov_kN)

    warnings: list[str] = list(layout.warnings)
    if used_default:
        warnings.append(
            "Sección asignada por default (importer no linkeó); verificar manualmente antes de construir."
        )
    if axial_util > 1.0:
        warnings.append(f"φPn_max ({phi_pn_max:.1f} kN) < Pu ({pu:.1f} kN). Insuficiente.")
    if math.isfinite(bresler) and bresler > 1.0:
        warnings.append(f"Bresler ({bresler:.2f}) > 1.0. Revisar armado o dimensiones.")
    if phi_vn < vu:
        warnings.append(f"φVn ({phi_vn:.1f}) < Vu ({vu:.1f}). Reforzar estribos.")

    return {
        "element_id": str(element.id),
        "tag": element.tag,
        "section_name": sec_name,
        "ok": not warnings,
        "mode": "tributary",
        "geom": {
            "b_cm": round(b_cm, 1), "h_cm": round(h_cm, 1),
            "length_m": round(length_m, 3), "ag_cm2": round(b_cm * h_cm, 1),
        },
        "demands": {
            "Pu_kN": round(pu, 2),
            "Mux_kNm": round(mux, 2), "Muy_kNm": round(muy, 2),
            "Vu_kN": round(vu, 2), "Pu_estimated_kN": round(pu_est, 2),
        },
        "longitudinal": {
            "bar": layout.continuous_bar,
            "n": layout.continuous_count,
            "as_prov_cm2": round(as_prov, 2),
            "rho_prov": round(layout.rho_long, 4),
            "rho_min": 0.01, "rho_max": 0.04,
        },
        "capacity": {
            "phi_Pn_max_kN": round(phi_pn_max, 2),
            "phi_Mnx_kNm": round(phi_mnx, 2),
            "phi_Mny_kNm": round(phi_mny, 2),
            "axial_utilization": round(axial_util, 3),
            "bresler": round(bresler, 3) if math.isfinite(bresler) else None,
        },
        "shear": {
            "phi_Vc_kN": round(phi_vc, 2),
            "phi_Vn_kN": round(phi_vn, 2),
            "stirrup": {
                "bar": "#3",
                "s_conf_mm": layout.s_conf_mm,
                "s_gen_mm": layout.s_gen_mm,
                "lo_mm": layout.lo_mm,
            },
        },
        "layout": {
            "ld_compression_mm": layout.ld_compression_mm,
            "lap_class_B_mm": layout.lap_class_B_mm,
            "stirrup_bands": [asdict(b) for b in layout.stirrup_bands],
            "commercial_pieces": [asdict(p) for p in layout.commercial_pieces],
            "bars_positions": [asdict(b) for b in layout.bars],
            "weight_total_kg": layout.weight_total_kg,
            "weight_long_kg": layout.weight_long_kg,
            "weight_stirrup_kg": layout.weight_stirrup_kg,
        },
        "warnings": warnings,
    }


# ═══════════════════════════════════════════════════════════════════════════
# Modo envolvente: diseño por stack con demandas reales
# ═══════════════════════════════════════════════════════════════════════════

def _design_stack(
    db: Session,
    revision_id: UUID,
    stack: ColumnStack,
    config: dict,
) -> dict:
    """Diseña un stack completo usando envolvente de demandas por combo."""
    fc = float(config.get("fc_mpa", 28.0))
    fy = float(config.get("fy_mpa", 420.0))
    fys = float(config.get("fys_mpa", 420.0))
    cover_mm = float(config.get("cover_mm", 40.0))
    cover_cm = cover_mm / 10.0
    ductility = str(config.get("ductility", "DMO"))

    combo_gravity = list(config.get("combo_gravity") or [])
    combo_axial_max = list(config.get("combo_axial_max") or [])
    combo_moment_max = list(config.get("combo_moment_max") or [])
    all_combos = list({*combo_gravity, *combo_axial_max, *combo_moment_max})

    # Sección gobernante: toma la del tramo inferior. Si no hay section_id
    # linkeado, intenta properties.geometry como fallback.
    b_cm: float | None = None
    h_cm: float | None = None
    section_names: set[str] = set()
    for el_in_stack in stack.elements:
        el = db.get(Element, el_in_stack.element_id)
        if not el:
            continue
        b_m, h_m, sec_name = _resolve_section_dims(db, el)
        if b_m <= 0 or h_m <= 0:
            continue
        if b_cm is None:
            # Primer elemento con geometría válida define la sección
            b_cm = b_m * 100.0
            h_cm = h_m * 100.0
        if sec_name:
            section_names.add(sec_name)

    used_default = False
    if b_cm is None or h_cm is None:
        default_b_cm = float(config.get("default_b_cm", 0.0))
        default_h_cm = float(config.get("default_h_cm", 0.0))
        if default_b_cm > 0 and default_h_cm > 0:
            b_cm = default_b_cm
            h_cm = default_h_cm
            used_default = True
            section_names.add(f"default {default_b_cm:.0f}×{default_h_cm:.0f}")
        else:
            return {
                "stack_id": stack.id,
                "ok": False,
                "error": "sin dimensiones en ningún tramo del stack ni default",
            }

    # ── Demandas por elemento (envolvente por combo) ────────────────────────
    per_element_demands: list[dict] = []
    pu_worst = 0.0
    mux_worst = 0.0
    muy_worst = 0.0
    vu_worst = 0.0
    for el_in_stack in stack.elements:
        demands = compute_column_demands(db, revision_id, el_in_stack.tag, all_combos)
        env = demands.envelope() if demands.stations else {}
        worst = demands.worst_axial_moment() if demands.stations else {}
        per_element_demands.append({
            "element_id": str(el_in_stack.element_id),
            "tag": el_in_stack.tag,
            "level_name": el_in_stack.level_name,
            "z_bottom_m": round(el_in_stack.z_bottom, 3),
            "z_top_m": round(el_in_stack.z_top, 3),
            "length_m": round(el_in_stack.length_m, 3),
            "envelope": env,
            "worst": worst,
            "n_stations": len(demands.stations),
        })
        if env:
            pu_worst = max(pu_worst, env.get("p_comp_max_kN", 0.0))
            mux_worst = max(mux_worst, env.get("m3_max_kNm", 0.0))
            muy_worst = max(muy_worst, env.get("m2_max_kNm", 0.0))
            vu_worst = max(vu_worst, env.get("v2_max_kN", 0.0), env.get("v3_max_kN", 0.0))

    if pu_worst == 0.0 and mux_worst == 0.0 and muy_worst == 0.0:
        # No hay demandas en element_forces para los tags del stack
        return {
            "stack_id": stack.id,
            "ok": False,
            "warnings": ["No hay registros en element_forces para los tags del stack con los combos indicados"],
            "elements": per_element_demands,
        }

    # ── Dimensionamiento ─────────────────────────────────────────────────────
    as_req, iter_details = _required_as_biaxial(
        pu_worst, mux_worst, muy_worst, b_cm, h_cm, fc, fy, cover_cm
    )

    # ── Despiece con story_heights reales ────────────────────────────────────
    story_heights = [round(e.length_m, 3) for e in stack.elements]
    layout = build_column_rebar_layout(
        stack_id=stack.id,
        total_height_m=stack.total_height_m,
        story_heights_m=story_heights,
        b_cm=b_cm, h_cm=h_cm,
        cover_cm=cover_cm,
        fc_mpa=fc, fy_mpa=fy, fys_mpa=fys,
        ductility=ductility,
        as_required_cm2=as_req,
    )

    # ── Capacidades finales ─────────────────────────────────────────────────
    as_prov = layout.continuous_count * _bar_area_cm2(layout.continuous_bar)
    phi_pn_max = _phi_pn_max_kN(b_cm * h_cm, as_prov, fc, fy)
    d_x = h_cm - cover_cm - 1.2
    d_y = b_cm - cover_cm - 1.2
    phi_mnx = phi_mn_kNm(as_prov / 2.0, fc, fy, b_cm, d_x)
    phi_mny = phi_mn_kNm(as_prov / 2.0, fc, fy, h_cm, d_y)
    axial_util = pu_worst / phi_pn_max if phi_pn_max > 0 else float("inf")
    bresler = 0.0
    if phi_mnx > 0 and phi_mny > 0:
        bresler = mux_worst / phi_mnx + muy_worst / phi_mny

    # Cortante
    d_eff = h_cm - cover_cm - 1.2
    phi_vc = PHI_SHEAR * vc_kN(fc, b_cm, d_eff)
    av_cm2 = 2.0 * bar_area_cm2(9.52)
    vs_prov_kN = av_cm2 * (fy / 10.0) * d_eff / max(layout.s_gen_mm / 10.0, 1.0)
    phi_vn = PHI_SHEAR * (vc_kN(fc, b_cm, d_eff) + vs_prov_kN)

    warnings: list[str] = list(layout.warnings)
    if used_default:
        warnings.append(
            "Sección asignada por default (importer no linkeó); verificar manualmente antes de construir."
        )
    if iter_details.get("insufficient"):
        warnings.append(
            f"ρ_max ({layout.rho_long:.3f}) no cubre demandas; aumentar sección."
        )
    if axial_util > 1.0:
        warnings.append(f"φPn_max ({phi_pn_max:.1f} kN) < Pu ({pu_worst:.1f} kN).")
    if math.isfinite(bresler) and bresler > 1.0:
        warnings.append(f"Bresler ({bresler:.2f}) > 1.0.")
    if phi_vn < vu_worst:
        warnings.append(f"φVn ({phi_vn:.1f}) < Vu ({vu_worst:.1f}). Reforzar estribos.")

    return {
        "stack_id": stack.id,
        "ok": not warnings,
        "mode": "envelope",
        "xy": [round(stack.xy[0], 3), round(stack.xy[1], 3)],
        "z_bottom": round(stack.z_bottom, 3),
        "z_top": round(stack.z_top, 3),
        "total_height_m": round(stack.total_height_m, 3),
        "n_stories": stack.n_stories,
        "section_names": sorted(section_names),
        "geom": {
            "b_cm": round(b_cm, 1), "h_cm": round(h_cm, 1),
            "ag_cm2": round(b_cm * h_cm, 1),
        },
        "demands_worst": {
            "Pu_kN": round(pu_worst, 2),
            "Mux_kNm": round(mux_worst, 2),
            "Muy_kNm": round(muy_worst, 2),
            "Vu_kN": round(vu_worst, 2),
        },
        "elements": per_element_demands,
        "longitudinal": {
            "bar": layout.continuous_bar,
            "n": layout.continuous_count,
            "as_prov_cm2": round(as_prov, 2),
            "as_required_cm2": round(as_req, 2),
            "rho_prov": round(layout.rho_long, 4),
            "rho_min": 0.01, "rho_max": 0.04,
        },
        "capacity": {
            "phi_Pn_max_kN": round(phi_pn_max, 2),
            "phi_Mnx_kNm": round(phi_mnx, 2),
            "phi_Mny_kNm": round(phi_mny, 2),
            "axial_utilization": round(axial_util, 3),
            "bresler": round(bresler, 3) if math.isfinite(bresler) else None,
        },
        "shear": {
            "phi_Vc_kN": round(phi_vc, 2),
            "phi_Vn_kN": round(phi_vn, 2),
            "stirrup": {
                "bar": "#3",
                "s_conf_mm": layout.s_conf_mm,
                "s_gen_mm": layout.s_gen_mm,
                "lo_mm": layout.lo_mm,
            },
        },
        "layout": {
            "ld_compression_mm": layout.ld_compression_mm,
            "lap_class_B_mm": layout.lap_class_B_mm,
            "stirrup_bands": [asdict(b) for b in layout.stirrup_bands],
            "commercial_pieces": [asdict(p) for p in layout.commercial_pieces],
            "bars_positions": [asdict(b) for b in layout.bars],
            "weight_total_kg": layout.weight_total_kg,
            "weight_long_kg": layout.weight_long_kg,
            "weight_stirrup_kg": layout.weight_stirrup_kg,
        },
        "warnings": warnings,
    }


# ═══════════════════════════════════════════════════════════════════════════
# Dispatcher
# ═══════════════════════════════════════════════════════════════════════════

def _run_design(db: Session, design: ColumnDesign) -> dict:
    config = dict(design.config or {})
    elements: list[Element] = []
    for eid in design.element_ids:
        try:
            e = db.get(Element, UUID(str(eid)))
            if e is not None:
                elements.append(e)
        except (ValueError, TypeError):
            continue
    if not elements:
        return {"ok": False, "error": "Sin elementos válidos en el diseño"}

    use_forces = bool(config.get("use_forces", False))
    group_by_stack = bool(config.get("group_by_stack", True))
    xy_tol_m = float(config.get("xy_tol_m", 0.30))

    if not use_forces or not group_by_stack:
        # Modo tributaria legacy
        results = [_design_single_column(db, e, config) for e in elements]
        total_warnings = sum(len(r.get("warnings", [])) for r in results)
        total_ok = sum(1 for r in results if r.get("ok"))
        return {
            "ok": total_warnings == 0,
            "mode": "tributary",
            "config": config,
            "n_elements": len(elements),
            "n_elements_ok": total_ok,
            "total_warnings": total_warnings,
            "columns": results,
        }

    # Modo envolvente con stacks
    revision_id = elements[0].building_revision_id
    all_stacks = stack_columns(db, revision_id, xy_tol_m=xy_tol_m)
    # Filtrar a stacks que contengan al menos uno de los element_ids seleccionados
    selected_ids = {str(e.id) for e in elements}
    stacks_in_scope: list[ColumnStack] = []
    for st in all_stacks:
        in_scope = any(str(el.element_id) in selected_ids for el in st.elements)
        if in_scope:
            stacks_in_scope.append(st)

    if not stacks_in_scope:
        return {
            "ok": False,
            "mode": "envelope",
            "error": "No se identificaron stacks con los elementos seleccionados",
            "config": config,
        }

    stack_results = [_design_stack(db, revision_id, st, config) for st in stacks_in_scope]
    total_warnings = sum(len(r.get("warnings", [])) for r in stack_results)
    total_ok = sum(1 for r in stack_results if r.get("ok"))
    return {
        "ok": total_warnings == 0,
        "mode": "envelope",
        "config": config,
        "n_elements": len(elements),
        "n_stacks": len(stacks_in_scope),
        "n_stacks_ok": total_ok,
        "total_warnings": total_warnings,
        "stacks": stack_results,
    }


# ═══════════════════════════════════════════════════════════════════════════
# Celery entrypoint
# ═══════════════════════════════════════════════════════════════════════════

@app.task(name="civilcode_worker.tasks.design.run_column_design", bind=True)
def run_column_design(self: Task, design_id: str) -> dict:
    SessionLocal = _sync_session_factory()
    db: Session = SessionLocal()
    try:
        d_uuid = UUID(design_id)
        design = db.execute(select(ColumnDesign).where(ColumnDesign.id == d_uuid)).scalar_one_or_none()
        if design is None:
            raise RuntimeError(f"ColumnDesign {design_id} not found")

        design.status = "running"
        design.started_at = datetime.now(UTC)
        db.commit()

        summary = _run_design(db, design)

        design.status = "completed" if summary.get("ok") else "completed_with_warnings"
        design.completed_at = datetime.now(UTC)
        design.result_summary = summary
        design.log = None
        db.commit()
        # Devolver summary sin la data grande (stacks/columns puede ser pesado)
        light = {k: v for k, v in summary.items() if k not in ("stacks", "columns")}
        return {"status": design.status, **light}
    except Exception as exc:
        tb = traceback.format_exc()
        try:
            design = db.execute(
                select(ColumnDesign).where(ColumnDesign.id == UUID(design_id))
            ).scalar_one_or_none()
            if design is not None:
                design.status = "failed"
                design.completed_at = datetime.now(UTC)
                design.log = tb
                db.commit()
        except Exception:
            db.rollback()
        raise RuntimeError(f"{exc}\n{tb}") from exc
    finally:
        db.close()
