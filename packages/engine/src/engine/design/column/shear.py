"""Cortante en columnas — NSR-10 C.11, C.21.6.5 (DES), C.21.3.3 (DMO), C.9.3.4.

Ejes: "2" = fuerza V2 a lo largo de y (eje local 2); bw = t2, d sobre t3; ramas legs_y.
      "3" = fuerza V3 a lo largo de x; bw = t3, d sobre t2; ramas legs_x.
      "r" = sección circular: Vu = √(V2² + V3²), bw = D, d = 0.8·D (C.11.2.3), Av = 2·Ab.

Verificaciones:
- col.shear.{ax}: cortante del análisis por combinación con Vc incluyendo la carga axial
  (C.11.2.1.2 compresión / C.11.2.2.3 tracción, con Ag — corrige A2/A2b/A2c de ARCO), con la
  separación fuera de lo (la más desfavorable a lo largo de la altura).
- col.shear.vs_max.{ax}: Vs requerido ≤ 0.66·√f'c·bw·d (C.11.4.7.9).
- col.shear.capacity_lo/mid.{ax}: cortante de diseño sísmico.
    DES (C.21.6.5.1): Ve = (Mpr,sup + Mpr,inf)/ln con Mpr de la COLUMNA (fs = 1.25fy, φ = 1,
      máximo en el rango de Pu de las combinaciones), limitado por los Mpr de las vigas del
      nudo si se entregan; Ve ≥ Vu del análisis. En lo, Vc = 0 si Ve sísmico ≥ ½ del total y
      Pu < Ag·f'c/20 (C.21.6.5.2).
    DMO (C.21.3.3): φVn ≥ menor de (a) (Mn,sup + Mn,inf)/ln y (b) el cortante máximo de las
      combinaciones con E tomado como 2.0·E (C.21.3.3(b)), entregado por el usuario.
    DMI: cortante del análisis; además, por C.21.2.3, en cada eje con ln ≤ 5·c1 (c1 = dimensión de
      la columna en la dirección de la luz para la que se determinan los momentos: dim_y para V2,
      dim_x para V3, D en circulares) el cortante de diseño de C.21.3.3 como en DMO.
- φ = 0.60 (C.9.3.4(a)) cuando Vn < cortante asociado a Mn ((Mn,sup + Mn,inf)/ln, fy, φ = 1),
  en combinaciones sísmicas de estructuras DES y DMO (C.9.3.4 rige ambas); DMI no.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..common.checks import cd_check, ratio_check
from ..common.interaction import PMCurve, Section, pm_curve
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR, PHI_SHEAR_SEISMIC
from ..common.shear import s_max_shear, vc_with_axial, vs_max
from ..types import Check, Demand, TraceStep
from .inputs import ColumnGeometry, ColumnInput, LongitudinalBars, Shape, TransverseBars
from .levels import Level, rules


@dataclass(frozen=True)
class ShearSection:
    axis: str
    bw_mm: float
    d_mm: float
    legs: int
    Av_mm2: float


def shear_sections(geom: ColumnGeometry, lb: LongitudinalBars, tb: TransverseBars,
                   clear_cover_mm: float) -> tuple[ShearSection, ...]:
    tie = tb.tie
    if geom.shape == Shape.CIRC:
        return (ShearSection("r", geom.D_mm, 0.8 * geom.D_mm, 2, 2 * tie.area_mm2),)
    off = clear_cover_mm + tie.db_mm + lb.db_max_mm / 2.0
    return (
        ShearSection("2", geom.dim_x, geom.dim_y - off, tb.legs_y, tb.legs_y * tie.area_mm2),
        ShearSection("3", geom.dim_y, geom.dim_x - off, tb.legs_x, tb.legs_x * tie.area_mm2),
    )


def vu_of(d: Demand, axis: str) -> float:
    if axis == "2":
        return abs(d.V2)
    if axis == "3":
        return abs(d.V3)
    return math.hypot(d.V2, d.V3)


# --------------------------------------------------------------------- momentos nominales/probables

_ANGLES = {"2": (90.0, 270.0), "3": (0.0, 180.0), "r": (90.0,)}


def _component(curve: PMCurve, axis: str, i: int) -> float:
    p = curve.points[i]
    if axis == "2":
        return abs(p.Mx_kNm)
    if axis == "3":
        return abs(p.My_kNm)
    return math.hypot(p.Mx_kNm, p.My_kNm)


def _nominal_at(curve: PMCurve, axis: str, P: float) -> float | None:
    pts = curve.points
    best: float | None = None
    for i in range(len(pts) - 1):
        p, q = pts[i].Pn_kN, pts[i + 1].Pn_kN
        lo, hi = min(p, q), max(p, q)
        if lo - 1e-9 <= P <= hi + 1e-9:
            r = 0.0 if abs(q - p) < 1e-12 else (P - p) / (q - p)
            m = _component(curve, axis, i) + r * (_component(curve, axis, i + 1) - _component(curve, axis, i))
            best = m if best is None else max(best, m)
    return best


def nominal_moment(sec: Section, mat: Materials, axis: str, P_lo: float, P_hi: float,
                   fy_factor: float = 1.0, *, lowest: bool = False) -> float:
    """Máximo Mn (φ = 1) en el rango de carga axial [P_lo, P_hi] (kN), con fs = fy_factor·fy.

    fy_factor = 1.25 ⇒ Mpr (C.21.6.5.1). Se evalúa en los extremos del rango y en los vértices
    de la curva nominal dentro de él (el máximo de una poligonal está en un vértice).
    lowest=True devuelve el MÍNIMO en el rango (columna fuerte – viga débil, C.21.6.2.2).
    """
    m = replace(mat, fy_MPa=mat.fy_MPa * fy_factor)
    vals: list[float] = []
    for ang in _ANGLES[axis]:
        c = pm_curve(sec, m, ang, n=80)
        Ps = [P_lo, P_hi] + [p.Pn_kN for p in c.points if P_lo <= p.Pn_kN <= P_hi]
        for P in Ps:
            v = _nominal_at(c, axis, P)
            if v is not None:
                vals.append(v)
    if not vals:
        return 0.0
    return min(vals) if lowest else max(vals)


@dataclass(frozen=True)
class CapacityShear:
    axis: str
    applies: bool
    M_col_kNm: float  # Mpr (DES) o Mn (DMO) de la columna
    M_top_kNm: float
    M_bot_kNm: float
    V_moments_kN: float  # (Msup + Minf)/ln
    Vu_max_kN: float
    Ve_kN: float  # demanda de diseño por capacidad
    V_Mn_kN: float  # cortante asociado a Mn (regla φ = 0.60)
    vc_zero_lo: bool
    Nu_kN: float  # carga axial para Vc (mínima de las combinaciones sísmicas)
    clause: str
    equation: str


def capacity_shear(inp: ColumnInput, sec: Section, axis: str, demands: Sequence[Demand],
                   dissipation: Level) -> CapacityShear:
    geom, mat = inp.geometry, inp.materials
    ln_m = geom.clear_height_mm / 1e3
    seis = [d for d in demands if d.seismic] or list(demands)
    P_lo = min(d.P for d in seis)
    P_hi = max(d.P for d in seis)
    Vu_max = max((vu_of(d, axis) for d in seis), default=0.0)
    Mn = nominal_moment(sec, mat, axis, P_lo, P_hi, 1.0)
    V_Mn = 2.0 * Mn / ln_m
    R = rules(dissipation)
    if R.capacity == "mpr":
        Mpr = nominal_moment(sec, mat, axis, P_lo, P_hi, 1.25)
        beams = inp.beams_m3 if axis == "2" else inp.beams_m2 if axis == "3" else None
        top = min(Mpr, beams.top_kNm) if beams else Mpr
        bot = min(Mpr, beams.bottom_kNm) if beams else Mpr
        Vm = (top + bot) / ln_m
        Ve = max(Vm, Vu_max)
        Ag_fc_20 = geom.Ag_mm2 * mat.fc_MPa / 20.0 / 1e3
        vc0 = R.vc_zero_in_lo and Vm >= 0.5 * Ve and P_lo < Ag_fc_20
        eq = (f"Mpr(1.25fy, φ=1, Pu∈[{P_lo:.0f}, {P_hi:.0f}] kN) = {Mpr:.1f} kN·m; "
              f"Ve = ({top:.1f} + {bot:.1f})/{ln_m:.3f} = {Vm:.1f} kN; Vu,max = {Vu_max:.1f} kN ⇒ Ve = {Ve:.1f} kN; "
              f"Vc = 0 en lo: {'sí' if vc0 else 'no'} (Pu,min = {P_lo:.0f} vs Ag·f'c/20 = {Ag_fc_20:.0f} kN)")
        return CapacityShear(axis, True, Mpr, top, bot, Vm, Vu_max, Ve, V_Mn, vc0, P_lo,
                             R.capacity_clause, eq)
    short = ""
    if R.capacity == "short_mn_or_amplified_e" and R.short_column_ratio is not None:
        c1 = c1_mm(geom, axis)
        if geom.clear_height_mm > R.short_column_ratio * c1:
            return CapacityShear(axis, False, Mn, Mn, Mn, V_Mn, Vu_max, 0.0, V_Mn, False, P_lo, "", "")
        short = (f"ln = {geom.clear_height_mm:.0f} ≤ {R.short_column_ratio:g}·c1 = "
                 f"{R.short_column_ratio * c1:.0f} mm (C.21.2.3) ⇒ C.21.3.3: ")
    if R.capacity in ("mn_or_amplified_e", "short_mn_or_amplified_e"):
        vb = inp.shear_amplified_e_v2_kN if axis in ("2", "r") else inp.shear_amplified_e_v3_kN
        if axis == "r" and inp.shear_amplified_e_v3_kN is not None and vb is not None:
            vb = max(vb, inp.shear_amplified_e_v3_kN)
        Ve = min(V_Mn, vb) if vb is not None else V_Mn
        eq = (f"{short}Mn(fy, φ=1, Pu∈[{P_lo:.0f}, {P_hi:.0f}] kN) = {Mn:.1f} kN·m; (a) 2·Mn/ln = {V_Mn:.1f} kN; "
              f"(b) combinaciones con 2.0·E = {'—' if vb is None else f'{vb:.1f}'} kN ⇒ Ve = {Ve:.1f} kN")
        return CapacityShear(axis, True, Mn, Mn, Mn, V_Mn, Vu_max, Ve, V_Mn, False, P_lo, R.capacity_clause, eq)
    return CapacityShear(axis, False, Mn, Mn, Mn, V_Mn, Vu_max, 0.0, V_Mn, False, P_lo, "", "")


def c1_mm(geom: ColumnGeometry, axis: str) -> float:
    """c1 (C.2): dimensión de la columna en la dirección de la luz para la que se determinan los
    momentos. V2 (eje "2", fuerza en y, momento M3) ⇒ dim_y; V3 ⇒ dim_x; circular ⇒ D."""
    if axis == "2":
        return geom.dim_y
    if axis == "3":
        return geom.dim_x
    return geom.D_mm


# --------------------------------------------------------------------- resistencias


def vs_kN(Av_mm2: float, s_mm: float, d_mm: float, fyt: float) -> float:
    return Av_mm2 * fyt * d_mm / s_mm / 1e3


def phi_for(Vn_kN: float, cap: CapacityShear, seismic: bool, dissipation: Level,
            company: dict[str, object]) -> float:
    """C.9.3.4(a): 0.60 si Vn < cortante asociado a Mn (estructuras con capacidad sísmica)."""
    rule = rules(dissipation).phi_060
    applies = rule == "yes"
    if seismic and applies and Vn_kN < cap.V_Mn_kN:
        return PHI_SHEAR_SEISMIC
    return PHI_SHEAR


@dataclass(frozen=True)
class ShearOutcome:
    checks: tuple[Check, ...]
    trace: tuple[TraceStep, ...]
    caps: tuple[CapacityShear, ...]


def shear_checks(inp: ColumnInput, sec: Section, lb: LongitudinalBars, tb: TransverseBars,
                 demands: Sequence[Demand], dissipation: Level, clear_cover_mm: float,
                 umbral: float, company: dict[str, object]) -> ShearOutcome:
    geom, mat = inp.geometry, inp.materials
    fyt = mat.fyt
    Ag = geom.Ag_mm2
    checks: list[Check] = []
    trace: list[TraceStep] = []
    caps: list[CapacityShear] = []
    for ss in shear_sections(geom, lb, tb, clear_cover_mm):
        ax = ss.axis
        vsmax = vs_max(ss.bw_mm, ss.d_mm, mat).value
        cap = capacity_shear(inp, sec, ax, demands, dissipation)
        caps.append(cap)
        Vs_mid = min(vs_kN(ss.Av_mm2, tb.s_mid_mm, ss.d_mm, fyt), vsmax)
        Vs_lo = min(vs_kN(ss.Av_mm2, tb.s_lo_mm, ss.d_mm, fyt), vsmax)

        # (1) cortante del análisis, por combinación, con s fuera de lo
        worst: tuple[float, Demand, float, float, float] | None = None
        vs_req_max = 0.0
        for d in demands:
            Vu = vu_of(d, ax)
            Vc = vc_with_axial(ss.bw_mm, ss.d_mm, Ag, d.P, mat).value
            phi = phi_for(Vc + Vs_mid, cap, d.seismic, dissipation, company)
            vs_req_max = max(vs_req_max, Vu / phi - Vc)
            cdv = math.inf if Vu < 1e-9 else phi * (Vc + Vs_mid) / Vu
            if worst is None or cdv < worst[0]:
                worst = (cdv, d, Vc, phi, Vu)
        if worst is not None:
            _, d, Vc, phi, Vu = worst
            checks.append(cd_check(
                f"col.shear.{ax}", "C.11.1.1, C.11.2.1.2, C.11.4.7.2",
                f"Cortante del análisis (eje {ax}) con Vc incluyendo carga axial",
                phi * (Vc + Vs_mid), Vu, umbral=umbral, unit="kN", combo=d.combo,
                equation=(f"Nu = {d.P:.0f} kN ⇒ Vc = {Vc:.1f} kN; Vs = Av·fyt·d/s = {ss.Av_mm2:.0f}·{fyt:.0f}·"
                          f"{ss.d_mm:.0f}/{tb.s_mid_mm:.0f} = {Vs_mid:.1f} kN; φ = {phi:.2f}; "
                          f"φVn = {phi * (Vc + Vs_mid):.1f} kN; Vu = {Vu:.1f} kN"),
            ))

        # (2) capacidad: Ve en lo (Vc puede ser 0) y fuera de lo
        if cap.applies:
            Vc_n = vc_with_axial(ss.bw_mm, ss.d_mm, Ag, cap.Nu_kN, mat).value
            for zone, s, Vs, Vc in (
                ("lo", tb.s_lo_mm, Vs_lo, 0.0 if cap.vc_zero_lo else Vc_n),
                ("mid", tb.s_mid_mm, Vs_mid, Vc_n),
            ):
                phi = phi_for(Vc + Vs, cap, True, dissipation, company)
                vs_req_max = max(vs_req_max, cap.Ve_kN / phi - Vc)
                checks.append(cd_check(
                    f"col.shear.capacity_{zone}.{ax}", cap.clause + ", C.9.3.4",
                    f"Cortante por capacidad (eje {ax}, {'dentro de lo' if zone == 'lo' else 'fuera de lo'})",
                    phi * (Vc + Vs), cap.Ve_kN, umbral=umbral, unit="kN",
                    equation=(f"{cap.equation}. s = {s:.0f} mm: Vc = {Vc:.1f} kN, Vs = {Vs:.1f} kN, φ = {phi:.2f} "
                              f"(V@Mn = {cap.V_Mn_kN:.1f} kN) ⇒ φVn = {phi * (Vc + Vs):.1f} kN"),
                ))
            trace.append(TraceStep(f"Cortante de diseño sísmico eje {ax}", cap.clause, cap.equation,
                                   f"Ve = {cap.Ve_kN:.1f} kN"))

        # (3) límites de Vs y de separación por cortante
        checks.append(cd_check(
            f"col.shear.vs_max.{ax}", "C.11.4.7.9", f"Vs requerido ≤ 0.66√f'c·bw·d (eje {ax})",
            vsmax, max(vs_req_max, 0.0), umbral=1.0, unit="kN",
            equation=f"Vs,max = 0.66·{mat.sqrt_fc:.3f}·{ss.bw_mm:.0f}·{ss.d_mm:.0f} = {vsmax:.1f} kN; "
                     f"Vs,req = {max(vs_req_max, 0.0):.1f} kN",
        ))
        smax = s_max_shear(ss.d_mm, max(vs_req_max, 0.0), ss.bw_mm, mat)
        checks.append(ratio_check(
            f"col.shear.s_max.{ax}", smax.clause, f"Separación fuera de lo ≤ límite por cortante (eje {ax})",
            tb.s_mid_mm / smax.value, 1.0, equation=f"s = {tb.s_mid_mm:.0f} mm; {smax.equation} = {smax.value:.0f} mm",
        ))
    return ShearOutcome(tuple(checks), tuple(trace), tuple(caps))


def s_for_shear(V_kN: float, phi: float, Vc_kN: float, Av_mm2: float, d_mm: float, fyt: float) -> float:
    """Separación máxima para que φ(Vc + Vs) ≥ V (inf si no se requiere Vs)."""
    vs_req = V_kN / phi - Vc_kN
    if vs_req <= 1e-9:
        return math.inf
    return Av_mm2 * fyt * d_mm / (vs_req * 1e3)
