"""Verificaciones del muro de contención (por metro).

Estabilidad (servicio, H.6 — FS comparados EXACTAMENTE con el mínimo, nunca con el umbral C/D):
  RW-OVT-S/E  volcamiento      RW-SLD-S/E  deslizamiento     RW-ECC-S/E  excentricidad
  RW-BRG-S/E  presión de contacto ≤ q_adm (C/D con límite 1.0)
Estructura (mayoradas, B.2.4.2; C.10, C.11, C.12, C.14.3, C.7.12):
  RW-ULT-BASE reacción del suelo con cargas mayoradas (la base no puede volcarse)
  RW-STEM-M/V, RW-HEEL-M/V, RW-TOE-M/V, RW-KEY-M/V   flexión y cortante sin estribos
  RW-STEM-CUT, RW-STEM-CUT-V, RW-STEM-CUT-LD          corte de la mitad de las barras del vástago
  RW-STEM-VMIN, RW-STEM-VFRONT, RW-STEM-HMIN           mínimos de muros C.14.3
  RW-BASE-ASMIN (C.10.5.4), RW-TEMP (C.7.12), RW-SMAX-*, RW-SMIN-*, RW-CRACK-*
  RW-LDH (barras del vástago con gancho en la base), RW-LD-HEEL, RW-LD-TOE (desarrollo en voladizos)
"""

from __future__ import annotations

from dataclasses import dataclass

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import Exposure, Member, min_clear_cover_mm, min_clear_spacing_mm
from ..common.development import ld_simplified, ldh
from ..common.flexure import phi_mn_rect, rho_temperature
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR
from ..common.rebar import bar
from ..common.shear import vc_simple
from ..types import Check
from .analysis import (
    StabilityCase,
    UltimateState,
    WallModel,
    heel_demand,
    key_demand,
    stem_demand,
    toe_demand,
)
from .inputs import BarSpacing, ElementDemand, RetainingWallReinforcement

B1000 = 1000.0  # ancho de cálculo (mm)
COVER_EARTH = 75.0  # C.7.7.1(a): vaciado contra el suelo


# --------------------------------------------------------------------------- recubrimientos y d


def cover_exposed(bs: BarSpacing, override: float | None) -> float:
    c = min_clear_cover_mm(Exposure.EXPOSED, Member.SLAB_WALL_JOIST, bar(bs.bar))
    return max(c, override or 0.0)


@dataclass(frozen=True)
class Depths:
    stem: float  # d en la base del vástago (mm)
    heel: float
    toe: float
    key: float
    cover_stem: float
    cover_top: float


def depths(m: WallModel, r: RetainingWallReinforcement, override: float | None) -> Depths:
    g = m.g
    cs = cover_exposed(r.stem_back, override)
    ct = cover_exposed(r.heel_top, override)
    d_stem = g.t_stem_base_m * 1e3 - cs - bar(r.stem_back.bar).db_mm / 2.0
    d_heel = g.t_base_m * 1e3 - ct - bar(r.heel_top.bar).db_mm / 2.0
    d_toe = g.t_base_m * 1e3 - COVER_EARTH - bar(r.toe_bottom.bar).db_mm / 2.0
    d_key = (g.key_width_m * 1e3 - COVER_EARTH - bar(r.key.bar).db_mm / 2.0) if (g.has_key and r.key) else 0.0
    return Depths(d_stem, d_heel, d_toe, d_key, cs, ct)


def stem_d_at(m: WallModel, r: RetainingWallReinforcement, dp: Depths, z: float) -> float:
    g = m.g
    tz = g.t_top_m + (g.t_stem_base_m - g.t_top_m) * z / g.H_stem_m
    return tz * 1e3 - dp.cover_stem - bar(r.stem_back.bar).db_mm / 2.0


# --------------------------------------------------------------------------- estabilidad


def stability_checks(m: WallModel, cases: list[StabilityCase]) -> tuple[list[Check], list[str]]:
    lim = m.inp.limits
    f = m.inp.foundation
    B = m.g.B_m
    out: list[Check] = []
    warns: list[str] = []
    for sc in cases:
        tag = "E" if sc.seismic else "S"
        fs_ov = lim.overturning_seismic if sc.seismic else lim.overturning_static
        fs_sl = lim.sliding_seismic if sc.seismic else lim.sliding_static
        div = lim.ecc_divisor_seismic if sc.seismic else lim.ecc_divisor_static
        out.append(cd_check(
            f"RW-OVT-{tag}", lim.clause, f"Volcamiento ({sc.name})", sc.MR_kNm, sc.MO_kNm, umbral=fs_ov,
            unit="-", combo=sc.name,
            equation=f"FS = ΣMR/ΣMO = {sc.MR_kNm:.2f}/{sc.MO_kNm:.2f} = {sc.MR_kNm / max(sc.MO_kNm, 1e-9):.3f} "
                     f"≥ {fs_ov:.2f} (comparación exacta, sin umbral C/D)"))
        Ep, hp = m.passive()
        res = max(sc.N_kN, 0.0) * m.mu + f.adhesion_kPa * B + Ep
        out.append(cd_check(
            f"RW-SLD-{tag}", lim.clause, f"Deslizamiento ({sc.name})", res, sc.H_kN, umbral=fs_sl, unit="-",
            combo=sc.name,
            equation=f"FS = (μ·N + ca·B + f·Ep)/ΣH = ({m.mu:.4f}·{sc.N_kN:.2f} + {f.adhesion_kPa:.1f}·{B:.2f} + "
                     f"{Ep:.2f})/{sc.H_kN:.2f} = {res / max(sc.H_kN, 1e-9):.3f} ≥ {fs_sl:.2f}; "
                     f"Ep: Rankine, hp = {hp:.2f} m, fracción {f.passive_fraction}"))
        e_lim = B / div
        out.append(ratio_check(
            f"RW-ECC-{tag}", lim.clause, f"Excentricidad ({sc.name})", abs(sc.e_m), e_lim, unit="m", combo=sc.name,
            equation=f"|e| = {abs(sc.e_m):.4f} m ≤ B/{div:.0f} = {e_lim:.4f} m"))
        q_adm = f.q_adm_static_kPa
        if sc.seismic:
            if f.q_adm_seismic_kPa is not None:
                q_adm = f.q_adm_seismic_kPa
            else:
                warns.append("Sin q_adm sísmica: el caso sísmico se compara con la q_adm estática (conservador).")
        q = sc.q_max_kPa - (f.gamma_kN_m3 * f.Df_front_m if f.q_adm_is_net else 0.0)
        dist = "trapezoidal" if sc.contact_m >= B - 1e-9 else f"triangular (contacto {sc.contact_m:.3f} m)"
        out.append(min_check(
            f"RW-BRG-{tag}", "H.4", f"Presión de contacto ({sc.name})", q_adm, q, unit="kPa",
            equation=f"q_max = {q:.2f} kPa ({dist}{', neta' if f.q_adm_is_net else ''}) ≤ q_adm = {q_adm:.1f} kPa"))
    return out, warns


# --------------------------------------------------------------------------- secciones


def flex_check(cid: str, desc: str, Mu: float, As: float, d: float, mat: Materials, combo: str, umbral: float,
               clause: str = "C.10.2, C.10.3, C.9.3.2") -> Check:
    cap = phi_mn_rect(As, B1000, d, mat)
    return cd_check(cid, clause, desc, cap.value, Mu, umbral=umbral, unit="kN·m/m", combo=combo,
                    equation=f"Mu = {abs(Mu):.2f} kN·m/m; As = {As:.0f} mm²/m, d = {d:.0f} mm: {cap.equation} = "
                             f"{cap.value:.2f} kN·m/m")


def shear_check_slab(cid: str, desc: str, Vu: float, d: float, mat: Materials, combo: str, umbral: float,
                     where: str, phi: float = PHI_SHEAR) -> Check:
    """φ = 0.75 en los tres niveles (matriz R4: el muro no es parte del sistema sísmico)."""
    vc = vc_simple(B1000, d, mat)
    cap = phi * vc.value
    return cd_check(cid, "C.11.2.1.1, C.11.1.3, C.9.3.2.3", desc, cap, Vu, umbral=umbral, unit="kN/m", combo=combo,
                    equation=f"Vu = {abs(Vu):.2f} kN/m ({where}); φVc = {phi}·{vc.equation} = {cap:.2f} kN/m "
                             "(sin estribos)")


def rho_wall(bs: BarSpacing, mat: Materials, vertical: bool) -> tuple[float, str]:
    small = bar(bs.bar).number <= 5 and mat.fy_MPa >= 420
    if vertical:
        return (0.0012 if small else 0.0015), "C.14.3.2"
    return (0.0020 if small else 0.0025), "C.14.3.3"


def spacing_checks(name: str, bs: BarSpacing, s_max: float, clause: str, agg: float) -> list[Check]:
    b = bar(bs.bar)
    clear = bs.s_mm - b.db_mm
    smin = min_clear_spacing_mm(b, agg)
    return [
        ratio_check(f"RW-SMAX-{name}", clause, f"Separación máxima {name}", bs.s_mm, s_max, unit="mm",
                    equation=f"s = {bs.s_mm:.0f} ≤ {s_max:.0f} mm"),
        min_check(f"RW-SMIN-{name}", "C.7.6.1", f"Separación libre mínima {name}", clear, smin, unit="mm",
                  equation=f"s libre = {clear:.0f} ≥ {smin:.0f} mm"),
    ]


def crack_check(name: str, bs: BarSpacing, cover: float, mat: Materials) -> Check:
    fs = 2.0 / 3.0 * mat.fy_MPa
    smax = min(380.0 * 280.0 / fs - 2.5 * cover, 300.0 * 280.0 / fs)
    return ratio_check(f"RW-CRACK-{name}", "C.10.6.4", f"Control de fisuración {name}", bs.s_mm, smax, unit="mm",
                       equation=f"s ≤ 380·(280/fs) − 2.5cc = 380·(280/{fs:.0f}) − 2.5·{cover:.0f} ≤ "
                                f"300·(280/fs) ⇒ {smax:.0f} mm")


def _env(vals: list[tuple[float, str]]) -> tuple[float, str]:
    """Máximo absoluto conservando el signo."""
    if not vals:
        return 0.0, ""
    v, c = max(vals, key=lambda t: abs(t[0]))
    return v, c


@dataclass(frozen=True)
class Envelopes:
    stem_M: tuple[float, str]
    stem_V: tuple[float, str]
    heel_M: tuple[float, str]
    heel_V: tuple[float, str]
    toe_M: tuple[float, str]
    toe_V: tuple[float, str]
    key_M: float
    key_V: float


def envelopes(m: WallModel, states: list[UltimateState], d_stem_m: float, d_toe_m: float) -> Envelopes:
    Hs = m.g.H_stem_m
    sm = [(stem_demand(m, st.combo, Hs)[0], st.combo.name) for st in states]
    sv = [(stem_demand(m, st.combo, max(Hs - d_stem_m, 0.0))[1], st.combo.name) for st in states]
    hm, hv, tm, tv = [], [], [], []
    for st in states:
        M, V = heel_demand(m, st)
        hm.append((M, st.combo.name))
        hv.append((V, st.combo.name))
        M, V = toe_demand(m, st, d_toe_m)
        tm.append((M, st.combo.name))
        tv.append((V, st.combo.name))
    km, kv = key_demand(m)
    return Envelopes(_env(sm), _env(sv), _env(hm), _env(hv), _env(tm), _env(tv), km, kv)


def element_demands(env: Envelopes, has_key: bool) -> list[ElementDemand]:
    out = [
        ElementDemand("vástago", abs(env.stem_M[0]), abs(env.stem_V[0]), env.stem_M[1], "suelo (trasera)"),
        ElementDemand("talón", abs(env.heel_M[0]), abs(env.heel_V[0]), env.heel_M[1],
                      "superior" if env.heel_M[0] >= 0 else "inferior"),
        ElementDemand("puntera", abs(env.toe_M[0]), abs(env.toe_V[0]), env.toe_M[1],
                      "inferior" if env.toe_M[0] >= 0 else "superior"),
    ]
    if has_key:
        out.append(ElementDemand("llave", env.key_M, env.key_V, "1.6·Ep movilizado", "trasera (hacia el talón)"))
    return out


def structural_checks(m: WallModel, r: RetainingWallReinforcement, states: list[UltimateState], umbral: float,
                      override_cover: float | None, agg: float) -> tuple[list[Check], Envelopes, Depths]:
    g, mat = m.g, m.inp.materials
    dp = depths(m, r, override_cover)
    out: list[Check] = []
    for st in states:
        if not st.bp.stable:
            out.append(Check("RW-ULT-BASE", "B.2.4.2", "Reacción del suelo con cargas mayoradas", "cd", 0.0, 1.0,
                             False, governing_combo=st.combo.name,
                             equation=f"N = {st.bp.N:.1f} kN/m, e = {st.bp.e:.3f} m ≥ B/2: la base se levanta"))
    env = envelopes(m, states, dp.stem / 1e3, dp.toe / 1e3)

    # ---------------- vástago (tracción en la cara del suelo)
    Mu, c = env.stem_M
    out.append(flex_check("RW-STEM-M", "Flexión del vástago en la base (tracción cara del suelo)", Mu,
                          r.stem_back.As_mm2_m, dp.stem, mat, c, umbral))
    Vu, c = env.stem_V
    out.append(shear_check_slab("RW-STEM-V", "Cortante del vástago", Vu, dp.stem, mat, c, umbral,
                                "a d de la base, C.11.1.3.1"))
    if r.stem_cutoff_m is not None:
        out += cutoff_checks(m, r, dp, states, umbral)
    t_mm = g.t_stem_base_m * 1e3
    rv, cl = rho_wall(r.stem_back, mat, True)
    tot = r.stem_back.As_mm2_m + r.stem_front.As_mm2_m
    out.append(min_check("RW-STEM-VMIN", cl, "Refuerzo vertical mínimo del vástago (total)", tot, rv * B1000 * t_mm,
                         unit="mm²/m", equation=f"{tot:.0f} ≥ {rv}·1000·{t_mm:.0f} = {rv * B1000 * t_mm:.0f}"))
    out.append(min_check("RW-STEM-VFRONT", "C.14.3.4", "Vertical cara libre ≥ ½ del mínimo", r.stem_front.As_mm2_m,
                         rv * B1000 * t_mm / 2.0, unit="mm²/m",
                         equation=f"{r.stem_front.As_mm2_m:.0f} ≥ {rv * B1000 * t_mm / 2.0:.0f}"))
    rh, clh = rho_wall(r.stem_horizontal, mat, False)
    out.append(min_check("RW-STEM-HMIN", f"{clh}, C.14.3.4", "Horizontal mínimo del vástago (por cara)",
                         r.stem_horizontal.As_mm2_m, rh * B1000 * t_mm / 2.0, unit="mm²/m",
                         equation=f"{r.stem_horizontal.As_mm2_m:.0f} ≥ {rh}·1000·{t_mm:.0f}/2 = "
                                  f"{rh * B1000 * t_mm / 2.0:.0f}"))
    s_wall = min(3.0 * t_mm, 450.0)
    out += spacing_checks("STEM-V", r.stem_back, s_wall, "C.14.3.5", agg)
    out += spacing_checks("STEM-F", r.stem_front, s_wall, "C.14.3.5", agg)
    out += spacing_checks("STEM-H", r.stem_horizontal, s_wall, "C.14.3.5", agg)
    out.append(crack_check("STEM", r.stem_back, dp.cover_stem, mat))

    # ---------------- base: talón (tracción arriba) y puntera (tracción abajo)
    # Las parrillas superior (heel_top) e inferior (toe_bottom) corren en todo el ancho B.
    ts_mm = g.t_base_m * 1e3
    Mu, c = env.heel_M
    if Mu >= 0:
        out.append(flex_check("RW-HEEL-M", "Flexión del talón (tracción arriba)", Mu, r.heel_top.As_mm2_m, dp.heel,
                              mat, c, umbral))
    else:
        out.append(flex_check("RW-HEEL-M", "Flexión del talón (tracción abajo: reacción neta hacia arriba)", Mu,
                              r.toe_bottom.As_mm2_m, dp.toe, mat, c, umbral))
    Vu, c = env.heel_V
    out.append(shear_check_slab("RW-HEEL-V", "Cortante del talón", Vu, min(dp.heel, dp.toe), mat, c, umbral,
                                "en la cara del vástago: la reacción no comprime el apoyo"))
    Mu, c = env.toe_M
    if Mu >= 0:
        out.append(flex_check("RW-TOE-M", "Flexión de la puntera (tracción abajo)", Mu, r.toe_bottom.As_mm2_m, dp.toe,
                              mat, c, umbral))
    else:
        out.append(flex_check("RW-TOE-M", "Flexión de la puntera (tracción arriba)", Mu, r.heel_top.As_mm2_m,
                              dp.heel, mat, c, umbral))
    Vu, c = env.toe_V
    out.append(shear_check_slab("RW-TOE-V", "Cortante de la puntera", Vu, dp.toe, mat, c, umbral,
                                "a d de la cara del vástago, C.11.1.3.1"))
    rt = rho_temperature(mat.fy_MPa)
    for name, bs in (("talón (sup.)", r.heel_top), ("puntera (inf.)", r.toe_bottom)):
        out.append(min_check("RW-BASE-ASMIN", "C.10.5.4, C.7.12.2.1", f"Refuerzo mínimo de flexión {name}",
                             bs.As_mm2_m, rt * B1000 * ts_mm, unit="mm²/m",
                             equation=f"{bs.As_mm2_m:.0f} ≥ {rt}·1000·{ts_mm:.0f} = {rt * B1000 * ts_mm:.0f}"))
    out.append(min_check("RW-TEMP", "C.7.12.2.1", "Retracción y temperatura de la base (por cara, longitudinal)",
                         r.base_long.As_mm2_m, rt * B1000 * ts_mm / 2.0, unit="mm²/m",
                         equation=f"{r.base_long.As_mm2_m:.0f} ≥ {rt}·1000·{ts_mm:.0f}/2 = {rt * B1000 * ts_mm / 2:.0f}"))
    s_slab = min(3.0 * ts_mm, 450.0)
    out += spacing_checks("HEEL", r.heel_top, s_slab, "C.7.6.5", agg)
    out += spacing_checks("TOE", r.toe_bottom, s_slab, "C.7.6.5", agg)
    out += spacing_checks("LONG", r.base_long, min(5.0 * ts_mm, 450.0), "C.7.12.2.2", agg)
    out.append(crack_check("HEEL", r.heel_top, dp.cover_top, mat))
    out.append(crack_check("TOE", r.toe_bottom, COVER_EARTH, mat))

    # ---------------- llave
    if g.has_key:
        if r.key is None:
            out.append(Check("RW-KEY-M", "C.10.2", "Llave sin refuerzo", "cd", 0.0, umbral, False,
                             equation="La geometría tiene llave pero no se dio su refuerzo"))
        else:
            out.append(flex_check("RW-KEY-M", "Flexión de la llave (pasivo movilizado × 1.6)", env.key_M,
                                  r.key.As_mm2_m, dp.key, mat, "1.6·Ep", umbral))
            out.append(shear_check_slab("RW-KEY-V", "Cortante de la llave", env.key_V, dp.key, mat, "1.6·Ep", umbral,
                                        "en el arranque"))

    # ---------------- anclajes
    out += anchorage_checks(m, r, dp)
    return out, env, dp


def ldh_stem(r: RetainingWallReinforcement, mat: Materials):
    return ldh(bar(r.stem_back.bar), mat)


def anchorage_checks(m: WallModel, r: RetainingWallReinforcement, dp: Depths) -> list[Check]:
    g, mat = m.g, m.inp.materials
    out: list[Check] = []
    need = ldh_stem(r, mat)
    avail = g.t_base_m * 1e3 - COVER_EARTH - bar(r.toe_bottom.bar).db_mm
    out.append(min_check("RW-LDH", "C.12.5", "Gancho de las barras del vástago en la base", avail, need.value,
                         unit="mm", equation=f"disponible = h_base − 75 − db,inf = {avail:.0f} mm ≥ {need}"))
    for cid, bs, length, top, hooked, nm in (
        ("RW-LD-HEEL", r.heel_top, g.heel_m, g.t_base_m * 1e3 - dp.cover_top > 300.0, r.heel_hooked, "talón"),
        ("RW-LD-TOE", r.toe_bottom, g.toe_m, False, r.toe_hooked, "puntera"),
    ):
        if length <= 0:
            continue
        b = bar(bs.bar)
        req = ldh(b, mat) if hooked else ld_simplified(b, mat, top=top)
        av = length * 1e3 - COVER_EARTH
        out.append(min_check(cid, req.clause, f"Desarrollo de la barra principal del {nm} desde la cara del vástago",
                             av, req.value, unit="mm",
                             equation=f"{'gancho' if hooked else 'recta'}: disponible = {length * 1e3:.0f} − 75 = "
                                      f"{av:.0f} mm ≥ {req}"))
    return out


def cutoff_checks(m: WallModel, r: RetainingWallReinforcement, dp: Depths, states: list[UltimateState],
                  umbral: float) -> list[Check]:
    """Suspensión de la mitad de las barras de la cara del suelo a la altura hc sobre la base."""
    g, mat = m.g, m.inp.materials
    hc = r.stem_cutoff_m
    assert hc is not None
    Hs = g.H_stem_m
    b = bar(r.stem_back.bar)
    z_cut = Hs - hc
    d_cut = stem_d_at(m, r, dp, max(z_cut, 0.0))
    ext = max(d_cut, 12.0 * b.db_mm) / 1e3  # C.12.10.3
    z_chk = min(z_cut + ext, Hs)  # las barras que siguen deben resistir Mu desde hc − ext
    d_chk = stem_d_at(m, r, dp, z_chk)
    Mu = max((stem_demand(m, st.combo, z_chk)[0] for st in states), default=0.0)
    half = r.stem_back.As_mm2_m / 2.0
    out = [flex_check("RW-STEM-CUT", "Barras que continúan tras el corte (C.12.10.3: extensión max(d, 12db))",
                      Mu, half, d_chk, mat, "envolvente", umbral, clause="C.12.10.3, C.10.2")]
    Vu = max((stem_demand(m, st.combo, max(z_cut, 0.0))[1] for st in states), default=0.0)
    vc = PHI_SHEAR * vc_simple(B1000, d_cut, mat).value
    out.append(cd_check("RW-STEM-CUT-V", "C.12.10.5.1", "Cortante en el punto de corte ≤ 2/3·φVn", 2.0 / 3.0 * vc, Vu,
                        umbral=1.0, unit="kN/m", equation=f"Vu = {Vu:.2f} ≤ 2/3·{vc:.2f} = {2 / 3 * vc:.2f} kN/m"))
    ld = ld_simplified(b, mat)
    out.append(min_check("RW-STEM-CUT-LD", "C.12.10.4", "Barras cortadas desarrolladas desde la base", hc * 1e3,
                         ld.value, unit="mm", equation=f"hc = {hc * 1e3:.0f} mm ≥ {ld}"))
    return out


def stem_cutoff_height(m: WallModel, r: RetainingWallReinforcement, dp: Depths, states: list[UltimateState]
                       ) -> float | None:
    """Menor altura hc (múltiplo de 0.05 m) que cumple RW-STEM-CUT*; None si no conviene cortar."""
    step = 0.05
    Hs = m.g.H_stem_m
    hc = step
    while hc < Hs - 0.3:
        rr = RetainingWallReinforcement(**{**r.__dict__, "stem_cutoff_m": round(hc, 6)})
        if all(c.value >= max(c.limit, 1.0) - 1e-9 for c in cutoff_checks(m, rr, dp, states, 1.0)):
            return round(hc, 6)
        hc += step
    return None
