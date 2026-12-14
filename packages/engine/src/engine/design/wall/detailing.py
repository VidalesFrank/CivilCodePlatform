"""Detallado de muros: cuantías provistas, selección de malla y de estribos de EB, anclaje del
refuerzo horizontal dentro del núcleo del EB (C.21.9.6.4e) con `common.development`.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from ..common.calc import Calc
from ..common.development import ld_simplified, ldh
from ..common.materials import Materials
from ..common.rebar import Bar, bar, bars
from .boundary import HX_MAX_MM, ash_required, core_dims, eb_spacing_max
from .inputs import BoundaryElement, WebReinforcement

STEP_MM = 25.0  # separaciones constructivas en múltiplos de 25 mm
S_MIN_MESH_MM = 100.0
DEFAULT_MESH_BARS = ("#3", "#4", "#5")
DEFAULT_EDGE_BARS = ("#4", "#5", "#6", "#7", "#8")
DEFAULT_HOOP_BARS = ("#3", "#4")


def floor_step(x: float, step: float = STEP_MM) -> float:
    return math.floor(x / step + 1e-9) * step


def ceil_step(x: float, step: float = 50.0) -> float:
    return math.ceil(x / step - 1e-9) * step


def rho_l(web: WebReinforcement, tw_mm: float) -> float:
    return web.curtains * bar(web.vertical_bar).area_mm2 / (web.vertical_spacing_mm * tw_mm)


def rho_t(web: WebReinforcement, tw_mm: float) -> float:
    return web.curtains * bar(web.horizontal_bar).area_mm2 / (web.horizontal_spacing_mm * tw_mm)


def candidate_bars(allowed: tuple[str, ...] | None, preferred: tuple[str, ...]) -> tuple[Bar, ...]:
    pref = {bar(p) for p in preferred}
    if allowed is None:
        return tuple(sorted(pref))
    al = set(bars(allowed))
    sel = sorted(pref & al)
    return tuple(sel) if sel else tuple(sorted(al))[:3]


@dataclass(frozen=True)
class MeshChoice:
    bar: Bar
    spacing_mm: float
    rho: float


def select_mesh(rho_req: Callable[[Bar], float], tw_mm: float, curtains: int, s_max_mm: float,
                candidates: tuple[Bar, ...]) -> MeshChoice:
    """Menor cuantía provista ≥ requerida; empate → mayor separación. s múltiplo de 25 mm, ≥ 100 mm."""
    best: MeshChoice | None = None
    smax = floor_step(s_max_mm)
    for b in candidates:
        req = rho_req(b)
        s = min(floor_step(curtains * b.area_mm2 / (req * tw_mm)), smax)
        if s < S_MIN_MESH_MM:
            continue
        rho = curtains * b.area_mm2 / (s * tw_mm)
        ch = MeshChoice(b, s, rho)
        if best is None or (rho, -s) < (best.rho - 1e-12, -best.spacing_mm):
            best = ch
    if best is None:  # cuantía imposible con la malla: barra mayor a la separación mínima (fallará)
        b = candidates[-1]
        best = MeshChoice(b, S_MIN_MESH_MM, curtains * b.area_mm2 / (S_MIN_MESH_MM * tw_mm))
    return best


def edge_rho(be: BoundaryElement, tw_mm: float) -> float:
    return be.n_bars * bar(be.bar).area_mm2 / (tw_mm * be.length_mm)


def bar_pitch_mm(b: Bar, aggregate_max_mm: float) -> float:
    """Separación centro a centro de pares en el borde: db + libre (C.7.6.1), ≥ 100 mm."""
    return max(100.0, b.db_mm + max(25.0, b.db_mm, 4.0 / 3.0 * aggregate_max_mm))


@dataclass(frozen=True)
class HoopDesign:
    hoop_bar: str
    spacing_mm: float
    legs_across: int
    legs_along: int
    ash_long_req: Calc
    ash_thick_req: Calc
    s_max: Calc


def design_hoops(length_mm: float, tw_mm: float, cover_mm: float, db_long_mm: float, mat: Materials,
                 coef: float, candidates: tuple[Bar, ...], spacing_model: str = "C.21.6.4.3",
                 hx_max_mm: float = HX_MAX_MM) -> HoopDesign:
    """Elige estribo, separación máxima admisible del nivel y ramas para Ash (dos direcciones) y hx."""
    best: HoopDesign | None = None
    for hb in candidates:
        la = max(2, math.ceil((length_mm - cover_mm) / hx_max_mm - 1e-9) + 1)
        lb = max(2, math.ceil((tw_mm - 2 * cover_mm) / hx_max_mm - 1e-9) + 1)
        for _ in range(20):
            cd = core_dims(length_mm, tw_mm, cover_mm, la, lb)
            smax = eb_spacing_max(min(tw_mm, length_mm), db_long_mm, cd.hx_mm, spacing_model, hb.db_mm)
            s = max(floor_step(smax.value), STEP_MM)
            req_l = ash_required(coef, s, cd.bc_long_mm, mat.fc_MPa, mat.fyt)
            req_t = ash_required(coef, s, cd.bc_thick_mm, mat.fc_MPa, mat.fyt)
            ok_l = la * hb.area_mm2 >= req_l.value
            ok_t = lb * hb.area_mm2 >= req_t.value
            if ok_l and ok_t:
                h = HoopDesign(hb.label, s, la, lb, req_l, req_t, smax)
                if best is None or (la + lb) < (best.legs_across + best.legs_along):
                    best = h
                break
            la += 0 if ok_l else 1
            lb += 0 if ok_t else 1
    if best is None:
        raise ValueError("No fue posible confinar el EB con los estribos permitidos")
    return best


def horizontal_anchorage(horizontal: Bar, mat: Materials, available_mm: float) -> tuple[bool, Calc, Calc]:
    """C.21.9.6.4(e): el horizontal debe desarrollar fy dentro del núcleo confinado.

    Devuelve (requiere_gancho, ld recto, ldh con gancho estándar).
    """
    ld = ld_simplified(horizontal, mat, favorable=True)
    lh = ldh(horizontal, mat)
    return ld.value > available_mm, ld, lh
