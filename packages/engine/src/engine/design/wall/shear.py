"""Cortante en el plano y refuerzo distribuido mínimo de muros.

DES/DMO (C.21.9): Vn = Acv(αc·λ·√f'c + ρt·fy) con αc de hw/lw (C.21.9.4.1), hw/lw = mayor entre
el muro completo y el segmento (C.21.9.4.2), Vn ≤ 0.83√f'c·Acv por segmento y 0.66√f'c·ΣAcv
para pilas que comparten la fuerza lateral (C.21.9.4.4). φ = 0.60 si Vn < cortante asociado a
Mn (C.9.3.4a), si no 0.75 (C.9.3.2.3).
DMI (C.11.9): Vn = Vc + Vs con d = 0.8·lw, Vc = 0.17λ√f'c·h·d, Vs = ρt·fy·h·d, Vn ≤ 0.83√f'c·h·d.

hw es SIEMPRE la altura total del muro (corrige BUG-CC 2: CivilCode usaba la del piso).
Unidades: mm, MPa → kN.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..common.calc import Calc
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR, PHI_SHEAR_SEISMIC
from ..common.rebar import Bar
from ..types import Dissipation
from .inputs import WallDesignInput, WallSection
from .levels import LevelRules, as_rules


def aspect_ratio(inp: WallDesignInput, s: WallSection) -> Calc:
    """hw/lw con hw total; para segmentos, el mayor entre muro y segmento (C.21.9.4.2)."""
    r_wall = inp.hw_m * 1000.0 / s.lw_mm
    if s.segment_hw_m is not None:
        r_seg = s.segment_hw_m * 1000.0 / s.lw_mm
        val = max(r_wall, r_seg)
        return Calc(val, "-", "C.21.9.4.2",
                    f"hw/lw = max({inp.hw_m:.2f}/{s.lw_mm / 1000:.2f}, {s.segment_hw_m:.2f}/{s.lw_mm / 1000:.2f})")
    return Calc(r_wall, "-", "C.21.9.4.1", f"hw/lw = {inp.hw_m:.2f}/{s.lw_mm / 1000:.3f}")


def alpha_c(hw_lw: float) -> Calc:
    """C.21.9.4.1: αc = 0.25 si hw/lw ≤ 1.5; 0.17 si hw/lw ≥ 2.0; lineal entre ambos."""
    if hw_lw <= 1.5:
        val = 0.25
    elif hw_lw >= 2.0:
        val = 0.17
    else:
        val = 0.25 + (0.17 - 0.25) * (hw_lw - 1.5) / 0.5
    return Calc(val, "-", "C.21.9.4.1", f"αc(hw/lw = {hw_lw:.3f})")


@dataclass(frozen=True)
class ShearCapacity:
    Vc_kN: float
    Vs_kN: float
    Vn_raw_kN: float
    Vn_max_kN: float
    clause: str
    equation: str

    @property
    def Vn_kN(self) -> float:
        return min(self.Vn_raw_kN, self.Vn_max_kN)


Level = Dissipation | LevelRules


def shear_capacity(inp: WallDesignInput, s: WallSection, mat: Materials, rho_t: float,
                   dissipation: Level) -> ShearCapacity:
    lr = as_rules(dissipation)
    lam, sfc, fy = mat.lambda_, mat.sqrt_fc, mat.fy_MPa
    match lr.shear_model:
        case "C.11.9":  # DMI
            d = 0.8 * s.lw_mm  # C.11.9.4
            hd = s.tw_mm * d
            Vc = 0.17 * lam * sfc * hd / 1e3  # C.11.9.5
            Vs = rho_t * fy * hd / 1e3  # C.11.9.9.1 (Av/s2 = ρt·h)
            Vmax = 0.83 * sfc * hd / 1e3  # C.11.9.3
            eq = (f"d = 0.8·lw = {d:.0f} mm; Vc = 0.17·{lam:.2f}·{sfc:.3f}·{s.tw_mm:.0f}·{d:.0f} = {Vc:.1f} kN; "
                  f"Vs = ρt·fy·h·d = {rho_t:.5f}·{fy:.0f}·{s.tw_mm:.0f}·{d:.0f} = {Vs:.1f} kN; "
                  f"Vn ≤ 0.83√f'c·h·d = {Vmax:.1f} kN")
            return ShearCapacity(Vc, Vs, Vc + Vs, Vmax, lr.shear_clause, eq)
        case "C.21.9.4":  # DES y DMO
            ratio = aspect_ratio(inp, s).value
            ac = alpha_c(ratio).value
            Acv = s.Acv_mm2
            Vc = ac * lam * sfc * Acv / 1e3
            Vs = rho_t * fy * Acv / 1e3
            Vmax = 0.83 * sfc * Acv / 1e3
            eq = (f"hw/lw = {ratio:.3f} ⇒ αc = {ac:.3f}; Vn = Acv(αc·λ·√f'c + ρt·fy) = {Acv:.0f}·"
                  f"({ac:.3f}·{lam:.2f}·{sfc:.3f} + {rho_t:.5f}·{fy:.0f})/1e3 = {Vc + Vs:.1f} kN; "
                  f"Vn ≤ 0.83√f'c·Acv = {Vmax:.1f} kN")
            return ShearCapacity(Vc, Vs, Vc + Vs, Vmax, lr.shear_clause, eq)
    raise ValueError(lr.shear_model)


def phi_shear_wall(dissipation: Level, Vn_kN: float, V_at_Mn_kN: float | None) -> Calc:
    """C.9.3.4(a): φ = 0.60 si Vn < cortante correspondiente a Mn (según la matriz de niveles)."""
    lr = as_rules(dissipation)
    if not lr.phi_060:
        return Calc(PHI_SHEAR, "-", "C.9.3.2.3", f"{lr.level}: C.9.3.4(a) no aplica ⇒ φ = 0.75")
    if V_at_Mn_kN is not None and Vn_kN < V_at_Mn_kN:
        return Calc(PHI_SHEAR_SEISMIC, "-", lr.phi_clause,
                    f"{lr.level}: Vn = {Vn_kN:.0f} kN < V(Mn) = {V_at_Mn_kN:.0f} kN ⇒ φ = 0.60")
    txt = "sin combos sísmicos" if V_at_Mn_kN is None else f"Vn = {Vn_kN:.0f} kN ≥ V(Mn) = {V_at_Mn_kN:.0f} kN"
    return Calc(PHI_SHEAR, "-", "C.9.3.2.3", f"{lr.level}: {txt} ⇒ φ = 0.75")


# --------------------------------------------------------------------------- cuantías y detallado del alma


def rho_min_c14(vertical: Bar, horizontal: Bar, fy_MPa: float) -> tuple[float, float]:
    """C.14.3.2 / C.14.3.3: (ρl,min, ρt,min) para barras corrugadas."""
    small = fy_MPa >= 420.0
    rl = 0.0012 if (vertical.number <= 5 and small) else 0.0015
    rt = 0.0020 if (horizontal.number <= 5 and small) else 0.0025
    return rl, rt


@dataclass(frozen=True)
class RhoMin:
    rho_l: float
    rho_t: float
    clause: str
    equation: str


def rho_minimums(inp: WallDesignInput, s: WallSection, mat: Materials, Vu_kN: float, vertical: Bar,
                 horizontal: Bar, dissipation: Level, rho_t_provided: float) -> RhoMin:
    lr = as_rules(dissipation)
    rl14, rt14 = rho_min_c14(vertical, horizontal, mat.fy_MPa)
    match lr.rho_min_model:
        case "C.11.9.9":  # DMI
            cap = shear_capacity(inp, s, mat, 0.0, lr)
            half = 0.5 * PHI_SHEAR * cap.Vc_kN
            if Vu_kN <= half:
                return RhoMin(rl14, rt14, "C.11.9.8, C.14.3.2-3",
                              f"Vu = {Vu_kN:.0f} ≤ 0.5φVc = {half:.0f} kN ⇒ mínimos de C.14.3")
            r = aspect_ratio(inp, s).value
            rt = 0.0025
            rl = max(0.0025, 0.0025 + 0.5 * (2.5 - r) * (max(rho_t_provided, rt) - 0.0025))
            rl = min(rl, max(rho_t_provided, rt))  # no necesita exceder el ρt requerido
            return RhoMin(rl, rt, "C.11.9.9.2, C.11.9.9.4",
                          f"Vu = {Vu_kN:.0f} > 0.5φVc = {half:.0f} kN ⇒ ρt ≥ 0.0025; "
                          f"ρl ≥ 0.0025 + 0.5(2.5 − {r:.2f})(ρt − 0.0025) = {rl:.5f}")
        case "C.21.9.2.1":  # DES y DMO
            lim = 0.083 * mat.lambda_ * mat.sqrt_fc * s.Acv_mm2 / 1e3
            b = inp.building
            if lr.c14_rho_exception and b is not None and b.c21922:
                return RhoMin(rl14, rt14, f"{lr.c14_rho_exception_clause} → C.14.3.2-3",
                              f"{b.describe()} ⇒ se permiten las cuantías de C.14.3 "
                              f"(Vu = {Vu_kN:.0f} kN; 0.083λ√f'c·Acv = {lim:.0f} kN)")
            if Vu_kN <= lim:
                return RhoMin(rl14, rt14, f"{lr.rho_min_clause} → C.14.3.2-3",
                              f"Vu = {Vu_kN:.0f} ≤ 0.083λ√f'c·Acv = {lim:.0f} kN ⇒ mínimos de C.14.3")
            return RhoMin(0.0025, 0.0025, lr.rho_min_clause,
                          f"Vu = {Vu_kN:.0f} > 0.083λ√f'c·Acv = {lim:.0f} kN ⇒ ρl, ρt ≥ 0.0025")
    raise ValueError(lr.rho_min_model)


def curtains_required(s: WallSection, mat: Materials, Vu_kN: float, dissipation: Level) -> Calc:
    """C.21.9.2.3 (Vu > 0.17λ√f'c·Acv, DES/DMO según la matriz) y C.14.3.4 (tw > 250 mm, todos)."""
    lr = as_rules(dissipation)
    lim = 0.17 * mat.lambda_ * mat.sqrt_fc * s.Acv_mm2 / 1e3
    reasons = []
    if lr.curtains_by_shear and Vu_kN > lim:
        reasons.append(f"Vu = {Vu_kN:.0f} > 0.17λ√f'c·Acv = {lim:.0f} kN (C.21.9.2.3)")
    if s.tw_mm > 250.0:
        reasons.append(f"tw = {s.tw_mm:.0f} > 250 mm (C.14.3.4)")
    n = 2 if reasons else 1
    return Calc(n, "cortinas", lr.curtains_clause, "; ".join(reasons) or "no se exigen 2 cortinas")


def spacing_limits(s: WallSection, dissipation: Level) -> tuple[Calc, Calc]:
    """(s_vertical,max, s_horizontal,max) en mm."""
    lr = as_rules(dissipation)
    match lr.spacing_model:
        case "C.11.9.9":  # DMI
            sl = min(s.lw_mm / 3.0, 3.0 * s.tw_mm, 450.0)
            st = min(s.lw_mm / 5.0, 3.0 * s.tw_mm, 450.0)
            return (Calc(sl, "mm", "C.11.9.9.5, C.14.3.5", "s ≤ min(lw/3, 3h, 450)"),
                    Calc(st, "mm", "C.11.9.9.3, C.14.3.5", "s ≤ min(lw/5, 3h, 450)"))
        case "C.21.9.2.1":  # DES y DMO
            v = min(3.0 * s.tw_mm, 450.0)
            c = Calc(v, "mm", lr.spacing_clause, f"s ≤ min(3·tw = {3 * s.tw_mm:.0f}, 450)")
            return c, c
    raise ValueError(lr.spacing_model)
