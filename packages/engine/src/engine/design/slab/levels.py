"""Requisitos de losas macizas que dependen del nivel de disipación — matriz §12.2 de
docs/engineering/methodology/05_nervios_losas_escaleras.md (filas L1–L8).

Una rama explícita por nivel (regla 6 del contrato; prohibido "DES o no-DES"):

L1 diafragma: espesor ≥ 50 mm                  DES C.21.11.6 · DMO/DMI: no aplica (C.21.11 es DES)
L2 diafragma: ρ ≥ C.7.12 en cada dirección,    DES C.21.11.7.1 · DMO/DMI: solo C.7.12 / C.13.3.1
   s ≤ 450 mm
L3 losa-columna como parte del SRS             DES: NO permitido (Tabla A.3-3, verificar) ⇒ error
                                               DMO: C.21.3.6 (franja de columna, ancho c2+3h,
                                                    continuidad, Vug ≤ 0.4φVc)
                                               DMI: C.13 (sin requisitos de C.21)
L4 losa-columna NO parte del SRS               DES: C.21.13.6 (deriva vs. Vug/φVc) · DMO/DMI: no aplica
L5–L8 (no varían): flexión C.10/C.13, cortante C.11.2/C.11.11, h_min C.9.5, C.7.12.
"""

from __future__ import annotations

from ..common.checks import cd_check, min_check, ratio_check
from ..common.materials import Materials
from ..types import Check, DemandSet, Dissipation
from .inputs import FlatSlabColumn, StripBars
from .punching import PHI_PUNCH, CriticalSection, gamma_f, vc_two_way_MPa
from .strips import BarSpacing

DIAPHRAGM_MIN_MM = 50.0
DIAPHRAGM_S_MAX_MM = 450.0


def _level(level: Dissipation | str) -> Dissipation:
    return Dissipation(level)


def diaphragm_checks(level: Dissipation | str, h_mm: float, layers: dict[str, tuple[BarSpacing, float]],
                     rho_temp: float) -> list[Check]:
    """L1–L2. layers: dirección → (refuerzo mínimo continuo en esa dirección, h)."""
    lv = _level(level)
    if lv == Dissipation.DES:
        out = [min_check("slab.des.diaphragm.thickness", "C.21.11.6",
                         "Espesor mínimo de losa que actúa como diafragma (DES)", h_mm, DIAPHRAGM_MIN_MM,
                         unit="mm", equation=f"h = {h_mm:.0f} mm ≥ 50 mm")]
        for d, (lay, h) in layers.items():
            req = rho_temp * 1000.0 * h
            out.append(min_check(f"slab.des.diaphragm.rho.{d}", "C.21.11.7.1, C.7.12",
                                 f"Cuantía mínima de diafragma, dirección {d} (DES)", lay.area_per_m, req,
                                 unit="mm²/m", equation=f"As = {lay.area_per_m:.0f} ≥ {rho_temp:.4f}·1000·{h:.0f} = {req:.0f}"))
            out.append(ratio_check(f"slab.des.diaphragm.s.{d}", "C.21.11.7.1",
                                   f"Separación máxima de diafragma, dirección {d} (DES)", lay.s_mm,
                                   DIAPHRAGM_S_MAX_MM, unit="mm", equation=f"s = {lay.s_mm:.0f} ≤ 450 mm"))
        return out
    if lv == Dissipation.DMO:
        return []  # C.21.11 rige solo para DES; C.7.12 / C.13.3.1 ya se verifican para todos.
    return []  # DMI: ídem.


def flat_slab_sfrs_guard(level: Dissipation | str, col: FlatSlabColumn | None, has_beams: bool) -> None:
    """L3 (parte 1): DES no admite pórticos losa-columna como sistema de resistencia sísmica."""
    lv = _level(level)
    if col is None or has_beams or not col.part_of_sfrs:
        return
    if lv == Dissipation.DES:
        raise ValueError(
            "DES: los pórticos losa-columna no se permiten como sistema de resistencia sísmica "
            "(NSR-10 Tabla A.3-3, verificar). Diseñe la losa como NO parte del SRS (C.21.13.6)."
        )
    if lv == Dissipation.DMO:
        return
    return  # DMI: permitido, sin requisitos de C.21 para la losa


def seismic_support_moments(demands: DemandSet) -> dict[str, float]:
    """Momento de la franja de columna en el apoyo, incluido el sismo (kN·m, total de la franja):
    `Demand(seismic=True)` con M3 → dirección x, M2 → dirección y. Toma el mayor |M|."""
    out = {"x": 0.0, "y": 0.0}
    for dm in demands.demands:
        if dm.seismic:
            out["x"] = max(out["x"], abs(dm.M3))
            out["y"] = max(out["y"], abs(dm.M2))
    return out


def dmo_slab_column_checks(level: Dissipation | str, col: FlatSlabColumn, demands: DemandSet, h_mm: float,
                           strips: dict[str, tuple[StripBars, float, float, float]], cs: CriticalSection,
                           Vug_kN: float, mat: Materials, phi_mn_per_m) -> list[Check]:
    """L3 (parte 2): C.21.3.6 para pórticos losa-columna DMO.

    strips: dirección → (barras de la franja de columna, ancho de franja w_cs [m], d sup [mm],
    c2 [m] = dimensión de la columna perpendicular a la dirección).
    phi_mn_per_m(As_per_m, d) → φMn [kN·m/m].
    """
    lv = _level(level)
    if lv != Dissipation.DMO or not col.part_of_sfrs:
        return []
    if not any(dm.seismic for dm in demands.demands):
        raise ValueError(
            "DMO con losa-columna en el SRS: faltan los momentos de la franja de columna con sismo "
            "(Demand(seismic=True), M3 = dirección x, M2 = dirección y) — C.21.3.6.1"
        )
    Msc = seismic_support_moments(demands)
    out: list[Check] = []
    for d, (sb, w_cs, d_top, c2_m) in strips.items():
        tops = [t for t in (sb.top_start, sb.top_end) if t is not None]
        if not tops:
            raise ValueError(f"C.21.3.6: falta refuerzo superior de franja de columna en {d}")
        top = min(tops, key=lambda t: t.area_per_m)
        be = min(c2_m * 1e3 + 3.0 * h_mm, w_cs * 1e3)  # ancho efectivo c2 + 3h (mm)
        band_area = top.area_in(be) + (sb.band_top.area_in(be) if sb.band_top else 0.0)
        total = band_area + top.area_in(w_cs * 1e3 - be)
        # C.21.3.6.2: γf·Msc dentro de c2 + 3h
        b1 = cs.b1_mm if d == "x" else cs.b2_mm
        b2 = cs.b2_mm if d == "x" else cs.b1_mm
        gf = gamma_f(b1, b2)
        cap = phi_mn_per_m(band_area * 1000.0 / be, d_top) * be / 1000.0
        out.append(cd_check(f"slab.dmo.transfer.{d}", "C.21.3.6.2",
                            f"γf·Msc resistido dentro de c2 + 3h, dirección {d} (DMO)", cap, gf * Msc[d],
                            unit="kN·m", equation=f"φMn(c2+3h = {be:.0f} mm) = {cap:.2f} ≥ γf·Msc = {gf:.3f}·{Msc[d]:.2f}"))
        cap_cs = phi_mn_per_m(total * 1000.0 / (w_cs * 1e3), d_top) * w_cs
        out.append(cd_check(f"slab.dmo.column_strip.{d}", "C.21.3.6.1",
                            f"Franja de columna resiste Msc, dirección {d} (DMO)", cap_cs, Msc[d], unit="kN·m",
                            equation=f"φMn franja = {cap_cs:.2f} ≥ Msc = {Msc[d]:.2f}"))
        out.append(min_check(f"slab.dmo.half_in_band.{d}", "C.21.3.6.3",
                             f"≥ 1/2 del superior de la franja de columna dentro de c2 + 3h, {d} (DMO)",
                             band_area, 0.5 * total, unit="mm²",
                             equation=f"As(c2+3h) = {band_area:.0f} ≥ 0.5·{total:.0f}"))
        cont = sb.top_continuous.area_in(w_cs * 1e3) if sb.top_continuous else 0.0
        out.append(min_check(f"slab.dmo.top_continuous.{d}", "C.21.3.6.4",
                             f"≥ 1/4 del superior en apoyo continuo en todo el vano, {d} (DMO)", cont, 0.25 * total,
                             unit="mm²", equation=f"As,cont = {cont:.0f} ≥ 0.25·{total:.0f}"))
        bot = sb.bottom.area_in(w_cs * 1e3) if sb.bottom_continuous else 0.0
        out.append(min_check(f"slab.dmo.bottom_continuous.{d}", "C.21.3.6.5, C.21.3.6.6",
                             f"Inferior continuo ≥ 1/3 del superior en apoyo (y ≥ 1/2 del inferior), {d} (DMO)",
                             bot, total / 3.0, unit="mm²", equation=f"As,inf cont = {bot:.0f} ≥ {total:.0f}/3"))
    vc, eq = vc_two_way_MPa(cs, col.c1_m * 1e3, col.c2_m * 1e3, mat)
    cap = 0.4 * PHI_PUNCH * vc * cs.Ac / 1e3
    out.append(cd_check("slab.dmo.gravity_punching", "C.21.3.6.8 (verificar numeración NSR-10)",
                        "Cortante por gravedad ≤ 0.4·φVc en la conexión losa-columna (DMO)", cap, Vug_kN, unit="kN",
                        equation=f"0.4·φ·vc·b0·d = 0.4·0.75·{vc:.3f}·{cs.Ac:.0f}/1e3 = {cap:.1f} kN; Vug = {Vug_kN:.1f}"))
    return out


def des_drift_punching(level: Dissipation | str, col: FlatSlabColumn | None, has_beams: bool, cs: CriticalSection | None,
                       Vug_kN: float, mat: Materials) -> list[Check]:
    """L4: C.21.13.6 — conexión losa-columna de elementos que NO son parte del SRS en DES."""
    lv = _level(level)
    if col is None or has_beams or cs is None:
        return []
    if lv == Dissipation.DES:
        if col.part_of_sfrs:  # pragma: no cover - bloqueado por flat_slab_sfrs_guard
            return []
        if col.drift_ratio is None:
            raise ValueError("DES: falta la deriva de diseño del piso Δx/hsx de la columna (C.21.13.6)")
        vc, _ = vc_two_way_MPa(cs, col.c1_m * 1e3, col.c2_m * 1e3, mat)
        phiVc = PHI_PUNCH * vc * cs.Ac / 1e3
        lim = max(0.005, 0.035 - 0.05 * Vug_kN / phiVc)
        ok_reinf = col.shear_reinforcement
        c = ratio_check("slab.des.drift_punching", "C.21.13.6",
                        "Deriva admisible sin refuerzo de cortante en la conexión losa-columna (DES)",
                        col.drift_ratio, lim if not ok_reinf else max(lim, col.drift_ratio),
                        equation=f"Δx/hsx = {col.drift_ratio:.4f} ≤ max(0.005, 0.035 − 0.05·{Vug_kN:.1f}/{phiVc:.1f}) = {lim:.4f}",
                        note=("Refuerzo de cortante declarado (vs ≥ 0.29√f'c·b0·d, hasta 4h de la cara)"
                              if ok_reinf else "Si no cumple: refuerzo de cortante vs ≥ 0.29λ√f'c, ≥ 4h desde la cara"))
        return [c]
    if lv == Dissipation.DMO:
        return []  # C.21.13 solo para DES
    return []  # DMI
