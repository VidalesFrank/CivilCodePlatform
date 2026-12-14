"""BeamModule: design() propone refuerzo longitudinal y transversal por zona; check() lo verifica.

Ver methodology/01_vigas.md. Todo `design()` termina llamando a la misma verificación que
`check()`, de modo que lo propuesto siempre queda auditado con los mismos Check.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import Member, min_clear_cover_mm
from ..common.flexure import as_min_flexure, as_required_rect
from ..common.rebar import Bar, bar, bars
from ..common.shear import av_min
from ..types import Check, DemandSet, DesignOptions, DesignResult, Dissipation, ElementType, TraceStep
from . import detailing as det
from .envelope import SpanEnvelope, build_envelope, combo_abs_shear
from .flexure import Arrangement, arrange, as_needed, as_for_nominal_mn, effective_depth, mn_whitney, strength
from .inputs import (
    ZONES,
    BeamDesign,
    BeamInput,
    BeamReinforcement,
    BeamSpan,
    EndMoments,
    FaceBars,
    SpanDetailing,
    SpanReinforcement,
    SpliceZone,
    StirrupZone,
    Support,
    SupportKind,
)
from .rules import LevelRules, rules_for
from .shear import capacity_end_shear, s_for_vs, shear_capacity, vc_beam, vc_effective_des, vn_required

VERSION = "0.1.0"
_BIG = 1e12


# =========================================================================== configuración


@dataclass(frozen=True)
class _Settings:
    dis: Dissipation
    rules: LevelRules  # matriz requisito × nivel (rules.py); única fuente de decisiones por nivel
    lateral: bool
    umbral: float
    cover_mm: float
    agg_mm: float
    eps_t_min: float
    s_step_mm: float
    s_min_mm: float
    long_bars: tuple[Bar, ...]
    tie_bars: tuple[Bar, ...]
    max_layers: int
    hook_clear_mm: float


def _settings(inp: BeamInput, opts: DesignOptions) -> _Settings:
    co = opts.company
    allowed = opts.allowed_bars
    if allowed is None:
        long_lbl = tuple(co.get("beam_long_bars", ("#4", "#5", "#6", "#7", "#8")))  # type: ignore[arg-type]
        tie_lbl = tuple(co.get("beam_tie_bars", ("#3", "#4")))  # type: ignore[arg-type]
        long_b = bars(long_lbl)
        tie_b = bars(tie_lbl)
    else:
        all_b = bars(allowed)
        long_b = tuple(b for b in all_b if 4 <= b.number <= 11)
        tie_b = tuple(b for b in all_b if 3 <= b.number <= 5)
    if not long_b or not tie_b:
        raise ValueError("El catálogo permitido no tiene barras longitudinales (#4–#11) o de estribo (#3–#5)")
    if inp.clear_cover_mm is not None:
        cover = inp.clear_cover_mm
    elif opts.clear_cover_mm is not None:
        cover = opts.clear_cover_mm
    else:
        cover = min_clear_cover_mm(inp.exposure, Member.BEAM_COLUMN, long_b[-1])
    return _Settings(
        dis=Dissipation(opts.dissipation), rules=rules_for(opts.dissipation, lateral_system=inp.lateral_system), lateral=inp.lateral_system, umbral=opts.umbral_cd,
        cover_mm=cover, agg_mm=opts.aggregate_max_mm,
        eps_t_min=float(co.get("beam_eps_t_min", 0.004)),  # type: ignore[arg-type]
        s_step_mm=float(co.get("beam_stirrup_step_mm", 10.0)),  # type: ignore[arg-type]
        s_min_mm=float(co.get("beam_stirrup_min_s_mm", 50.0)),  # type: ignore[arg-type]
        long_bars=long_b, tie_bars=tie_b,
        max_layers=int(co.get("beam_max_layers", 2)),  # type: ignore[arg-type]
        hook_clear_mm=float(co.get("beam_hook_clear_mm", 50.0)),  # type: ignore[arg-type]
    )


@dataclass(frozen=True)
class _Span:
    idx: int
    span: BeamSpan
    env: SpanEnvelope
    sup_i: Support
    sup_j: Support
    cont_i: bool  # la viga continúa más allá del apoyo i
    cont_j: bool

    @property
    def id(self) -> str:
        return self.span.id

    @property
    def Ln(self) -> float:
        return self.span.Ln_m

    @property
    def Ln_mm(self) -> float:
        return self.span.Ln_m * 1000.0

    def sup(self, end: str) -> Support:
        return self.sup_i if end == "I" else self.sup_j

    def cont(self, end: str) -> bool:
        return self.cont_i if end == "I" else self.cont_j


def _spans(inp: BeamInput, demands: DemandSet) -> list[_Span]:
    n = len(inp.spans)
    out = []
    for k, sp in enumerate(inp.spans):
        si, sj = inp.supports[k], inp.supports[k + 1]
        ci = si.beam_continues if si.beam_continues is not None else k > 0
        cj = sj.beam_continues if sj.beam_continues is not None else k < n - 1
        env = build_envelope(demands, sp, sagging_positive=inp.m3_sagging_positive)
        out.append(_Span(k, sp, env, si, sj, ci, cj))
    return out


def _vg(ctx: _Span, demands: DemandSet, x_m: float) -> float:
    sp = ctx.span
    if sp.wu_kN_m is not None:
        return abs(sp.wu_kN_m * (ctx.Ln / 2.0 - x_m))
    if sp.gravity_combo is not None:
        return combo_abs_shear(demands, sp.gravity_combo, sp, x_m)
    raise ValueError(
        f"Vano {sp.id}: el cortante por capacidad requiere la carga gravitacional mayorada "
        "(BeamSpan.wu_kN_m o BeamSpan.gravity_combo); el módulo no la supone."
    )


# =========================================================================== verificación


@dataclass
class _Acc:
    checks: list[Check] = field(default_factory=list)
    trace: list[TraceStep] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    end_moments: list[EndMoments] = field(default_factory=list)

    def t(self, title: str, clause: str, equation: str, result: str) -> None:
        self.trace.append(TraceStep(title, clause, equation, result))


@dataclass(frozen=True)
class _Geo:
    """Acomodos y d por cara/zona de un vano."""

    top: dict[str, Arrangement]
    bot: dict[str, Arrangement]
    top_c: Arrangement
    bot_c: Arrangement
    edge_mm: float

    def d_top(self, z: str) -> float:
        return self._h - self.top[z].centroid_mm

    def d_bot(self, z: str) -> float:
        return self._h - self.bot[z].centroid_mm

    _h: float = 0.0


def _geo(inp: BeamInput, sr: SpanReinforcement, st: _Settings) -> _Geo:
    tie_db = max(bar(s.bar).db_mm for s in sr.stirrups.values())
    edge = st.cover_mm + tie_db
    b = inp.b_mm
    ar = lambda fb: arrange(fb, b, edge, st.agg_mm, max_layers=st.max_layers)  # noqa: E731
    return _Geo({z: ar(sr.top[z]) for z in ZONES}, {z: ar(sr.bottom[z]) for z in ZONES},
                ar(sr.top_continuous), ar(sr.bottom_continuous), edge, inp.h_mm)


def _face_moments(inp: BeamInput, sid: str, g: _Geo) -> tuple[dict[str, dict[str, float]], list[EndMoments]]:
    mat, b, h = inp.materials, inp.b_mm, inp.h_mm
    mom: dict[str, dict[str, float]] = {}
    ems: list[EndMoments] = []
    for end in ("I", "J"):
        mn_n = strength(b, h, g.top[end], g.bot[end], mat).Mn_kNm
        mn_p = strength(b, h, g.bot[end], g.top[end], mat).Mn_kNm
        mpr_n = strength(b, h, g.top[end], g.bot[end], mat, alpha=1.25).Mn_kNm
        mpr_p = strength(b, h, g.bot[end], g.top[end], mat, alpha=1.25).Mn_kNm
        mom[end] = {"Mn-": mn_n, "Mn+": mn_p, "Mpr-": mpr_n, "Mpr+": mpr_p}
        ems.append(EndMoments(sid, end, mn_n, mn_p, mpr_n, mpr_p))  # type: ignore[arg-type]
    return mom, ems


def _check_span(inp: BeamInput, ctx: _Span, sr: SpanReinforcement, demands: DemandSet,
                st: _Settings, acc: _Acc) -> None:
    mat = inp.materials
    b, h = inp.b_mm, inp.h_mm
    Ln, Ln_mm = ctx.Ln, ctx.Ln_mm
    env = ctx.env
    sid = ctx.id
    g = _geo(inp, sr, st)
    U = st.umbral
    P = f"{sid}:"

    acc.t(f"{sid} — geometría", "C.7.7.1, C.7.6",
          f"b = {b:.0f} mm, h = {h:.0f} mm, rec. libre = {st.cover_mm:.0f} mm, borde = rec + d_estribo = {g.edge_mm:.1f} mm; "
          f"d sup (I/C/J) = {g.d_top('I'):.1f}/{g.d_top('C'):.1f}/{g.d_top('J'):.1f}, "
          f"d inf = {g.d_bot('I'):.1f}/{g.d_bot('C'):.1f}/{g.d_bot('J'):.1f} mm", f"Ln = {Ln:.3f} m")

    # ---------------------------------------------------------------- zonas de flexión
    def zone_len(given: float | None, bar_len: float | None, arr: Arrangement, d: float, label: str) -> float:
        if given is not None:
            return given
        if bar_len is not None:
            ext = det.cutoff_extension(d, arr.layers[0].db_max_mm if arr.layers else 0.0) / 1000.0
            return max(0.0, bar_len - ext)
        acc.warnings.append(f"{sid}: extensión de la zona {label} no dada; se supone Ln/4 = {Ln / 4:.2f} m")
        return Ln / 4.0

    aT_I = zone_len(sr.top_zone_i_m, sr.top_bar_length_i_m, g.top["I"], g.d_top("I"), "superior I")
    aT_J = zone_len(sr.top_zone_j_m, sr.top_bar_length_j_m, g.top["J"], g.d_top("J"), "superior J")
    aB_I = zone_len(sr.bottom_zone_i_m, None, g.bot["I"], g.d_bot("I"), "inferior I")
    aB_J = zone_len(sr.bottom_zone_j_m, None, g.bot["J"], g.d_bot("J"), "inferior J")
    reg = {
        "top": {"I": (0.0, aT_I), "C": (aT_I, Ln - aT_J), "J": (Ln - aT_J, Ln)},
        "bottom": {"I": (0.0, aB_I), "C": (aB_I, Ln - aB_J), "J": (Ln - aB_J, Ln)},
    }

    # ---------------------------------------------------------------- flexión por zona
    for face in ("top", "bottom"):
        arrs = g.top if face == "top" else g.bot
        opp_c = g.bot_c if face == "top" else g.top_c
        fbs = sr.top if face == "top" else sr.bottom
        mvals = env.m_neg if face == "top" else env.m_pos
        mcombo = env.m_neg_combo if face == "top" else env.m_pos_combo
        sign = "NEG" if face == "top" else "POS"
        tag = "TOP" if face == "top" else "BOT"
        for z in ZONES:
            x0, x1 = reg[face][z]
            if z == "C" and x1 <= x0 + 1e-6:
                continue
            arr = arrs[z]
            d = h - arr.centroid_mm
            Mu, xm = env.max_in(mvals, x0, x1)
            s = strength(b, h, arr, opp_c, mat)
            combo = env.combo_at(mcombo, xm) if Mu > 0 else None
            acc.checks.append(cd_check(
                f"{P}BEAM-FLX-{sign}-{z}", "C.10.2, C.9.3.2",
                f"Flexión {'negativa' if face == 'top' else 'positiva'} zona {z} ({fbs[z].label()})",
                s.phi_Mn_kNm, Mu, umbral=U, unit="kN·m", combo=combo,
                equation=(f"φMn = {s.phi:.3f}·{s.Mn_kNm:.2f} = {s.phi_Mn_kNm:.2f} kN·m (c = {s.c_mm:.1f} mm, "
                          f"εt = {s.eps_t:.4f}, d = {d:.1f} mm) vs Mu = {Mu:.2f} kN·m en x = {xm:.2f} m"),
            ))
            if Mu > 1e-6:
                acc.checks.append(min_check(
                    f"{P}BEAM-EPS-T-{tag}-{z}", "C.10.3.5", f"εt ≥ {st.eps_t_min} zona {z} {tag}",
                    s.eps_t, st.eps_t_min,
                    equation=f"εt = 0.003·(dt − c)/c = 0.003·({s.dt_mm:.1f} − {s.c_mm:.1f})/{s.c_mm:.1f} = {s.eps_t:.4f}",
                ))
            if st.rules.min_steel_43_exception and Mu > 1e-6:
                req = as_required_rect(Mu, b, d, mat).value
                amin = as_min_flexure(b, d, mat).value
                eff = min(amin, 4.0 / 3.0 * req)
                acc.checks.append(min_check(
                    f"{P}BEAM-RHO-MIN-{tag}-{z}", st.rules.min_steel_clause,
                    f"Acero mínimo zona {z} {tag}", arr.area_mm2, eff, unit="mm²",
                    equation=f"As,min,ef = min(As,min = {amin:.0f}, 4/3·As,req = {4 / 3 * req:.0f}) = {eff:.0f} mm² ≤ As = {arr.area_mm2:.0f}",
                ))
            elif not st.rules.min_steel_43_exception:
                # DMO C.21.3.4.3: ρ ≥ ec. C.10-3 arriba y abajo en cualquier sección (sin la excepción 4/3)
                amin = as_min_flexure(b, d, mat).value
                acc.checks.append(min_check(
                    f"{P}BEAM-RHO-MIN-{tag}-{z}", st.rules.min_steel_clause,
                    f"Acero mínimo zona {z} {tag} (toda sección)", arr.area_mm2, amin, unit="mm²",
                    equation=f"As,min = max(0.25√f'c, 1.4)/fy·bw·d = {amin:.0f} mm² ≤ As = {arr.area_mm2:.0f}",
                ))
            if st.rules.rho_025_clause:
                rho = arr.area_mm2 / (b * d)
                acc.checks.append(ratio_check(
                    f"{P}BEAM-RHO-025-{tag}-{z}", st.rules.rho_025_clause, f"ρ ≤ 0.025 zona {z} {tag}", rho, 0.025,
                    equation=f"ρ = {arr.area_mm2:.0f}/({b:.0f}·{d:.1f}) = {rho:.5f}",
                ))
            acc.checks.append(min_check(
                f"{P}BEAM-SPACING-{tag}-{z}", "C.7.6.1, C.7.6.2",
                f"Separación libre capa 1 zona {z} {tag} ({len(arr.layers)} capa(s))",
                arr.clear_spacing_mm if len(arr.layers) <= st.max_layers else 0.0, arr.min_clear_spacing_mm, unit="mm",
                equation=(f"s libre = {arr.clear_spacing_mm:.1f} mm ≥ max(25, db, 4/3·tmáx) = {arr.min_clear_spacing_mm:.1f} mm; "
                          f"capas = {len(arr.layers)} (máx {st.max_layers})"),
            ))

    # ---------------------------------------------------------------- continuidad y C.12.11.1
    if st.rules.continuous_clause:
        cl = st.rules.continuous_clause
        dbm = st.rules.continuous_min_db_mm
        for tag, fb in (("TOP", sr.top_continuous), ("BOT", sr.bottom_continuous)):
            if dbm is None:
                acc.checks.append(min_check(f"{P}BEAM-CONT-2B-{tag}", cl, f"≥ 2 barras continuas {tag}", fb.n, 2,
                                            equation=f"n continuas = {fb.n} ≥ 2"))
            else:
                # DMO C.21.3.4.3: solo cuentan las barras continuas de diámetro ≥ Nº 4 (1/2") ó 12M
                n_ok = sum(n for lbl, n in fb.bars if bar(lbl).db_mm >= dbm - 1e-6)
                acc.checks.append(min_check(f"{P}BEAM-CONT-2B-{tag}", cl, f"≥ 2 barras continuas ≥ Nº 4 {tag}", n_ok, 2,
                                            equation=f"n continuas con db ≥ {dbm:.0f} mm = {n_ok} ≥ 2"))
    frac = 4.0 if (ctx.cont_i or ctx.cont_j) else 3.0
    as_pos_max = max(sr.bottom[z].area_mm2 for z in ZONES)
    acc.checks.append(min_check(
        f"{P}BEAM-POS-INTO-SUPPORT", "C.12.11.1", f"≥ 1/{frac:.0f} del As⁺ entra al apoyo (barras inferiores corridas)",
        sr.bottom_continuous.area_mm2, as_pos_max / frac, unit="mm²",
        equation=f"As,inf corrido = {sr.bottom_continuous.area_mm2:.0f} ≥ {as_pos_max:.0f}/{frac:.0f} = {as_pos_max / frac:.0f} mm²",
    ))

    # ---------------------------------------------------------------- resistencias en caras
    mom, ems = _face_moments(inp, sid, g)
    acc.end_moments.extend(ems)
    for e in ems:
        acc.t(f"{sid} — resistencias en la cara {e.end}", "C.10.2, C.21.5.4.1",
              "Compatibilidad de deformaciones con acero a compresión; Mpr con 1.25fy, φ = 1",
              f"Mn⁻ = {e.Mn_neg_kNm:.2f}, Mn⁺ = {e.Mn_pos_kNm:.2f}, Mpr⁻ = {e.Mpr_neg_kNm:.2f}, Mpr⁺ = {e.Mpr_pos_kNm:.2f} kN·m")

    restrained = {"I": ctx.sup_i.restrained, "J": ctx.sup_j.restrained}
    RL = st.rules
    if RL.k_face is not None and RL.k_any is not None and RL.ratio_clause and any(restrained.values()):
        for end in ("I", "J"):
            if not restrained[end]:
                continue
            m = mom[end]
            acc.checks.append(min_check(
                f"{P}BEAM-MN-FACE-{end}", RL.ratio_clause,
                f"Mn⁺ ≥ {RL.k_face:.3g}·Mn⁻ en la cara {end}", m["Mn+"], RL.k_face * m["Mn-"], unit="kN·m",
                equation=f"Mn⁺ = {m['Mn+']:.2f} ≥ {RL.k_face:.3g}·{m['Mn-']:.2f} = {RL.k_face * m['Mn-']:.2f} kN·m",
            ))
        mmax = max(max(mom[e]["Mn-"], mom[e]["Mn+"]) for e in ("I", "J") if restrained[e])
        for tag, arrs, cont, opp in (("TOP", g.top, g.top_c, g.bot_c), ("BOT", g.bot, g.bot_c, g.top_c)):
            mins = [strength(b, h, a, opp, mat).Mn_kNm for a in (*arrs.values(), cont)]
            mmin = min(mins)
            acc.checks.append(min_check(
                f"{P}BEAM-MN-ANY-{tag}", RL.ratio_clause,
                f"Mn en cualquier sección ({tag}) ≥ {RL.k_any:.3g}·Mn,máx en caras", mmin, RL.k_any * mmax, unit="kN·m",
                equation=f"Mn,mín = {mmin:.2f} ≥ {RL.k_any:.3g}·{mmax:.2f} = {RL.k_any * mmax:.2f} kN·m",
            ))

    # ---------------------------------------------------------------- geometría sísmica
    Ag = b * h
    if RL.pu_limit_clause:
        lim = 0.1 * Ag * mat.fc_MPa / 1e3
        acc.checks.append(ratio_check(f"{P}BEAM-GEOM-PU", RL.pu_limit_clause, "Pu ≤ Ag·f'c/10 (si no, diseñar como columna)",
                                      env.p_comp_max_kN, lim, unit="kN",
                                      equation=f"Pu = {env.p_comp_max_kN:.1f} ≤ 0.1·{Ag:.0f}·{mat.fc_MPa:.0f} = {lim:.1f} kN"))
    if RL.ln_4d_clause:
        dmax = max(g.d_top("I"), g.d_top("J"), g.d_bot("C"))
        acc.checks.append(min_check(f"{P}BEAM-GEOM-LN", RL.ln_4d_clause, "Ln ≥ 4d", Ln_mm, 4.0 * dmax, unit="mm",
                                    equation=f"Ln = {Ln_mm:.0f} ≥ 4·{dmax:.1f} = {4 * dmax:.0f} mm"))
    if RL.bw_min_clause and RL.bw_min_abs_mm is not None:
        if RL.bw_min_k_h is not None:
            bmin = min(RL.bw_min_k_h * h, RL.bw_min_abs_mm)
            txt = f"bw ≥ min({RL.bw_min_k_h:g}h, {RL.bw_min_abs_mm:.0f} mm)"
            eq = f"bw = {b:.0f} ≥ min({RL.bw_min_k_h:g}·{h:.0f}, {RL.bw_min_abs_mm:.0f}) = {bmin:.0f} mm"
        else:
            bmin = RL.bw_min_abs_mm
            txt = f"bw ≥ {bmin:.0f} mm"
            eq = f"bw = {b:.0f} ≥ {bmin:.0f} mm"
        acc.checks.append(min_check(f"{P}BEAM-GEOM-BW", RL.bw_min_clause, txt, b, bmin, unit="mm", equation=eq))
    if RL.bw_support_clause:
        for end in ("I", "J"):
            sp = ctx.sup(end)
            if restrained[end] and sp.c1_mm and sp.c2_mm:
                bmax = sp.c2_mm + 2.0 * min(sp.c2_mm, 0.75 * sp.c1_mm)
                acc.checks.append(min_check(
                    f"{P}BEAM-GEOM-BW-SUPPORT-{end}", RL.bw_support_clause, "bw ≤ c2 + 2·min(c2, 0.75c1)", bmax, b, unit="mm",
                    equation=f"{b:.0f} ≤ {sp.c2_mm:.0f} + 2·min({sp.c2_mm:.0f}, 0.75·{sp.c1_mm:.0f}) = {bmax:.0f} mm"))
    if not inp.lateral_system and st.dis != Dissipation.DMI:
        acc.warnings.append(f"{sid}: viga fuera del sistema sísmico: se verifica con C.1–C.20 (requisitos DMI); "
                            "C.21.13 no está implementado")

    # ---------------------------------------------------------------- cortante
    _check_shear(inp, ctx, sr, demands, st, acc, g, mom, restrained)

    # ---------------------------------------------------------------- anclaje, nudos, cortes, traslapos
    _check_development(inp, ctx, sr, st, acc, g)

    # ---------------------------------------------------------------- advertencias de alcance
    tth = det.torsion_threshold_kNm(b, h, mat)
    if env.t_max_kNm > tth:
        acc.warnings.append(f"{sid}: Tu = {env.t_max_kNm:.1f} kN·m > umbral C.11.5.1 = {tth:.1f} kN·m; "
                            "la torsión no se diseña en este módulo (v0.1)")
    cant = ctx.sup_i.kind == SupportKind.FREE or ctx.sup_j.kind == SupportKind.FREE
    hm = det.hmin_table(Ln, ctx.cont_i, ctx.cont_j, cant, mat.fy_MPa)
    if h < hm.value:
        acc.warnings.append(f"{sid}: h = {h:.0f} mm < hmin = {hm.value:.0f} mm ({hm.equation}); verificar deflexiones (C.9.5.2)")


def _check_shear(inp: BeamInput, ctx: _Span, sr: SpanReinforcement, demands: DemandSet, st: _Settings,
                 acc: _Acc, g: _Geo, mom: dict[str, dict[str, float]], restrained: dict[str, bool]) -> None:
    mat = inp.materials
    b, h = inp.b_mm, inp.h_mm
    Ln, Ln_mm = ctx.Ln, ctx.Ln_mm
    env = ctx.env
    sid = ctx.id
    P = f"{sid}:"
    U = st.umbral
    stI, stC, stJ = sr.stirrups["I"], sr.stirrups["C"], sr.stirrups["J"]
    covI, covJ = min(stI.covered_mm, Ln_mm / 2), min(stJ.covered_mm, Ln_mm / 2)
    RL = st.rules
    Lo = det.confinement_length(h, RL) if RL.lo_clause else None
    cap = RL.capacity is not None and any(restrained.values())
    kM = "Mpr" if RL.capacity == "mpr" else "Mn"
    cap_clause = RL.capacity_clause or ""

    def vg(x: float) -> float:
        return _vg(ctx, demands, x)

    # x de evaluación por zona (m desde la cara i)
    def x_crit(end: str, d: float) -> float:
        compr = ctx.sup(end).kind in (SupportKind.COLUMN, SupportKind.WALL)
        return min(d / 1000.0, Ln / 2) if compr else 0.0  # C.11.1.3.1

    p_t = env.p_tens_max_kN
    for z in ZONES:
        stz = sr.stirrups[z]
        d = min(g.d_top(z), g.d_bot(z))
        vc_full = vc_beam(b, d, h, mat, p_t)
        # demanda de análisis
        if z == "I":
            xa = x_crit("I", d)
            vu_an, x_an = env.at(env.v, xa), xa
        elif z == "J":
            xa = Ln - x_crit("J", d)
            vu_an, x_an = env.at(env.v, xa), xa
        else:
            if covI + covJ >= Ln_mm - 1e-6:
                continue
            vu_an, x_an = env.max_in(env.v, covI / 1000.0, Ln - covJ / 1000.0)
        combo = env.combo_at(env.v_combo, x_an) if vu_an > 0 else None

        # demanda por capacidad
        vu_cap = 0.0
        ve_s = 0.0
        cap_eq = ""
        v_mn = None
        if cap:
            M_I_n = mom["I"][f"{kM}-"] if restrained["I"] else 0.0
            M_I_p = mom["I"][f"{kM}+"] if restrained["I"] else 0.0
            M_J_n = mom["J"][f"{kM}-"] if restrained["J"] else 0.0
            M_J_p = mom["J"][f"{kM}+"] if restrained["J"] else 0.0
            if z == "I":
                xs = [0.0]
            elif z == "J":
                xs = [Ln]
            else:
                xs = [covI / 1000.0, Ln - covJ / 1000.0]
            best = None
            for x in xs:
                near_i = x <= Ln / 2
                # sismo que tracciona arriba en el extremo cercano: M⁻(cercano) + M⁺(opuesto)
                es = (capacity_end_shear(M_I_n, M_J_p, Ln, vg(x), label=f"{kM}⁻i + {kM}⁺j", clause=cap_clause)
                      if near_i else
                      capacity_end_shear(M_J_n, M_I_p, Ln, vg(x), label=f"{kM}⁻j + {kM}⁺i", clause=cap_clause))
                if best is None or es.Vu_kN > best.Vu_kN:
                    best = es
            assert best is not None
            vu_cap, ve_s, cap_eq = best.Vu_kN, best.Ve_seismic_kN, best.equation
            if RL.capacity == "mn_or_2E" and ctx.span.ve_E_kN is not None:
                vb = best.Vg_kN + 2.0 * abs(ctx.span.ve_E_kN)
                if vb < vu_cap:
                    cap_eq += f"; opción (b): Vg + 2·VE = {best.Vg_kN:.1f} + 2·{abs(ctx.span.ve_E_kN):.1f} = {vb:.1f} kN (gobierna el menor)"
                    vu_cap = vb
                else:
                    cap_eq += f"; opción (b) = {vb:.1f} kN ≥ (a): gobierna (a)"
            # cortante asociado a Mn (para φ = 0.60 de C.9.3.4a)
            mn_I_n = mom["I"]["Mn-"] if restrained["I"] else 0.0
            mn_J_p = mom["J"]["Mn+"] if restrained["J"] else 0.0
            mn_J_n = mom["J"]["Mn-"] if restrained["J"] else 0.0
            mn_I_p = mom["I"]["Mn+"] if restrained["I"] else 0.0
            v_mn = max(mn_I_n + mn_J_p, mn_J_n + mn_I_p) / Ln + max(vg(x) for x in xs)

        # Vc efectivo
        vc = vc_full.value
        vc_note = vc_full.equation
        if RL.vc_zero_clause and cap and z in ("I", "J") and restrained[z]:
            vc, vc_note = vc_effective_des(vc, ve_s, vu_cap, env.p_comp_max_kN, b * h, mat)
            acc.t(f"{sid} — Vc en zona confinada {z}", RL.vc_zero_clause, vc_note, f"Vc = {vc:.1f} kN")

        Av = stz.Av_mm2
        capz = shear_capacity(vc, Av, stz.s_mm, b, d, mat)
        # análisis con la regla φ de C.9.3.4(a) (solo vigas sísmicas DMO/DES)
        phi_an = 0.75
        if RL.phi060_clause and cap and v_mn is not None and capz.Vn_kN < v_mn:
            phi_an = 0.60
        phiVn_an = phi_an * capz.Vn_kN
        acc.checks.append(cd_check(
            f"{P}BEAM-SHR-{z}", "C.11.1.1, C.11.2.1.1, C.11.4.7.2" + (f", {RL.phi060_clause}" if phi_an < 0.75 else ""),
            f"Cortante de análisis zona {z} ({stz.label()})", phiVn_an, vu_an, umbral=U, unit="kN", combo=combo,
            equation=(f"φVn = {phi_an:.2f}·({vc:.1f} + {capz.Vs_used_kN:.1f}) = {phiVn_an:.1f} kN; Vs = Av·fyt·d/s = "
                      f"{Av:.0f}·{mat.fyt:.0f}·{d:.1f}/{stz.s_mm:.0f}; Vu = {vu_an:.1f} kN en x = {x_an:.2f} m"),
        ))
        if cap:
            phiVn_cap = 0.75 * capz.Vn_kN
            acc.checks.append(cd_check(
                f"{P}BEAM-SHR-CAP-{z}", cap_clause + (f", {RL.vc_zero_clause}" if z != "C" and RL.vc_zero_clause else ""),
                f"Cortante por capacidad zona {z}", phiVn_cap, vu_cap, umbral=U, unit="kN",
                equation=f"{cap_eq}; φVn = 0.75·({vc:.1f} + {capz.Vs_used_kN:.1f}) = {phiVn_cap:.1f} kN",
            ))
        # Vs ≤ Vs,max (C.11.4.7.9) con el Vs requerido por la demanda que gobierna
        vs_req = max(vu_an / phi_an, vu_cap / 0.75 if cap else 0.0) - vc
        if vs_req > 0:
            acc.checks.append(min_check(
                f"{P}BEAM-VS-MAX-{z}", "C.11.4.7.9", f"Vs requerido ≤ 0.66√f'c·bw·d zona {z}",
                capz.Vs_max_kN, vs_req, unit="kN",
                equation=f"Vs,req = {vs_req:.1f} ≤ Vs,max = 0.66·{mat.sqrt_fc:.3f}·{b:.0f}·{d:.1f} = {capz.Vs_max_kN:.1f} kN",
            ))
        # Av,min (C.11.4.6.1/.3)
        if RL.av_min_everywhere or vu_an > 0.5 * 0.75 * vc_full.value:
            am = av_min(b, stz.s_mm, mat)
            acc.checks.append(min_check(f"{P}BEAM-AV-MIN-{z}", "C.11.4.6.3", f"Av ≥ Av,min zona {z}", Av, am.value,
                                        unit="mm²", equation=f"{am.equation} = {am.value:.1f} mm² ≤ Av = {Av:.0f}"))
        # separaciones
        smax_g = det.s_max_general(RL, d, vs_req, b, mat)
        conf = RL.s0 is not None and z in ("I", "J") and restrained[z]
        if conf:
            long_db = min(sr.top[z].db_min_mm, sr.bottom[z].db_min_mm)
            s0 = det.s0_max(RL, d, long_db, bar(stz.bar).db_mm)
            smax_v, smax_eq, smax_cl = min(s0.value, smax_g.value), f"{s0.equation}; {smax_g.equation}", f"{s0.clause}, {smax_g.clause}"
        else:
            smax_v, smax_eq, smax_cl = smax_g.value, smax_g.equation, smax_g.clause
        acc.checks.append(min_check(f"{P}BEAM-S-MAX-{z}", smax_cl, f"Separación de estribos zona {z}", smax_v, stz.s_mm,
                                    unit="mm", equation=f"s = {stz.s_mm:.0f} ≤ s,max = {smax_v:.1f} mm ({smax_eq})"))
        if conf and Lo is not None and RL.first_hoop_clause:
            prov = stz.covered_mm if stI.covered_mm + stJ.covered_mm < Ln_mm else max(stz.covered_mm, Ln_mm / 2)
            req = min(Lo.value, Ln_mm / 2)
            acc.checks.append(min_check(
                f"{P}BEAM-LO-{z}", Lo.clause, f"Longitud confinada desde la cara {z} ≥ 2h", prov, req, unit="mm",
                equation=f"s₁ + (n − 1)·s₀ = {stz.first_mm:.0f} + {stz.count - 1}·{stz.s_mm:.0f} = {stz.covered_mm:.0f} ≥ {Lo.equation} = {req:.0f} mm",
            ))
            acc.checks.append(min_check(
                f"{P}BEAM-FIRST-HOOP-{z}", RL.first_hoop_clause, f"Primer estribo ≤ 50 mm de la cara {z}",
                det.FIRST_HOOP_MAX_MM, stz.first_mm, unit="mm", equation=f"s₁ = {stz.first_mm:.0f} ≤ 50 mm"))
            if RL.bracing_clause:
                need = max(det.legs_for_lateral_support(g.top[z].n_layer1, g.top[z].clear_spacing_mm),
                           det.legs_for_lateral_support(g.bot[z].n_layer1, g.bot[z].clear_spacing_mm))
                acc.checks.append(min_check(
                    f"{P}BEAM-LEGS-{z}", RL.bracing_clause, f"Ramas para soporte lateral de barras zona {z}",
                    stz.legs, need, equation=f"ramas = {stz.legs} ≥ {need} (esquinas + alternas, ≤ 150 mm libres)"))
        acc.t(f"{sid} — cortante zona {z}", "C.11" + (f", {cap_clause}" if cap else ""),
              f"Vu,an = {vu_an:.1f} kN; Vu,cap = {vu_cap:.1f} kN; Vc = {vc:.1f}; Vs = {capz.Vs_kN:.1f} kN",
              f"φVn = {0.75 * capz.Vn_kN:.1f} kN")


def _check_development(inp: BeamInput, ctx: _Span, sr: SpanReinforcement, st: _Settings, acc: _Acc, g: _Geo) -> None:
    mat = inp.materials
    h = inp.h_mm
    sid = ctx.id
    P = f"{sid}:"
    env = ctx.env
    for end in ("I", "J"):
        sp = ctx.sup(end)
        if sp.kind == SupportKind.FREE:
            continue
        if not ctx.cont(end):
            for tag, fb in (("TOP", sr.top[end]), ("BOT", sr.bottom[end])):
                if fb.n == 0:
                    continue
                bb = max((bar(l) for l, n in fb.bars if n > 0), key=lambda x: x.db_mm)
                lh = det.hook_length(bb, mat, st.rules)
                if sp.c1_mm:
                    avail = sp.c1_mm - st.hook_clear_mm
                    acc.checks.append(min_check(
                        f"{P}BEAM-ANCH-{tag}-{end}", lh.clause + (", C.12.11.2" if tag == "BOT" else ""),
                        f"Anclaje con gancho 90° en apoyo extremo {end} ({tag}, {bb.label})", avail, lh.value, unit="mm",
                        equation=f"{lh.equation}; disponible = c1 − {st.hook_clear_mm:.0f} = {avail:.0f} mm"))
                else:
                    acc.warnings.append(f"{sid}: apoyo {end} sin c1: no se verifica el anclaje {tag} (ldh = {lh.value:.0f} mm)")
        elif st.rules.joint_20db_clause and sp.restrained and sp.c1_mm:
            dbm = max(sr.top[end].db_max_mm, sr.bottom[end].db_max_mm)
            acc.checks.append(min_check(
                f"{P}BEAM-JOINT-20DB-{end}", st.rules.joint_20db_clause, f"Dimensión del nudo ≥ 20·db de barras pasantes ({end})",
                sp.c1_mm, 20.0 * dbm, unit="mm", equation=f"c1 = {sp.c1_mm:.0f} ≥ 20·{dbm:.1f} = {20 * dbm:.0f} mm"))

    # longitud de bastones superiores
    b, Ln = inp.b_mm, ctx.Ln
    sc = strength(b, h, g.top_c, g.bot_c, mat)
    for end, given in (("I", sr.top_bar_length_i_m), ("J", sr.top_bar_length_j_m)):
        if given is None or sr.top[end].n <= sr.top_continuous.n:
            continue
        arr = g.top[end]
        d = h - arr.centroid_mm
        bb = max((bar(l) for l, n in sr.top[end].bars if n > 0), key=lambda x: x.db_mm)
        if end == "I":
            a_req = env.last_above_from_left(env.m_neg, sc.phi_Mn_kNm, Ln / 2)
            x_inf = env.last_above_from_left(env.m_neg, 0.0, Ln)
        else:
            a_req = env.last_above_from_right(env.m_neg, sc.phi_Mn_kNm, Ln / 2)
            x_inf = env.last_above_from_right(env.m_neg, 0.0, 0.0)
        ext = det.cutoff_extension(d, bb.db_mm)
        top_cast = det.is_top_cast(h, arr.layers[0].y_mm)
        fav = arr.clear_spacing_mm >= bb.db_mm and st.cover_mm >= bb.db_mm
        ld = det.ld_bar(bb, mat, top=top_cast, favorable=fav)
        reqs = [a_req * 1000 + ext, ld.value]
        eq = f"max(a = {a_req * 1000:.0f} + max(d, 12db) = {ext:.0f}; ld = {ld.value:.0f}"
        if sr.top_continuous.area_mm2 < sr.top[end].area_mm2 / 3.0:
            e3 = det.negative_bar_extension(d, bb.db_mm, Ln)
            reqs.append(x_inf * 1000 + e3)
            eq += f"; x_inflexión {x_inf * 1000:.0f} + {e3:.0f} (C.12.12.3)"
        req = max(reqs)
        acc.checks.append(min_check(
            f"{P}BEAM-CUTOFF-TOP-{end}", "C.12.10.3, C.12.10.4, C.12.12.3", f"Longitud del bastón superior {end}",
            given * 1000, req, unit="mm", equation=f"L = {given * 1000:.0f} ≥ {eq}) = {req:.0f} mm"))

    # traslapos dados
    RL = st.rules
    for k, spl in enumerate(sr.splices):
        bb = bar(spl.bar)
        arr = g.top_c if spl.face == "top" else g.bot_c
        top_cast = spl.face == "top" and det.is_top_cast(h, arr.layers[0].y_mm if arr.layers else 0.0)
        fav = arr.clear_spacing_mm >= bb.db_mm and st.cover_mm >= bb.db_mm
        lap = det.lap_length(bb, mat, top=top_cast, favorable=fav)
        acc.checks.append(min_check(f"{P}BEAM-LAP-LEN-{k}", RL.lap_clause, f"Longitud de traslapo {spl.face} {bb.label}",
                                    spl.length_m * 1000, lap.value, unit="mm", equation=lap.equation))
        x0, x1 = spl.x_start_m * 1000, (spl.x_start_m + spl.length_m) * 1000
        if RL.lap_location_clause and RL.lap_exclusion_h is not None:
            di = x0 if ctx.sup_i.restrained else math.inf
            dj = ctx.Ln_mm - x1 if ctx.sup_j.restrained else math.inf
            dmin = min(di, dj)
            if RL.lap_exclusion_h > 0:
                Lo_mm = RL.lap_exclusion_h * h
                acc.checks.append(min_check(f"{P}BEAM-LAP-LOC-{k}", RL.lap_location_clause,
                                            f"Traslapo fuera de nudos y de {RL.lap_exclusion_h:g}h desde la cara",
                                            dmin if math.isfinite(dmin) else Lo_mm, Lo_mm, unit="mm",
                                            equation=f"distancia a la cara = {dmin:.0f} ≥ {RL.lap_exclusion_h:g}h = {Lo_mm:.0f} mm"))
            else:
                # solo prohibido dentro del nudo: penetración del traslapo más allá de la cara ≤ 0
                pen = max(0.0, -dmin) if math.isfinite(dmin) else 0.0
                acc.checks.append(ratio_check(f"{P}BEAM-LAP-LOC-{k}", RL.lap_location_clause,
                                              "Traslapo fuera de los nudos", pen, 0.0, unit="mm",
                                              equation=f"penetración en el nudo = {pen:.0f} mm ≤ 0"))
        d = min(h - g.top_c.centroid_mm, h - g.bot_c.centroid_mm)
        s_lim = det.splice_stirrup_s_max(RL, d)
        if s_lim is not None:
            covI, covJ = sr.stirrups["I"].covered_mm, sr.stirrups["J"].covered_mm
            zs = [z for z, (a0, a1) in (("I", (0, covI)), ("C", (covI, ctx.Ln_mm - covJ)), ("J", (ctx.Ln_mm - covJ, ctx.Ln_mm)))
                  if a0 < x1 and x0 < a1]
            s_prov = max(sr.stirrups[z].s_mm for z in zs) if zs else math.inf
            acc.checks.append(min_check(f"{P}BEAM-LAP-STIRRUPS-{k}", s_lim.clause, "Estribos en la longitud de traslapo",
                                        s_lim.value, s_prov, unit="mm", equation=f"s = {s_prov:.0f} ≤ {s_lim.equation}"))


def _run_check(inp: BeamInput, reinf: BeamReinforcement, demands: DemandSet, st: _Settings,
               ctxs: list[_Span]) -> _Acc:
    acc = _Acc()
    for ctx in ctxs:
        _check_span(inp, ctx, reinf.for_span(ctx.id), demands, st, acc)
    return acc


def _result(acc: _Acc, reinforcement: object, extra_trace: list[TraceStep] | None = None,
            extra_warn: list[str] | None = None) -> DesignResult:
    checks = tuple(acc.checks)
    warns = tuple(dict.fromkeys([*(extra_warn or []), *acc.warnings]))
    return DesignResult(
        element_type=ElementType.BEAM, module_version=VERSION,
        status=DesignResult.status_from(checks, warns), checks=checks, reinforcement=reinforcement,
        warnings=warns, trace=tuple([*(extra_trace or []), *acc.trace]),
    )


# =========================================================================== diseño longitudinal


@dataclass
class _FaceState:
    bar: Bar
    cont: int
    n: dict[tuple[int, str], int]  # (idx vano, zona) -> número total de barras
    zone_i: dict[int, float]  # extensión zona I (m)
    zone_j: dict[int, float]
    weight: float = 0.0


def _arr_n(bb: Bar, n: int, inp: BeamInput, edge: float, st: _Settings, max_layers: int | None = None) -> Arrangement:
    return arrange(FaceBars.of(bb.label, n), inp.b_mm, edge, st.agg_mm, max_layers=max_layers or st.max_layers)


def _n_for(bb: Bar, need, n_min: int, inp: BeamInput, edge: float, st: _Settings) -> int | None:
    """Menor n ≥ n_min que cabe y cubre need(d) (d recalculado con las capas reales)."""
    h = inp.h_mm
    n = max(n_min, 1)
    while n <= 60:
        arr = _arr_n(bb, n, inp, edge, st)
        if not arr.fits:
            return None
        d = effective_depth(arr, h)
        req = need(d)
        if math.isinf(req):
            return None
        if n * bb.area_mm2 >= req - 1e-6:
            if st.rules.rho_025_clause and n * bb.area_mm2 > 0.025 * inp.b_mm * d:
                return None
            return n
        n += 1
    return None


def _intervals_above(xs: tuple[float, ...], vs: list[float], limit: float) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    start = None
    for k in range(len(xs)):
        above = vs[k] > limit + 1e-9
        if above and start is None:
            if k == 0:
                start = xs[0]
            else:
                v0, v1 = vs[k - 1], vs[k]
                start = xs[k - 1] + (limit - v0) / (v1 - v0) * (xs[k] - xs[k - 1])
        if not above and start is not None:
            v0, v1 = vs[k - 1], vs[k]
            end = xs[k - 1] + (v0 - limit) / (v0 - v1) * (xs[k] - xs[k - 1])
            out.append((start, end))
            start = None
    if start is not None:
        out.append((start, xs[-1]))
    return out


def _shared(ctxs: list[_Span], n: dict[tuple[int, str], int]) -> None:
    """En apoyos compartidos, las barras que cruzan el nudo son las mismas a ambos lados."""
    for k in range(len(ctxs) - 1):
        m = max(n[(k, "J")], n[(k + 1, "I")])
        n[(k, "J")] = n[(k + 1, "I")] = m


def _ld(bb: Bar, inp: BeamInput, st: _Settings, *, top: bool) -> float:
    y = st.cover_mm + 9.5 + bb.db_mm / 2
    return det.ld_bar(bb, inp.materials, top=top and det.is_top_cast(inp.h_mm, y), favorable=True).value


def _design_top(inp: BeamInput, ctxs: list[_Span], st: _Settings, edge: float,
                mn_extra: dict[int, float]) -> _FaceState | None:
    mat, b, h = inp.materials, inp.b_mm, inp.h_mm
    best: _FaceState | None = None
    for bb in st.long_bars:
        if st.rules.continuous_min_db_mm is not None and bb.db_mm < st.rules.continuous_min_db_mm - 1e-6:
            continue  # DMO C.21.3.4.3: barras continuas ≥ Nº 4 (un solo calibre por cara)
        A = bb.area_mm2
        ld = _ld(bb, inp, st, top=True)
        for n_cont in range(2, 40):
            arr_c = _arr_n(bb, n_cont, inp, edge, st)
            if not arr_c.fits:
                break
            d_c = effective_depth(arr_c, h)
            As_c = n_cont * A
            if not st.rules.min_steel_43_exception and As_c < as_min_flexure(b, d_c, mat).value - 1e-6:
                continue  # DMO C.21.3.4.3: ρmin (C.10-3) en toda sección ⇒ lo garantizan las barras corridas
            n: dict[tuple[int, str], int] = {}
            zi: dict[int, float] = {}
            zj: dict[int, float] = {}
            ok = True
            for ctx in ctxs:
                env = ctx.env
                need_v = [min(as_needed(m, b, d_c, mat).value, _BIG) for m in env.m_neg]
                aI = env.last_above_from_left(tuple(need_v), As_c, ctx.Ln / 2)
                aJ = env.last_above_from_right(tuple(need_v), As_c, ctx.Ln / 2)
                zi[ctx.idx], zj[ctx.idx] = aI, aJ
                for end, (x0, x1) in (("I", (0.0, aI)), ("J", (ctx.Ln - aJ, ctx.Ln))):
                    Mu, _ = env.max_in(env.m_neg, x0, x1)
                    k = _n_for(bb, lambda d, Mu=Mu: as_needed(Mu, b, d, mat).value, n_cont, inp, edge, st)
                    if k is None:
                        ok = False
                        break
                    n[(ctx.idx, end)] = k
                if not ok:
                    break
                n[(ctx.idx, "C")] = n_cont
            if not ok:
                continue
            _shared(ctxs, n)
            # C.21.5.2.2 / C.21.3.4.4: Mn corrido ≥ Mn,máx cara / k (estimación Whitney; check() lo confirma)
            if st.rules.k_any is not None:
                k_any = st.rules.k_any
                mn_c = mn_whitney(As_c, b, d_c, mat)
                fail = False
                for ctx in ctxs:
                    faces = [mn_whitney(n[(ctx.idx, e)] * A, b, effective_depth(_arr_n(bb, n[(ctx.idx, e)], inp, edge, st), h), mat)
                             for e in ("I", "J") if ctx.sup(e).restrained]
                    mmax = max([*faces, mn_extra.get(ctx.idx, 0.0)], default=0.0)
                    if mn_c < k_any * mmax - 1e-6:
                        fail = True
                if fail:
                    continue
            w = 0.0
            for ctx in ctxs:
                w += n_cont * ctx.Ln
                for end, a in (("I", zi[ctx.idx]), ("J", zj[ctx.idx])):
                    extra = n[(ctx.idx, end)] - n_cont
                    if extra > 0:
                        w += extra * max(a + det.cutoff_extension(d_c, bb.db_mm) / 1000, ld / 1000)
            w *= A
            if best is None or w < best.weight - 1e-6:
                best = _FaceState(bb, n_cont, n, zi, zj, w)
    return best


def _design_bottom(inp: BeamInput, ctxs: list[_Span], st: _Settings, edge: float, top: _FaceState,
                   ) -> tuple[_FaceState | None, dict[int, tuple[float, float] | None]]:
    mat, b, h = inp.materials, inp.b_mm, inp.h_mm
    best: _FaceState | None = None
    best_mid: dict[int, tuple[float, float] | None] = {}
    # Mn⁻ de caras superiores (Whitney) para la regla Mn⁺ ≥ k·Mn⁻
    mn_top: dict[tuple[int, str], float] = {}
    for ctx in ctxs:
        for e in ("I", "J"):
            nt = top.n[(ctx.idx, e)]
            mn_top[(ctx.idx, e)] = mn_whitney(nt * top.bar.area_mm2, b,
                                              effective_depth(_arr_n(top.bar, nt, inp, edge, st), h), mat)
    for bb in st.long_bars:
        if st.rules.continuous_min_db_mm is not None and bb.db_mm < st.rules.continuous_min_db_mm - 1e-6:
            continue  # DMO C.21.3.4.3: barras continuas ≥ Nº 4 (un solo calibre por cara)
        A = bb.area_mm2
        ld = _ld(bb, inp, st, top=False)
        for n_cont in range(2, 40):
            arr_c = _arr_n(bb, n_cont, inp, edge, st)
            if not arr_c.fits:
                break
            d_c = effective_depth(arr_c, h)
            As_c = n_cont * A
            if not st.rules.min_steel_43_exception and As_c < as_min_flexure(b, d_c, mat).value - 1e-6:
                continue  # DMO C.21.3.4.3: ρmin (C.10-3) en toda sección ⇒ lo garantizan las barras corridas
            n: dict[tuple[int, str], int] = {}
            zi: dict[int, float] = {}
            zj: dict[int, float] = {}
            mids: dict[int, tuple[float, float] | None] = {}
            ok = True
            w = 0.0
            for ctx in ctxs:
                env, Ln = ctx.env, ctx.Ln
                need_v = [min(as_needed(m, b, d_c, mat).value, _BIG) for m in env.m_pos]
                ivs = _intervals_above(env.x, need_v, As_c)
                # picos de apoyo (tocan la cara o están en el tercio extremo) vs. picos de centro
                left = [iv for iv in ivs if (iv[0] <= 1e-9 and iv[1] < Ln - 1e-9) or iv[1] <= Ln / 3]
                right = [iv for iv in ivs if iv not in left and ((iv[1] >= Ln - 1e-9 and iv[0] > 1e-9) or iv[0] >= 2 * Ln / 3)]
                mid = [iv for iv in ivs if iv not in left and iv not in right]
                if mid:
                    x1, x2 = min(iv[0] for iv in mid), max(iv[1] for iv in mid)
                    mids[ctx.idx] = (x1, x2)
                    zi[ctx.idx], zj[ctx.idx] = x1, Ln - x2
                else:
                    mids[ctx.idx] = None
                    zi[ctx.idx] = zj[ctx.idx] = Ln / 2
                # zona C
                if mids[ctx.idx]:
                    x1, x2 = mids[ctx.idx]  # type: ignore[misc]
                    Mu, _ = env.max_in(env.m_pos, x1, x2)
                    k = _n_for(bb, lambda d, Mu=Mu: as_needed(Mu, b, d, mat).value, n_cont, inp, edge, st)
                    if k is None:
                        ok = False
                        break
                    n[(ctx.idx, "C")] = k
                    ext = det.cutoff_extension(d_c, bb.db_mm) / 1000
                    w += (k - n_cont) * max(x2 - x1 + 2 * ext, 2 * ld / 1000)
                else:
                    n[(ctx.idx, "C")] = n_cont
                # caras
                for end, (x0, x1_) in (("I", (0.0, zi[ctx.idx])), ("J", (Ln - zj[ctx.idx], Ln))):
                    Mu, _ = env.max_in(env.m_pos, x0, x1_)
                    kf = st.rules.k_face if (st.rules.k_face is not None and ctx.sup(end).restrained) else 0.0
                    mreq = kf * mn_top[(ctx.idx, end)]
                    k = _n_for(bb, lambda d, Mu=Mu, mreq=mreq: max(as_needed(Mu, b, d, mat).value,
                                                                   as_for_nominal_mn(mreq, b, d, mat)),
                               n_cont, inp, edge, st)
                    if k is None:
                        ok = False
                        break
                    n[(ctx.idx, end)] = k
                    side = left if end == "I" else right
                    a = (max(iv[1] for iv in side) if end == "I" else Ln - min(iv[0] for iv in side)) if side else 0.0
                    w += (k - n_cont) * max(a + det.cutoff_extension(d_c, bb.db_mm) / 1000, ld / 1000)
                if not ok:
                    break
                # C.12.11.1
                frac = 4.0 if (ctx.cont_i or ctx.cont_j) else 3.0
                if As_c < max(n[(ctx.idx, z)] for z in ZONES) * A / frac - 1e-6:
                    ok = False
                    break
                w += n_cont * Ln
            if not ok:
                continue
            _shared(ctxs, n)
            if st.rules.k_any is not None:
                k_any = st.rules.k_any
                mn_c = mn_whitney(As_c, b, d_c, mat)
                fail = False
                for ctx in ctxs:
                    faces = []
                    for e in ("I", "J"):
                        if ctx.sup(e).restrained:
                            nb = n[(ctx.idx, e)]
                            faces.append(mn_whitney(nb * A, b, effective_depth(_arr_n(bb, nb, inp, edge, st), h), mat))
                            faces.append(mn_top[(ctx.idx, e)])
                    if faces and mn_c < k_any * max(faces) - 1e-6:
                        fail = True
                if fail:
                    continue
            w *= A
            if best is None or w < best.weight - 1e-6:
                best = _FaceState(bb, n_cont, n, zi, zj, w)
                best_mid = mids
    return best, best_mid


def _fallback_face(inp: BeamInput, ctxs: list[_Span], st: _Settings, edge: float) -> _FaceState:
    """Sin solución factible: barra mayor con el máximo que cabe (las verificaciones mostrarán la falla)."""
    bb = st.long_bars[-1]
    n_max = _arr_n(bb, 1, inp, edge, st).n_max_per_layer * st.max_layers
    n = {(c.idx, z): n_max for c in ctxs for z in ZONES}
    return _FaceState(bb, n_max, n, {c.idx: c.Ln / 2 for c in ctxs}, {c.idx: c.Ln / 2 for c in ctxs})


# =========================================================================== diseño transversal


def _design_stirrups(inp: BeamInput, ctx: _Span, sr: SpanReinforcement, demands: DemandSet,
                     st: _Settings, trace: list[TraceStep]) -> dict[str, StirrupZone]:
    """Estribos por zona para la máxima demanda (análisis, capacidad y regla φ C.9.3.4a)."""
    mat, b, h = inp.materials, inp.b_mm, inp.h_mm
    Ln, Ln_mm = ctx.Ln, ctx.Ln_mm
    env = ctx.env
    tie0 = st.tie_bars[0]
    edge = st.cover_mm + tie0.db_mm
    ar = lambda fb: arrange(fb, b, edge, st.agg_mm, max_layers=st.max_layers)  # noqa: E731
    top = {z: ar(sr.top[z]) for z in ZONES}
    bot = {z: ar(sr.bottom[z]) for z in ZONES}
    top_c, bot_c = ar(sr.top_continuous), ar(sr.bottom_continuous)
    restrained = {"I": ctx.sup_i.restrained, "J": ctx.sup_j.restrained}
    RL = st.rules
    cap = RL.capacity is not None and any(restrained.values())
    alpha = RL.alpha_fy
    M = {}
    Mn = {}
    for e in ("I", "J"):
        M[e] = (strength(b, h, top[e], bot[e], mat, alpha=alpha).Mn_kNm if restrained[e] else 0.0,
                strength(b, h, bot[e], top[e], mat, alpha=alpha).Mn_kNm if restrained[e] else 0.0)
        Mn[e] = (strength(b, h, top[e], bot[e], mat).Mn_kNm if restrained[e] else 0.0,
                 strength(b, h, bot[e], top[e], mat).Mn_kNm if restrained[e] else 0.0)
    # extensión de las zonas I/J de estribos: Lo = 2h normativo en DES/DMO; en DMI es solo una
    # partición de despiece (no hay requisito de confinamiento)
    Lo = det.confinement_length(h, RL).value if RL.lo_clause else 2.0 * h
    out: dict[str, StirrupZone] = {}

    def design_zone(z: str, xs_cap: list[float], vu_an: float, d: float, conf: bool) -> StirrupZone:
        vc_full = vc_beam(b, d, h, mat, env.p_tens_max_kN).value
        vn_req, vc = 0.0, vc_full
        v_mn = None
        if cap:
            vus = []
            for x in xs_cap:
                near_i = x <= Ln / 2
                mt, mo = (M["I"][0], M["J"][1]) if near_i else (M["J"][0], M["I"][1])
                ve = (mt + mo) / Ln
                vg = _vg(ctx, demands, x)
                vu = ve + vg
                if RL.capacity == "mn_or_2E" and ctx.span.ve_E_kN is not None:
                    vu = min(vu, vg + 2 * abs(ctx.span.ve_E_kN))
                vus.append((vu, ve))
            vu_cap, ve_s = max(vus)
            if RL.vc_zero_clause and conf:
                vc, _ = vc_effective_des(vc_full, ve_s, vu_cap, env.p_comp_max_kN, b * h, mat)
            vn_req = vu_cap / 0.75
            v_mn = max(Mn["I"][0] + Mn["J"][1], Mn["J"][0] + Mn["I"][1]) / Ln + max(_vg(ctx, demands, x) for x in xs_cap)
        vn_an, _phi = vn_required(vu_an, v_mn if (cap and RL.phi060_clause) else None)
        vn_req = max(vn_req, vn_an)
        vs_req = vn_req - vc
        smax_g = det.s_max_general(RL, d, vs_req, b, mat).value
        legs_min = 2
        long_db = min(sr.top[z].db_min_mm, sr.bottom[z].db_min_mm)
        if conf and RL.bracing_clause:
            legs_min = max(det.legs_for_lateral_support(top[z].n_layer1, top[z].clear_spacing_mm),
                           det.legs_for_lateral_support(bot[z].n_layer1, bot[z].clear_spacing_mm))
        cands = sorted(((tb, lg) for tb in st.tie_bars for lg in range(legs_min, legs_min + 3)),
                       key=lambda t: (t[1] * t[0].area_mm2, t[1]))
        chosen = None
        for tb, lg in cands:
            Av = lg * tb.area_mm2
            smax = smax_g
            if conf:
                smax = min(smax, det.s0_max(RL, d, long_db, tb.db_mm).value)
            s_str = s_for_vs(vs_req, Av, d, mat)
            k_av = max(0.062 * math.sqrt(mat.fc_MPa), 0.35)
            s_av = Av * mat.fyt / (k_av * b)
            s = det.floor_to(min(s_str, smax, s_av), st.s_step_mm)
            vmax = 0.66 * mat.sqrt_fc * b * d / 1e3
            if s >= st.s_min_mm and vs_req <= vmax:
                chosen = (tb, lg, s)
                break
        if chosen is None:
            tb, lg = cands[-1]
            chosen = (tb, lg, st.s_min_mm)
        tb, lg, s = chosen
        trace.append(TraceStep(f"{ctx.id} — diseño estribos zona {z}", "C.11.4.7.2, C.21",
                               f"Vn,req = {vn_req:.1f} kN; Vc = {vc:.1f}; Vs,req = {vs_req:.1f} kN; s,máx = {smax_g:.0f}"
                               + (" (zona confinada)" if conf else ""),
                               f"E{tb.label} {lg} ramas @ {s:.0f} mm"))
        if z in ("I", "J"):
            n0 = det.end_zone_count(Lo, s)
            n_fit = int((Ln_mm / 2 - det.FIRST_HOOP_MAX_MM) // s) + 1
            return StirrupZone(tb.label, lg, s, max(1, min(n0, n_fit)), det.FIRST_HOOP_MAX_MM)
        return StirrupZone(tb.label, lg, s, 0, 0.0)

    for z in ("I", "J"):
        d = min(h - top[z].centroid_mm, h - bot[z].centroid_mm)
        compr = ctx.sup(z).kind in (SupportKind.COLUMN, SupportKind.WALL)
        xa = min(d / 1000, Ln / 2) if compr else 0.0
        x = xa if z == "I" else Ln - xa
        vu_an = env.at(env.v, x)
        conf = RL.s0 is not None and restrained[z]
        out[z] = design_zone(z, [0.0 if z == "I" else Ln], vu_an, d, conf)
    covI, covJ = out["I"].covered_mm, out["J"].covered_mm
    d = min(h - top["C"].centroid_mm, h - bot["C"].centroid_mm)
    if covI + covJ < Ln_mm:
        vu_an, _ = env.max_in(env.v, covI / 1000, Ln - covJ / 1000)
        zc = design_zone("C", [covI / 1000, Ln - covJ / 1000], vu_an, d, False)
        zc = replace(zc, count=det.center_count(Ln_mm - covI - covJ, zc.s_mm))
    else:
        zc = replace(out["I"], count=0, first_mm=0.0)
    out["C"] = zc
    return out


# =========================================================================== módulo


class BeamModule:
    element_type = ElementType.BEAM
    code = "NSR-10"
    version = VERSION

    # ------------------------------------------------------------------ check
    def check(self, inp: BeamInput, provided: BeamReinforcement | BeamDesign, demands: DemandSet,
              opts: DesignOptions) -> DesignResult:
        reinf = provided.reinforcement if isinstance(provided, BeamDesign) else provided
        st = _settings(inp, opts)
        ctxs = _spans(inp, demands)
        acc = _run_check(inp, reinf, demands, st, ctxs)
        return _result(acc, provided)

    # ------------------------------------------------------------------ Mnb para nudos
    def end_moments(self, inp: BeamInput, provided: BeamReinforcement | BeamDesign,
                    opts: DesignOptions) -> tuple[EndMoments, ...]:
        """Mn y Mpr en las caras de cada vano para un refuerzo dado (no requiere demandas).

        Para el futuro módulo de nudos (C.21.6.2.2, columna fuerte–viga débil): ese módulo debe
        sumar el refuerzo de losa dentro del ancho efectivo cuando corresponda."""
        reinf = provided.reinforcement if isinstance(provided, BeamDesign) else provided
        st = _settings(inp, opts)
        out = []
        for sr in reinf.spans:
            g = _geo(inp, sr, st)
            out.extend(_face_moments(inp, sr.span_id, g)[1])
        return tuple(out)

    # ------------------------------------------------------------------ design
    def design(self, inp: BeamInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        st = _settings(inp, opts)
        ctxs = _spans(inp, demands)
        trace: list[TraceStep] = []
        warns: list[str] = []
        if st.rules.capacity is not None:
            for c in ctxs:  # falla temprano y claro si falta la carga gravitacional
                if c.sup_i.restrained or c.sup_j.restrained:
                    _vg(c, demands, 0.0)

        tie = st.tie_bars[0]
        reinf: BeamReinforcement | None = None
        for _ in range(3):
            edge = st.cover_mm + tie.db_mm
            top, bot, mids = self._longitudinal(inp, ctxs, st, edge, warns)
            reinf = self._assemble(inp, ctxs, st, edge, top, bot, mids, demands, trace, tie)
            ties = {bar(z.bar) for s in reinf.spans for z in s.stirrups.values()}
            tmax = max(ties, key=lambda x: x.db_mm)
            if tmax.db_mm <= tie.db_mm:
                break
            tie = tmax

        assert reinf is not None
        # ciclo de reparación: lo que la verificación rigurosa (compatibilidad, φ(εt)) no acepte
        for _ in range(12):
            acc = _run_check(inp, reinf, demands, st, ctxs)
            bumped = self._repair(inp, ctxs, st, reinf, acc.checks)
            if bumped is None:
                break
            reinf = BeamReinforcement(tuple(
                replace(s, stirrups=_design_stirrups(inp, c, s, demands, st, []))
                for s, c in zip(bumped.spans, ctxs)))
        acc = _run_check(inp, reinf, demands, st, ctxs)
        if any(not c.passes for c in acc.checks):
            warns.append("El diseño propuesto no cumple todas las verificaciones: revisar sección (b, h), "
                         "materiales o catálogo de barras permitido")
        details = tuple(self._detailing(inp, c, reinf.for_span(c.id), st) for c in ctxs)
        out = BeamDesign(reinf, tuple(acc.end_moments), details)
        return _result(acc, out, trace, warns)

    # ------------------------------------------------------------------ piezas del diseño
    def _longitudinal(self, inp: BeamInput, ctxs: list[_Span], st: _Settings, edge: float, warns: list[str]):
        mn_extra: dict[int, float] = {}
        top = bot = None
        mids: dict[int, tuple[float, float] | None] = {}
        for _ in range(4):
            top = _design_top(inp, ctxs, st, edge, mn_extra)
            if top is None:
                warns.append("Sección insuficiente a flexión negativa: no hay combinación de barras que quepa en "
                             f"{st.max_layers} capas con εt y ρ admisibles")
                top = _fallback_face(inp, ctxs, st, edge)
            bot, mids = _design_bottom(inp, ctxs, st, edge, top)
            if bot is None:
                warns.append("Sección insuficiente a flexión positiva (o por las relaciones de momento C.21)")
                bot = _fallback_face(inp, ctxs, st, edge)
                mids = {c.idx: None for c in ctxs}
                break
            if st.rules.k_any is None:
                break
            # si las caras inferiores elevan Mn,máx, el corrido superior debe cubrir 1/k de ese valor
            new_extra = {}
            for c in ctxs:
                vals = []
                for e in ("I", "J"):
                    if c.sup(e).restrained:
                        nb = bot.n[(c.idx, e)]
                        vals.append(mn_whitney(nb * bot.bar.area_mm2, inp.b_mm,
                                               effective_depth(_arr_n(bot.bar, nb, inp, edge, st), inp.h_mm), inp.materials))
                new_extra[c.idx] = max(vals, default=0.0)
            if all(new_extra[k] <= mn_extra.get(k, 0.0) + 1e-6 for k in new_extra):
                break
            mn_extra = new_extra
        return top, bot, mids

    def _assemble(self, inp, ctxs, st, edge, top: _FaceState, bot: _FaceState, mids, demands, trace, tie) -> BeamReinforcement:
        spans = []
        for c in ctxs:
            fb_t = {z: FaceBars.of(top.bar.label, top.n[(c.idx, z)]) for z in ZONES}
            fb_b = {z: FaceBars.of(bot.bar.label, bot.n[(c.idx, z)]) for z in ZONES}
            lens = self._top_lengths(inp, c, st, edge, top)
            prov_stirr = {z: StirrupZone(tie.label, 2, 100.0, 1) for z in ZONES}
            sr = SpanReinforcement(
                span_id=c.id, top=fb_t, bottom=fb_b,
                top_continuous=FaceBars.of(top.bar.label, top.cont),
                bottom_continuous=FaceBars.of(bot.bar.label, bot.cont),
                stirrups=prov_stirr,
                top_zone_i_m=top.zone_i[c.idx], top_zone_j_m=top.zone_j[c.idx],
                bottom_zone_i_m=bot.zone_i[c.idx], bottom_zone_j_m=bot.zone_j[c.idx],
                top_bar_length_i_m=lens[0], top_bar_length_j_m=lens[1],
            )
            sr = replace(sr, stirrups=_design_stirrups(inp, c, sr, demands, st, trace))
            spans.append(sr)
            trace.append(TraceStep(
                f"{c.id} — refuerzo longitudinal propuesto", "C.10.2, C.10.5, C.21",
                f"Sup: I {fb_t['I'].label()}, C {fb_t['C'].label()}, J {fb_t['J'].label()} (corridas {top.cont}{top.bar.label}); "
                f"Inf: I {fb_b['I'].label()}, C {fb_b['C'].label()}, J {fb_b['J'].label()} (corridas {bot.cont}{bot.bar.label})",
                f"zonas sup {top.zone_i[c.idx]:.2f}/{top.zone_j[c.idx]:.2f} m; inf {bot.zone_i[c.idx]:.2f}/{bot.zone_j[c.idx]:.2f} m"))
        return BeamReinforcement(tuple(spans))

    def _top_lengths(self, inp, c: _Span, st: _Settings, edge: float, top: _FaceState) -> tuple[float | None, float | None]:
        out: list[float | None] = []
        bb = top.bar
        for e, a in (("I", top.zone_i[c.idx]), ("J", top.zone_j[c.idx])):
            n = top.n[(c.idx, e)]
            if n <= top.cont:
                out.append(None)
                continue
            arr = _arr_n(bb, n, inp, edge, st)
            d = effective_depth(arr, inp.h_mm)
            ld = det.ld_bar(bb, inp.materials, top=det.is_top_cast(inp.h_mm, arr.layers[0].y_mm),
                            favorable=arr.clear_spacing_mm >= bb.db_mm).value
            req = [a * 1000 + det.cutoff_extension(d, bb.db_mm), ld]
            if top.cont * bb.area_mm2 < n * bb.area_mm2 / 3.0:
                x_inf = (c.env.last_above_from_left(c.env.m_neg, 0.0, c.Ln) if e == "I"
                         else c.env.last_above_from_right(c.env.m_neg, 0.0, 0.0))
                req.append(x_inf * 1000 + det.negative_bar_extension(d, bb.db_mm, c.Ln))
            out.append(min(det.ceil_to(max(req), 50.0) / 1000.0, c.Ln))
        return out[0], out[1]

    def _repair(self, inp, ctxs, st, reinf: BeamReinforcement, checks: tuple[Check, ...] | list[Check]):
        """Añade una barra donde falla una verificación de resistencia/cuantía. None si nada que hacer."""
        fails = [c for c in checks if not c.passes]
        if not fails:
            return None
        spans = {s.span_id: s for s in reinf.spans}
        changed = False
        idx = {c.id: c.idx for c in ctxs}
        order = [c.id for c in ctxs]

        def edge_of(s: SpanReinforcement) -> float:
            return st.cover_mm + max(bar(z.bar).db_mm for z in s.stirrups.values())

        def bump(sid: str, face: str, zone: str) -> None:
            nonlocal changed
            s = spans[sid]
            fbs = dict(s.top if face == "top" else s.bottom)
            lbl, n = fbs[zone].bars[0]
            new = FaceBars.of(lbl, n + 1)
            if not arrange(new, inp.b_mm, edge_of(s), st.agg_mm, st.max_layers).fits:
                return
            fbs[zone] = new
            changed = True
            if face == "top":
                spans[sid] = replace(s, top=fbs)
            else:
                spans[sid] = replace(s, bottom=fbs)
            # mismo número a ambos lados del nudo compartido
            k = idx[sid]
            if zone == "J" and k + 1 < len(order):
                bump_to(order[k + 1], face, "I", n + 1)
            if zone == "I" and k > 0:
                bump_to(order[k - 1], face, "J", n + 1)

        def bump_to(sid: str, face: str, zone: str, n_new: int) -> None:
            s = spans[sid]
            fbs = dict(s.top if face == "top" else s.bottom)
            lbl, n = fbs[zone].bars[0]
            if n < n_new:
                fbs[zone] = FaceBars.of(lbl, n_new)
                spans[sid] = replace(s, top=fbs) if face == "top" else replace(s, bottom=fbs)

        def bump_cont(face: str) -> None:
            nonlocal changed
            for sid in list(spans):
                s = spans[sid]
                cont = s.top_continuous if face == "top" else s.bottom_continuous
                lbl, n = cont.bars[0]
                newc = FaceBars.of(lbl, n + 1)
                if not arrange(newc, inp.b_mm, edge_of(s), st.agg_mm, st.max_layers).fits:
                    return
                fbs = dict(s.top if face == "top" else s.bottom)
                for z in ZONES:
                    if fbs[z].n < n + 1:
                        fbs[z] = FaceBars.of(lbl, n + 1)
                spans[sid] = (replace(s, top_continuous=newc, top=fbs) if face == "top"
                              else replace(s, bottom_continuous=newc, bottom=fbs))
                changed = True

        done_cont: set[str] = set()
        for c in fails:
            if ":" not in c.id:
                continue
            sid, cid = c.id.split(":", 1)
            parts = cid.split("-")
            if cid.startswith("BEAM-FLX-NEG-") or cid.startswith("BEAM-RHO-MIN-TOP-"):
                z = parts[-1]
                if z == "C":
                    if "top" not in done_cont:
                        bump_cont("top"); done_cont.add("top")
                else:
                    bump(sid, "top", z)
            elif cid.startswith("BEAM-FLX-POS-") or cid.startswith("BEAM-RHO-MIN-BOT-"):
                bump(sid, "bottom", parts[-1])
            elif cid.startswith("BEAM-MN-FACE-"):
                bump(sid, "bottom", parts[-1])
            elif cid.startswith("BEAM-MN-ANY-") or cid.startswith("BEAM-POS-INTO-SUPPORT"):
                face = "top" if cid.endswith("TOP") else "bottom"
                if face not in done_cont:
                    bump_cont(face); done_cont.add(face)
        if not changed:
            return None
        return BeamReinforcement(tuple(spans[s] for s in order))

    def _detailing(self, inp: BeamInput, c: _Span, sr: SpanReinforcement, st: _Settings) -> SpanDetailing:
        mat, h = inp.materials, inp.h_mm
        Ln, Ln_mm = c.Ln, c.Ln_mm
        tie = max((bar(z.bar) for z in sr.stirrups.values()), key=lambda x: x.db_mm)
        edge = st.cover_mm + tie.db_mm
        ar = lambda fb: arrange(fb, inp.b_mm, edge, st.agg_mm, st.max_layers)  # noqa: E731
        bt = bar(sr.top_continuous.bars[0][0])
        bbm = bar(sr.bottom_continuous.bars[0][0])
        arr_tc, arr_bc = ar(sr.top_continuous), ar(sr.bottom_continuous)
        d = min(h - arr_tc.centroid_mm, h - arr_bc.centroid_mm)
        top_cast = det.is_top_cast(h, arr_tc.layers[0].y_mm)
        ld_t = det.ld_bar(bt, mat, top=top_cast, favorable=arr_tc.clear_spacing_mm >= bt.db_mm).value
        ld_b = det.ld_bar(bbm, mat, top=False, favorable=arr_bc.clear_spacing_mm >= bbm.db_mm).value
        RL = st.rules
        lh_t = det.hook_length(bt, mat, RL).value
        lh_b = det.hook_length(bbm, mat, RL).value
        Lo = det.confinement_length(h, RL) if RL.lo_clause else None
        s0 = det.s0_max(RL, d, min(bt.db_mm, bbm.db_mm), tie.db_mm) if RL.s0 else None
        smax = det.s_max_general(RL, d, 0.0, inp.b_mm, mat)
        notes: list[str] = [f"Estribos: {RL.stirrup_hook}"]

        # barras inferiores adicionales de centro
        bfrom = bto = None
        if sr.bottom["C"].n > sr.bottom_continuous.n and sr.bottom_zone_i_m is not None and sr.bottom_zone_j_m is not None:
            x1, x2 = sr.bottom_zone_i_m, Ln - sr.bottom_zone_j_m
            ext = det.cutoff_extension(d, bbm.db_mm) / 1000
            _, xm = c.env.max_in(c.env.m_pos, x1, x2)
            bfrom = max(0.0, min(x1 - ext, xm - ld_b / 1000))
            bto = min(Ln, max(x2 + ext, xm + ld_b / 1000))
            bfrom = det.floor_to(bfrom, 0.05)
            bto = min(Ln, det.ceil_to(bto, 0.05))
        # adicionales inferiores en apoyos (sismo)
        blen: list[float | None] = []
        for e in ("I", "J"):
            if sr.bottom[e].n > sr.bottom_continuous.n:
                need = [min(as_needed(m, inp.b_mm, d, mat).value, _BIG) for m in c.env.m_pos]
                a = (c.env.last_above_from_left(tuple(need), sr.bottom_continuous.area_mm2, Ln / 2) if e == "I"
                     else c.env.last_above_from_right(tuple(need), sr.bottom_continuous.area_mm2, Ln / 2))
                L = max(a * 1000 + det.cutoff_extension(d, bbm.db_mm), ld_b)
                blen.append(min(det.ceil_to(L, 50.0) / 1000, Ln))
            else:
                blen.append(None)

        # zonas de traslapo de barras corridas
        zones: list[SpliceZone] = []
        lap_t = det.lap_length(bt, mat, top=top_cast, favorable=arr_tc.clear_spacing_mm >= bt.db_mm).value
        lap_b = det.lap_length(bbm, mat, top=False, favorable=arr_bc.clear_spacing_mm >= bbm.db_mm).value
        s_spl = det.splice_stirrup_s_max(RL, d)
        lo_m = (RL.lap_exclusion_h or 0.0) * h / 1000 if RL.lap_location_clause else 0.0
        lo_i = lo_m if c.sup_i.restrained else 0.0
        lo_j = lo_m if c.sup_j.restrained else 0.0
        t0 = max(lo_i, sr.top_bar_length_i_m or 0.0)
        t1 = Ln - max(lo_j, sr.top_bar_length_j_m or 0.0)
        clause = RL.lap_clause + (f", {RL.lap_location_clause}" if RL.lap_location_clause else "")
        if t1 - t0 >= lap_t / 1000:
            zones.append(SpliceZone("top", t0, t1, lap_t, s_spl.value if s_spl else None, clause))
        else:
            notes.append(f"Barras superiores corridas: no hay tramo ≥ {lap_t:.0f} mm fuera de bastones y zonas 2h; "
                         "traslapar en el vano adyacente o usar barras completas")
        b_regions = []
        if bfrom is not None:
            b_regions = [(lo_i, bfrom), (bto, Ln - lo_j)]
        else:
            b_regions = [(lo_i, Ln / 3), (2 * Ln / 3, Ln - lo_j)]
        for a0, a1 in b_regions:
            if a1 - a0 >= lap_b / 1000:
                zones.append(SpliceZone("bottom", a0, a1, lap_b, s_spl.value if s_spl else None, clause))
        if not any(zz.face == "bottom" for zz in zones):
            notes.append(f"Barras inferiores corridas: no hay tramo ≥ {lap_b:.0f} mm apto para traslapo; usar barras completas")
        return SpanDetailing(
            span_id=c.id, Lo_mm=Lo.value if Lo else None, s0_max_mm=s0.value if s0 else None, s_max_mm=smax.value,
            top_extra_length_i_m=sr.top_bar_length_i_m, top_extra_length_j_m=sr.top_bar_length_j_m,
            bottom_extra_from_m=bfrom, bottom_extra_to_m=bto,
            bottom_extra_length_i_m=blen[0], bottom_extra_length_j_m=blen[1],
            ld_top_mm=ld_t, ld_bottom_mm=ld_b, ldh_top_mm=lh_t, ldh_bottom_mm=lh_b,
            splice_zones=tuple(zones), notes=tuple(notes),
        )


BEAM_MODULE = BeamModule()
