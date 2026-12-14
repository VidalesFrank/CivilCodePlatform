"""Despiece de nervios en una dirección — NSR-10 C.12.10–C.12.12 (y C.12.5 en apoyos exteriores).

design(): propone marcas por nervio (`BarMark`, x medido desde la CARA del apoyo i):
- Inferior: grupo continuo ≥ 1/3 (vano simple) ó 1/4 (continuo) del As+ (C.12.11.1), ≥ 1 barra
  (≥ 2 en DES con nervio que llega a columnas, C.21.13.3 → C.21.5.2.1), de cara a cara + 150 mm
  dentro de cada apoyo. Si hay ≥ 2 barras, las demás se cortan donde φMn(continuo) basta
  + max(d, 12db) y ≥ ld a cada lado del M+ máximo (C.12.10.3/4), solo si Vu ≤ (2/3)φVn en el
  corte (C.12.10.5.1); si no, también corren de apoyo a apoyo.
- Superior en cada apoyo: ≥ 1/3 (≥ 1 barra) más allá del punto de inflexión
  + max(d, 12db, ln/16) y ≥ ld (C.12.12.2/3); el resto se corta en el punto teórico
  + max(d, 12db), ≥ ld, con C.12.10.5.1 (si no cumple, se prolonga como el grupo largo).
  `top_continuous` barras corren todo el tramo.
- Voladizo: superior hasta el extremo libre (excepción de C.12.10.3), con ld dentro del apoyo.
- Apoyo exterior (`exterior_i/j`): superior con gancho estándar dentro del apoyo; ldh (C.12.5)
  ≤ ancho disponible. Apoyo sin momento negativo: C.12.11.3 (ld ≤ 1.3Mn/Vu + la).

Longitudes redondeadas hacia arriba a 50 mm. ld por C.12.2.2 (condición favorable si el
recubrimiento libre ≥ db; ψt = 1.3 para barras superiores con > 300 mm de concreto debajo).
La envolvente M(x) es la de las combinaciones mayoradas entre caras, SIN redistribución.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from ..common.checks import cd_check, min_check, ratio_check
from ..common.development import ld_simplified, ldh
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR
from ..common.rebar import Bar, bar
from ..common.shear import vs
from ..slab.cutoffs import (
    POS_INTO_SUPPORT_MM,
    BarMark,
    bottom_cut_requirements,
    ceil_to,
    simple_support_anchorage,
    top_requirements,
)
from ..types import Check, DemandSet, TraceStep
from .demands import combo_series, interp
from .flexure import phi_mn
from .inputs import JoistGeometry, RibBars, Stirrups
from .shear import vc_joist

ROUND_M = 0.05


@dataclass(frozen=True)
class Envelope:
    xs: list[float]  # m desde la cara i
    M_hog: list[float]  # envolvente de −M (negativa donde no hay momento negativo)
    M_sag: list[float]  # envolvente de M
    V: list[float]  # |V| máximo
    ln: float


def envelope(g: JoistGeometry, demands: DemandSet, combos: tuple[str, ...]) -> Envelope:
    xi, xj = g.x_i, g.x_j
    series = [combo_series(demands, c) for c in combos]
    pts = {xi, xj}
    for xs, _, _ in series:
        pts |= {x for x in xs if xi - 1e-9 <= x <= xj + 1e-9}
    xs_all = sorted(pts)
    hog, sag, vv = [], [], []
    for x in xs_all:
        ms = [interp(xs, m, x) for xs, m, _ in series]
        vs_ = [abs(interp(xs, v, x)) for xs, _, v in series]
        # SIN recortar en 0: el cruce por cero (punto de inflexión) se interpola bien
        hog.append(max(-m for m in ms))
        sag.append(max(ms))
        vv.append(max(vs_))
    return Envelope([x - xi for x in xs_all], hog, sag, vv, xj - xi)


@dataclass(frozen=True)
class Ctx:
    """Datos de sección para el despiece (mm, MPa)."""

    g: JoistGeometry
    mat: Materials
    bw: float
    h: float
    hf: float
    be: float | None
    cover: float
    d_top_i: float
    d_top_j: float
    d_bot: float
    bonus: bool
    rib: RibBars


def n_of(m: BarMark) -> int:
    return m.n if getattr(m, "n", None) is not None else int(m.quantity.split()[0])


def _ld(b: Bar, c: Ctx, top: bool) -> float:
    below = c.h - c.cover - b.db_mm if top else 0.0
    return ld_simplified(b, c.mat, favorable=c.cover >= b.db_mm, top=top and below > 300.0).value


def _phiVn(c: Ctx, env: Envelope, x: float) -> float:
    st: Stirrups | None = c.rib.stirrups_i if x <= env.ln / 2 else c.rib.stirrups_j
    d = c.d_top_i if x <= env.ln / 2 else c.d_top_j
    Vs = vs(st.Av_mm2, st.s_m * 1e3, d, c.mat).value if st else 0.0
    return PHI_SHEAR * (vc_joist(c.bw, d, c.mat, c.bonus) + Vs)


def _Vu(env: Envelope, x: float) -> float:
    return interp(env.xs, env.V, x)


def _single(zone: dict[str, int]) -> tuple[Bar, int] | None:
    if not zone:
        return None
    lbl = max(zone, key=lambda k: bar(k).area_mm2)
    return bar(lbl), sum(zone.values())


def _top_extent(c: Ctx, side: Literal["i", "j"]) -> tuple[float, bool, str]:
    """(x de inicio dentro del apoyo medido desde la cara, gancho, nota) para barras superiores."""
    half = c.g.support_i_m if side == "i" else c.g.support_j_m
    exterior = c.g.exterior_i if side == "i" else c.g.exterior_j
    if exterior:
        return 2.0 * half - c.cover / 1e3, True, "gancho estándar 90° en el apoyo exterior (C.12.5)"
    return 2.0 * half, False, "continúa sobre el apoyo hacia el vano vecino"


def plan_marks(c: Ctx, env: Envelope, top_continuous_min: int) -> tuple[tuple[BarMark, ...], list[TraceStep]]:
    g, rib, ln = c.g, c.rib, env.ln
    marks: list[BarMark] = []
    trace: list[TraceStep] = []
    # ----------------------------------------------------------------- inferior
    sb = _single(rib.bottom)
    if sb:
        b, n = sb
        frac = 1 / 3 if g.continuity == "simple" else 1 / 4
        n_c = max(math.ceil(n * frac - 1e-9), 1, top_continuous_min if top_continuous_min else 0)
        n_c = min(n_c, n)
        x_end = ln - c.cover / 1e3 if g.cantilever else ln + POS_INTO_SUPPORT_MM / 1e3
        cut = None
        if n_c < n and not g.cantilever:
            pm = phi_mn(n_c * b.area_mm2, c.d_bot, c.mat, bw=c.bw, bf=c.be, hf=c.hf).phiMn
            req = bottom_cut_requirements(env.xs, env.M_sag, d_mm=c.d_bot, db_mm=b.db_mm,
                                          ld_mm=_ld(b, c, False), phiMn_cont=pm)
            if req is not None:
                a = math.floor(req[0] / ROUND_M + 1e-9) * ROUND_M
                bb = ceil_to(req[1], ROUND_M)
                ok = 0 < a and bb < ln and all(_Vu(env, x) <= 2 / 3 * _phiVn(c, env, x) for x in (a, bb))
                trace.append(TraceStep("Corte de barras inferiores", "C.12.10.3-5", req[2],
                                       f"[{a:.2f}, {bb:.2f}] m" + ("" if ok else " ⇒ no se cortan (C.12.10.5)")))
                if ok:
                    cut = (a, bb)
        if cut is None:
            n_c = n
        marks.append(BarMark("I1", b.label, "bottom", f"{n_c} por nervio", -POS_INTO_SUPPORT_MM / 1e3, x_end,
                             "C.12.11.1", n=n_c, note="continua de apoyo a apoyo, 150 mm dentro de cada apoyo"))
        if cut:
            marks.append(BarMark("I2", b.label, "bottom", f"{n - n_c} por nervio", cut[0], cut[1], "C.12.10.3-4",
                                 n=n - n_c))
    # ----------------------------------------------------------------- superior
    k = rib.top_continuous
    zones = [("i", rib.top_i, c.d_top_i)] + ([] if g.cantilever else [("j", rib.top_j, c.d_top_j)])
    if k > 0:
        sizes = [bar(z) for _, zone, _ in zones for z in zone]
        bk = min(sizes, key=lambda x: x.area_mm2) if sizes else bar("#4")
        xs_i, hk_i, _ = _top_extent(c, "i")
        xs_j, hk_j, _ = _top_extent(c, "j")
        marks.append(BarMark("S0", bk.label, "top", f"{k} por nervio", -xs_i, ln + xs_j, "C.21.13.3, C.21.5.2.1",
                             hook_start=hk_i, hook_end=hk_j, continues_start=not hk_i, continues_end=not hk_j,
                             n=k, note="superior continuo en todo el tramo"))
    for side, zone, d in zones:
        st = _single(zone)
        if not st:
            continue
        b, n = st
        n_rest = n - k
        if n_rest <= 0:
            continue
        ld = _ld(b, c, True)
        n_long = max(math.ceil(n / 3 - 1e-9) - k, 0)  # las continuas cuentan en el 1/3
        if n_long == 0 and k == 0:
            n_long = 1
        n_cut = n_rest - n_long
        pm_cont = None
        if n_cut > 0:
            pm_cont = phi_mn((n_long + k) * b.area_mm2, d, c.mat, bw=c.bw).phiMn
        rules = top_requirements(env.xs, env.M_hog, side="start" if side == "i" else "end", ln_m=ln, d_mm=d,
                                 db_mm=b.db_mm, ld_mm=ld, phiMn_cont=pm_cont)
        x_in, hook, note = _top_extent(c, side)  # type: ignore[arg-type]
        if g.cantilever:
            x_in = max(x_in, ld / 1e3)
            note = "se ancla ≥ ld dentro del apoyo / vano posterior"
        groups = []
        long_ext = min(ceil_to(rules["cont"].required_m, ROUND_M), ln - c.cover / 1e3) if g.cantilever \
            else ceil_to(rules["cont"].required_m, ROUND_M)
        if n_long > 0:
            groups.append((n_long, long_ext, rules["cont"]))
        if n_cut > 0:
            ext = ceil_to(rules["cut"].required_m, ROUND_M)
            x_abs = ext if side == "i" else ln - ext
            if _Vu(env, x_abs) > 2 / 3 * _phiVn(c, env, x_abs) and ext < long_ext:
                trace.append(TraceStep(f"Corte superior {side}", "C.12.10.5.1",
                                       f"Vu({x_abs:.2f}) > (2/3)φVn", "se prolonga como el grupo largo"))
                ext = long_ext
            groups.append((n_cut, ext, rules["cut"]))
        for idx, (nn, ext, rule) in enumerate(groups, 1):
            name = f"S{side}{idx}"
            if side == "i":
                xf, xt, hs, he, cs, ce = -x_in, ext, hook, False, not hook, False
            else:
                xf, xt, hs, he, cs, ce = ln - ext, ln + x_in, False, hook, False, not hook
            marks.append(BarMark(name, b.label, "top", f"{nn} por nervio", xf, xt, rule.clause,
                                 hook_start=hs, hook_end=he, continues_start=cs, continues_end=ce, n=nn, note=note))
            trace.append(TraceStep(f"Despiece {name}", rule.clause, rule.equation, f"extensión {ext:.2f} m desde la cara"))
    return tuple(marks), trace


# --------------------------------------------------------------------------- verificación


def _reach(m: BarMark, side: str, ln: float) -> float:
    """Extensión desde la cara del apoyo `side` hacia el vano."""
    return m.x_to_m if side == "i" else ln - m.x_from_m


def _at_support(m: BarMark, side: str, ln: float) -> bool:
    return m.x_from_m <= 1e-6 if side == "i" else m.x_to_m >= ln - 1e-6


def cutoff_checks(c: Ctx, env: Envelope, marks: tuple[BarMark, ...]) -> list[Check]:
    g, ln = c.g, env.ln
    out: list[Check] = []
    # ----------------------------------------------------------------- superior
    sides = ["i"] if g.cantilever else ["i", "j"]
    for side in sides:
        tops = [m for m in marks if m.layer == "top" and _at_support(m, side, ln)]
        M_face = env.M_hog[0] if side == "i" else env.M_hog[-1]
        if not tops:
            if M_face > 1e-6:
                out.append(min_check(f"joist.cutoff.top.{side}", "C.12.12", "Despiece: falta refuerzo superior",
                                     0.0, 1.0))
            continue
        d = c.d_top_i if side == "i" else c.d_top_j
        b = max((bar(m.bar) for m in tops), key=lambda x: x.db_mm)
        ld = _ld(b, c, True)
        As_tot = sum(n_of(m) * bar(m.bar).area_mm2 for m in tops)
        rules = top_requirements(env.xs, env.M_hog, side="start" if side == "i" else "end", ln_m=ln, d_mm=d,
                                 db_mm=b.db_mm, ld_mm=ld, phiMn_cont=None)
        need_ip = rules["cont"].required_m
        if g.cantilever:
            need_ip = min(need_ip, ln - c.cover / 1e3)
        As_far = sum(n_of(m) * bar(m.bar).area_mm2 for m in tops if _reach(m, side, ln) >= need_ip - 1e-6)
        out.append(min_check(f"joist.cutoff.top.{side}.inflection", "C.12.12.3",
                             f"≥ 1/3 del As− del apoyo {side} más allá del punto de inflexión", As_far, As_tot / 3.0,
                             unit="mm²", equation=f"{rules['cont'].equation}; As que llega = {As_far:.0f} ≥ {As_tot:.0f}/3"))
        rmin = min(_reach(m, side, ln) for m in tops)
        out.append(min_check(f"joist.cutoff.top.{side}.ld", "C.12.12.2", f"Desarrollo del As− desde la cara {side}",
                             rmin * 1e3, ld, unit="mm", equation=f"extensión mínima = {rmin * 1e3:.0f} ≥ ld = {ld:.0f} mm"))
        # grupos cortados: el grupo siguiente (más largo) es el que continúa
        reaches = sorted({round(_reach(m, side, ln), 6) for m in tops})
        for r in reaches[:-1]:
            longer = [m for m in tops if _reach(m, side, ln) > r + 1e-6]
            As_l = sum(n_of(m) * bar(m.bar).area_mm2 for m in longer)
            pm = phi_mn(As_l, d, c.mat, bw=c.bw).phiMn
            rr = top_requirements(env.xs, env.M_hog, side="start" if side == "i" else "end", ln_m=ln, d_mm=d,
                                  db_mm=b.db_mm, ld_mm=ld, phiMn_cont=pm)
            out.append(min_check(f"joist.cutoff.top.{side}.cut", "C.12.10.3, C.12.10.4",
                                 f"Punto de corte superior {side} (barras de {r:.2f} m)", r * 1e3,
                                 rr["cut"].required_m * 1e3, unit="mm", equation=rr["cut"].equation))
            out.append(min_check(f"joist.cutoff.top.{side}.continuing", "C.12.10.4",
                                 f"Barras que continúan: ld más allá del punto teórico ({side})",
                                 min(_reach(m, side, ln) for m in longer) * 1e3,
                                 (rr["theoretical"].required_m * 1e3 + ld), unit="mm"))
            x_abs = r if side == "i" else ln - r
            if r < rules["cont"].required_m - 1e-6 and interp(env.xs, env.M_hog, x_abs) > 0:
                Vu, lim = _Vu(env, x_abs), 2 / 3 * _phiVn(c, env, x_abs)
                out.append(cd_check(f"joist.cutoff.top.{side}.shear", "C.12.10.5.1",
                                    "Corte en zona de tracción: Vu ≤ (2/3)φVn", lim, Vu, umbral=1.0, unit="kN",
                                    equation=f"(2/3)φVn = {lim:.2f} ≥ Vu = {Vu:.2f} kN en x = {x_abs:.2f} m"))
        # apoyo exterior con gancho
        ext = g.exterior_i if side == "i" else g.exterior_j
        if ext:
            half = g.support_i_m if side == "i" else g.support_j_m
            avail = 2 * half * 1e3 - c.cover
            req = ldh(b, c.mat).value
            out.append(min_check(f"joist.anchorage.top.{side}", "C.12.5, C.12.12.1",
                                 f"Anclaje con gancho del As− en el apoyo exterior {side}", avail, req, unit="mm",
                                 equation=f"disponible = 2·{half * 1e3:.0f} − {c.cover:.0f} = {avail:.0f} ≥ ldh = {req:.0f} mm"))
    # ----------------------------------------------------------------- inferior
    bots = [m for m in marks if m.layer == "bottom"]
    if not bots or g.cantilever:
        return out
    As_tot = sum(n_of(m) * bar(m.bar).area_mm2 for m in bots)
    into = POS_INTO_SUPPORT_MM / 1e3 - 1e-6
    conts = [m for m in bots if m.x_from_m <= -into and m.x_to_m >= ln + into]
    As_c = sum(n_of(m) * bar(m.bar).area_mm2 for m in conts)
    frac = 1 / 3 if g.continuity == "simple" else 1 / 4
    out.append(min_check("joist.cutoff.bottom.support", "C.12.11.1",
                         f"≥ {'1/3' if frac > 0.3 else '1/4'} del As+ entra 150 mm en los apoyos", As_c, frac * As_tot,
                         unit="mm²", equation=f"As continuo = {As_c:.0f} ≥ {frac:.3f}·{As_tot:.0f}"))
    b = max((bar(m.bar) for m in bots), key=lambda x: x.db_mm)
    ld = _ld(b, c, False)
    pm = phi_mn(As_c, c.d_bot, c.mat, bw=c.bw, bf=c.be, hf=c.hf).phiMn
    req = bottom_cut_requirements(env.xs, env.M_sag, d_mm=c.d_bot, db_mm=b.db_mm, ld_mm=ld, phiMn_cont=pm)
    for m in bots:
        if m in conts:
            continue
        if req is None:
            continue
        a, bb, eq = req
        deficit = max(m.x_from_m - a, bb - m.x_to_m, 0.0) * 1e3
        out.append(ratio_check(f"joist.cutoff.bottom.{m.mark}", "C.12.10.3, C.12.10.4",
                               f"Barras inferiores cortadas {m.mark}: cubren el tramo requerido (déficit)", deficit, 0.0,
                               unit="mm", equation=eq + f"; marca [{m.x_from_m:.2f}, {m.x_to_m:.2f}] m"))
        for x in (m.x_from_m, m.x_to_m):
            Vu, lim = _Vu(env, x), 2 / 3 * _phiVn(c, env, x)
            out.append(cd_check(f"joist.cutoff.bottom.{m.mark}.shear", "C.12.10.5.1",
                                "Corte inferior en zona de tracción: Vu ≤ (2/3)φVn", lim, Vu, umbral=1.0, unit="kN",
                                equation=f"(2/3)φVn = {lim:.2f} ≥ Vu = {Vu:.2f} kN en x = {x:.2f} m"))
    # C.12.11.3: apoyos sin momento negativo (apoyo simple)
    for side, Mf, half in (("i", env.M_hog[0], g.support_i_m), ("j", env.M_hog[-1], g.support_j_m)):
        if Mf > 1e-6:
            continue
        Vu = env.V[0] if side == "i" else env.V[-1]
        Mn = phi_mn(As_c, c.d_bot, c.mat, bw=c.bw, bf=c.be, hf=c.hf).Mn
        la = max(POS_INTO_SUPPORT_MM - half * 1e3, 0.0)
        ldv, cap = simple_support_anchorage(ld, Mn, Vu, la)
        out.append(min_check(f"joist.anchorage.bottom.{side}", "C.12.11.3",
                             f"Desarrollo del As+ en apoyo simple {side}: ld ≤ 1.3Mn/Vu + la", cap, ldv, unit="mm",
                             equation=f"1.3·{Mn:.2f}/{Vu:.2f}·1e3 + {la:.0f} = {cap:.0f} ≥ ld = {ldv:.0f} mm"))
    return out
