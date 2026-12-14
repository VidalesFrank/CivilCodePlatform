"""Despiece de losas macizas: marcas de barra con longitudes y su verificación.

Una dirección (C.12.10–C.12.12): envolvente mayorada M(x) por estática con los M− de apoyo
de C.8.3.3 y dos patrones de carga del vano (wu y 0.9·qD con los M− máximos de apoyo, que
aleja el punto de inflexión); el M+ se escala al coeficiente de C.8.3.3 si éste es mayor.
Barras en grupos alternos (@ 2s) cuando el grupo continuo cumple s ≤ s_max y As,min.

Dos direcciones: losas SIN vigas ⇒ extensiones mínimas de la Fig. C.13.3.8 (C.13.3.8.1);
losas con vigas o método de coeficientes ⇒ C.12.12.3 sobre el diagrama de la franja.
Inferior: todo continuo y ≥ 150 mm dentro de los apoyos (C.12.11.1, C.13.3.8.5).

Nombres de marca (los usa check() para saber qué regla aplicar):
  una dirección: "I-cont", "I-cut", "S-start-cont", "S-start-cut", "S-end-cont", "S-end-cut"
  dos direcciones: "{x|y}{C|M}-bot", "{x|y}{C|M}-top-{start|end}-{long|short}", "{x|y}C-band-{start|end}",
                   "{x|y}C-top-cont"
"""

from __future__ import annotations

import math
from typing import Callable

from ..common.checks import cd_check, min_check, ratio_check
from ..common.development import ld_simplified, ldh
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR
from ..common.rebar import bar
from ..types import Check
from .cutoffs import (
    POS_INTO_SUPPORT_MM,
    BarMark,
    bottom_cut_requirements,
    ceil_to,
    fig_c1338_top_extensions,
    simple_support_anchorage,
    top_requirements,
)
from .inputs import OneWayReinforcement, OneWaySlabInput, TwoWayReinforcement, TwoWaySlabInput
from .oneway import coefficients_c833
from .strips import BarSpacing, s_max_flexure_one_way
from .twoway import PanelAnalysis
from .twoway_deflection import strip_diagram

INTO = POS_INTO_SUPPORT_MM / 1e3
N = 200


def _ld_mm(b: str, mat: Materials, h_mm: float, top: bool) -> float:
    # ψt = 1.3 solo si hay > 300 mm de concreto fresco bajo la barra (C.12.2.4(a))
    return ld_simplified(bar(b), mat, favorable=True, top=top and h_mm > 300.0).value


def _phi_mn(As_per_m: float, d_mm: float, mat: Materials) -> float:
    from ..common.flexure import phi_mn_rect

    return phi_mn_rect(As_per_m, 1000.0, d_mm, mat).value


# --------------------------------------------------------------------------- una dirección


def one_way_envelope(inp: OneWaySlabInput, wu: float, qD: float):
    """(xs, M_hog, M_sag, V(x)) mayorados por metro."""
    ln = inp.ln_m
    xs = [ln * i / N for i in range(N + 1)]
    if inp.span_type == "cantilever":
        hog = [wu * (ln - x) ** 2 / 2.0 for x in xs]
        return xs, hog, [0.0] * len(xs), (lambda x: wu * (ln - x))
    m = coefficients_c833(inp, wu, check_limits=False)
    Ms, Me = m.M_neg_start, m.M_neg_end
    pats = []
    for w in (wu, 0.9 * qD):
        pats.append([w * x * (ln - x) / 2.0 - Ms * (1 - x / ln) - Me * x / ln for x in xs])
    hog = [-min(p[i] for p in pats) for i in range(len(xs))]  # con signo (no recortar)
    sag = [max(p[i] for p in pats) for i in range(len(xs))]
    peak = max(sag)
    if peak > 0 and m.M_pos > peak:
        sag = [v * m.M_pos / peak if v > 0 else v for v in sag]
    Vmax = max(m.V_face_start, m.V_face_end)

    def V(x: float) -> float:
        lin = wu * (ln / 2.0 - x) + (Ms - Me) / ln
        return min(abs(lin), Vmax) if Vmax else abs(lin)

    return xs, hog, sag, V


def _half(lay: BarSpacing, smax: float, as_min: float) -> bool:
    """¿Se puede cortar barra de por medio (continuo @ 2s cumple s_max y As,min)?"""
    return 2 * lay.s_mm <= smax + 1e-9 and lay.area_per_m / 2.0 >= as_min - 1e-9


def one_way_marks(inp: OneWaySlabInput, h_mm: float, r: OneWayReinforcement, wu: float, qD: float,
                  d_bot: float, d_ts: float, d_te: float, as_min: float) -> tuple[BarMark, ...]:
    mat = inp.materials
    ln = inp.ln_m
    xs, hog, sag, V = one_way_envelope(inp, wu, qD)
    smax = s_max_flexure_one_way(h_mm).value
    phiVc = PHI_SHEAR * 0.17 * mat.lambda_ * mat.sqrt_fc * 1000.0 * d_bot / 1e3
    marks: list[BarMark] = []
    cant = inp.span_type == "cantilever"
    # inferior
    b = r.bottom
    x0, x1 = (-INTO, ln + INTO) if not cant else (0.0, ln)
    cut = None
    if not cant and _half(b, smax, as_min):
        req = bottom_cut_requirements(xs, sag, d_mm=d_bot, db_mm=bar(b.bar).db_mm,
                                      ld_mm=_ld_mm(b.bar, mat, h_mm, False),
                                      phiMn_cont=_phi_mn(b.area_per_m / 2.0, d_bot, mat))
        if req is not None:
            a, bb, _ = req
            a, bb = max(a, 0.0), min(bb, ln)
            a = math.floor(a / 0.05 + 1e-9) * 0.05
            bb = ln - ceil_to(ln - bb)
            if all(V(x) <= 2.0 / 3.0 * phiVc for x in (a, bb)) and bb - a < ln - 1e-6:
                cut = (a, bb)
    if cut:
        marks.append(BarMark("I-cont", b.bar, "bottom", f"@ {2 * b.s_mm:.0f} mm", x0, x1, "C.12.11.1", s_mm=2 * b.s_mm))
        marks.append(BarMark("I-cut", b.bar, "bottom", f"@ {2 * b.s_mm:.0f} mm (alternas)", cut[0], cut[1],
                             "C.12.10.3-5", s_mm=2 * b.s_mm))
    else:
        marks.append(BarMark("I-cont", b.bar, "bottom", f"@ {b.s_mm:.0f} mm", x0, x1, "C.12.11.1", s_mm=b.s_mm))
    # superior
    for side, lay, d_t in (("start", r.top_start, d_ts), ("end", r.top_end, d_te)):
        if lay is None:
            continue
        db = bar(lay.bar).db_mm
        ld = _ld_mm(lay.bar, mat, h_mm, True)
        exterior = (side == "start" and inp.span_type == "end") or inp.span_type == "simple"
        if cant and side == "start":
            marks.append(BarMark("S-start-cont", lay.bar, "top", f"@ {lay.s_mm:.0f} mm", -ceil_to(ld / 1e3), ln,
                                 "C.12.12.2, C.12.10.3 (extremo libre)", continues_start=True, s_mm=lay.s_mm,
                                 note="hasta el extremo libre; ≥ ld dentro del apoyo/vano posterior"))
            continue
        split = _half(lay, smax, as_min)
        reqs = top_requirements(xs, hog, side=side, ln_m=ln, d_mm=d_t, db_mm=db, ld_mm=ld,
                                phiMn_cont=_phi_mn(lay.area_per_m / 2.0, d_t, mat) if split else None)
        groups = [("cont", 2 * lay.s_mm if split else lay.s_mm)]
        if split:
            x_cut = reqs["cut"].required_m
            xx = x_cut if side == "start" else ln - x_cut
            if V(xx) <= 2.0 / 3.0 * phiVc:
                groups.append(("cut", 2 * lay.s_mm))
            else:
                groups = [("cont", lay.s_mm)]
                reqs = top_requirements(xs, hog, side=side, ln_m=ln, d_mm=d_t, db_mm=db, ld_mm=ld, phiMn_cont=None)
        for g, s in groups:
            ext = ceil_to(reqs[g].required_m)
            xf, xt = (0.0, ext) if side == "start" else (ln - ext, ln)
            marks.append(BarMark(
                f"S-{side}-{g}", lay.bar, "top", f"@ {s:.0f} mm", xf, xt, reqs[g].clause, s_mm=s,
                hook_start=exterior and side == "start", hook_end=exterior and side == "end",
                continues_start=not exterior and side == "start", continues_end=not exterior and side == "end",
                note=("gancho estándar en el apoyo exterior (C.12.5)" if exterior
                      else "continúa sobre el apoyo hacia el vano vecino")))
    return tuple(marks)


def one_way_mark_checks(inp: OneWaySlabInput, h_mm: float, r: OneWayReinforcement, marks: tuple[BarMark, ...],
                        wu: float, qD: float, d_bot: float, d_ts: float, d_te: float, Mn_bottom_kNm: float,
                        V_supports: tuple[float, float]) -> list[Check]:
    mat = inp.materials
    ln = inp.ln_m
    xs, hog, sag, V = one_way_envelope(inp, wu, qD)
    phiVc = PHI_SHEAR * 0.17 * mat.lambda_ * mat.sqrt_fc * 1000.0 * d_bot / 1e3
    by = {m.mark: m for m in marks}
    out: list[Check] = []
    cant = inp.span_type == "cantilever"
    if "I-cont" not in by:
        out.append(min_check("slab.cutoff.bottom", "C.12.11.1", "Falta la marca de refuerzo inferior continuo", 0, 1))
    else:
        mc = by["I-cont"]
        if not cant:
            for side, prov in (("start", round(-mc.x_from_m, 6)), ("end", round(mc.x_to_m - ln, 6))):
                out.append(min_check(f"slab.cutoff.bottom.{side}", "C.12.11.1",
                                     "Inferior continuo ≥ 150 mm dentro del apoyo", prov * 1e3, POS_INTO_SUPPORT_MM,
                                     unit="mm", equation=f"{prov * 1e3:.0f} ≥ 150 mm"))
        if "I-cut" in by:
            mcut = by["I-cut"]
            req = bottom_cut_requirements(xs, sag, d_mm=d_bot, db_mm=bar(mcut.bar).db_mm,
                                          ld_mm=_ld_mm(mcut.bar, mat, h_mm, False),
                                          phiMn_cont=_phi_mn(bar(mc.bar).area_mm2 * 1000.0 / (mc.s_mm or 1e9), d_bot, mat))
            if req is not None:
                a, b, eq = req
                a, b = max(a, 0.0), min(b, ln)
                out.append(ratio_check("slab.cutoff.bottom.cut.start", "C.12.10.3-4",
                                       "Inicio de barras inferiores cortadas", mcut.x_from_m, a, unit="m", equation=eq))
                out.append(min_check("slab.cutoff.bottom.cut.end", "C.12.10.3-4", "Fin de barras inferiores cortadas",
                                     mcut.x_to_m, b, unit="m", equation=eq))
            for x in (mcut.x_from_m, mcut.x_to_m):
                if 0.0 < x < ln:
                    out.append(cd_check("slab.cutoff.shear_at_cut", "C.12.10.5.1",
                                        "Corte en zona de tracción: Vu ≤ (2/3)·φVn", 2.0 / 3.0 * phiVc, V(x),
                                        unit="kN/m", equation=f"x = {x:.2f} m: Vu = {V(x):.2f} ≤ (2/3)·{phiVc:.2f}"))
    for side, lay, d_t in (("start", r.top_start, d_ts), ("end", r.top_end, d_te)):
        if lay is None:
            continue
        cont = by.get(f"S-{side}-cont")
        if cont is None:
            out.append(min_check(f"slab.cutoff.top.{side}", "C.12.12", "Falta la marca de refuerzo superior", 0, 1))
            continue
        ld = _ld_mm(lay.bar, mat, h_mm, True)
        if cant and side == "start":
            out.append(min_check("slab.cutoff.top.start.free_end", "C.12.10.3", "Superior del voladizo hasta el extremo",
                                 cont.x_to_m, ln - 0.05, unit="m"))
            out.append(min_check("slab.cutoff.top.start.anchorage", "C.12.12.2", "Anclaje del superior detrás del apoyo",
                                 -cont.x_from_m * 1e3, ld, unit="mm"))
            continue
        cut = by.get(f"S-{side}-cut")
        phi_c = _phi_mn(bar(cont.bar).area_mm2 * 1000.0 / (cont.s_mm or lay.s_mm), d_t, mat) if cut else None
        reqs = top_requirements(xs, hog, side=side, ln_m=ln, d_mm=d_t, db_mm=bar(lay.bar).db_mm, ld_mm=ld, phiMn_cont=phi_c)
        for g, mk in (("cont", cont), ("cut", cut)):
            if mk is None:
                continue
            ext = round(mk.x_to_m if side == "start" else ln - mk.x_from_m, 6)
            out.append(min_check(f"slab.cutoff.top.{side}.{g}", reqs[g].clause,
                                 f"Extensión del refuerzo superior ({g}) desde la cara", ext, reqs[g].required_m,
                                 unit="m", equation=reqs[g].equation))
        if cut is not None:
            x = cut.x_to_m if side == "start" else cut.x_from_m
            out.append(cd_check("slab.cutoff.shear_at_cut", "C.12.10.5.1", "Corte en zona de tracción: Vu ≤ (2/3)·φVn",
                                2.0 / 3.0 * phiVc, V(x), unit="kN/m",
                                equation=f"x = {x:.2f} m: Vu = {V(x):.2f} ≤ (2/3)·{phiVc:.2f}"))
    # C.12.11.3 en apoyos simples (extremos sin restricción)
    simple_ends = []
    if inp.span_type == "simple":
        simple_ends = [("start", V_supports[0]), ("end", V_supports[1])]
    elif inp.span_type == "end" and inp.exterior_support == "unrestrained":
        simple_ends = [("start", V_supports[0])]
    for side, Vs in simple_ends:
        ldb, lim = simple_support_anchorage(_ld_mm(r.bottom.bar, mat, h_mm, False), Mn_bottom_kNm, Vs)
        out.append(min_check(f"slab.anchorage.{side}", "C.12.11.3", "Desarrollo del inferior en apoyo simple: ld ≤ 1.3Mn/Vu + la",
                             lim, ldb, unit="mm", equation=f"1.3·Mn/Vu + la = 1.3·{Mn_bottom_kNm:.2f}/{Vs:.2f} (la = 0) = {lim:.0f} ≥ ld = {ldb:.0f} mm"))
    return out


# --------------------------------------------------------------------------- dos direcciones


def two_way_requirements(inp: TwoWaySlabInput, an: PanelAnalysis, d: str, s: str, side: str, lay: BarSpacing,
                         d_top: float, h_mm: float) -> dict[str, tuple[float, str]]:
    """Extensiones requeridas desde la cara: {"long": (m, cláusula), "short": ...}."""
    mat = inp.materials
    ln = an.ln[d]
    ld = _ld_mm(lay.bar, mat, h_mm, True) / 1e3
    if not inp.panel.has_beams and an.method == "ddm":
        rows = fig_c1338_top_extensions(s, ln, inp.drop_panels)  # type: ignore[arg-type]
        out = {}
        names = ("long", "short") if len(rows) == 2 else ("long",)
        for nm, (_, ext) in zip(names, rows):
            out[nm] = (max(ext, ld), f"Fig. C.13.3.8 ({ext / ln:.2f}·ln = {ext:.3f} m), ≥ ld = {ld:.3f} m")
        return out
    sm = an.strip(d, s)  # type: ignore[arg-type]
    xs, Ms = strip_diagram(sm, ln, 1.0)
    hog = [-m for m in Ms]  # con signo
    req = top_requirements(xs, hog, side=side, ln_m=ln, d_mm=d_top, db_mm=bar(lay.bar).db_mm, ld_mm=ld * 1e3,
                           phiMn_cont=None)["cont"]
    return {"long": (req.required_m, f"{req.clause}: {req.equation}")}


def two_way_marks(inp: TwoWaySlabInput, an: PanelAnalysis, r: TwoWayReinforcement, h_mm: float,
                  depth: Callable[[str, str, str], float]) -> tuple[BarMark, ...]:
    g = inp.panel
    marks: list[BarMark] = []
    for d in ("x", "y"):
        ln = an.ln[d]
        ends = g.ends(d)  # type: ignore[arg-type]
        for s in ("column", "middle"):
            sb = r.strip(d, s)  # type: ignore[arg-type]
            tag = f"{d}{'C' if s == 'column' else 'M'}"
            marks.append(BarMark(f"{tag}-bot", sb.bottom.bar, "bottom", f"@ {sb.bottom.s_mm:.0f} mm", -INTO, ln + INTO,
                                 "C.12.11.1, C.13.3.8.5", s_mm=sb.bottom.s_mm))
            for side, lay, edge in (("start", sb.top_start, ends[0]), ("end", sb.top_end, ends[1])):
                if lay is None:
                    continue
                req = two_way_requirements(inp, an, d, s, side, lay, depth(d, s, "top"), h_mm)
                exterior = edge != "continuous"
                nreq = len(req)
                for nm, (ext, clause) in req.items():
                    ext = ceil_to(ext)
                    sp = lay.s_mm * nreq
                    xf, xt = (0.0, ext) if side == "start" else (ln - ext, ln)
                    marks.append(BarMark(f"{tag}-top-{side}-{nm}", lay.bar, "top", f"@ {sp:.0f} mm", xf, xt, clause,
                                         s_mm=sp, hook_start=exterior and side == "start",
                                         hook_end=exterior and side == "end",
                                         continues_start=not exterior and side == "start",
                                         continues_end=not exterior and side == "end",
                                         note="gancho en el borde discontinuo (C.13.3.4)" if exterior else ""))
                if s == "column" and sb.band_top is not None:
                    ext = ceil_to(max(v for v, _ in req.values()))
                    xf, xt = (0.0, ext) if side == "start" else (ln - ext, ln)
                    marks.append(BarMark(f"{tag}-band-{side}", sb.band_top.bar, "top", f"@ {sb.band_top.s_mm:.0f} mm en c2+3h",
                                         xf, xt, "C.21.3.6.2", s_mm=sb.band_top.s_mm))
            if sb.top_continuous is not None:
                marks.append(BarMark(f"{tag}-top-cont", sb.top_continuous.bar, "top", f"@ {sb.top_continuous.s_mm:.0f} mm",
                                     -INTO, ln + INTO, "C.21.3.6.4", s_mm=sb.top_continuous.s_mm))
    return tuple(marks)


def two_way_mark_checks(inp: TwoWaySlabInput, an: PanelAnalysis, r: TwoWayReinforcement, marks: tuple[BarMark, ...],
                        h_mm: float, depth: Callable[[str, str, str], float]) -> list[Check]:
    by = {m.mark: m for m in marks}
    out: list[Check] = []
    g = inp.panel
    for d in ("x", "y"):
        ln = an.ln[d]
        for s in ("column", "middle"):
            sb = r.strip(d, s)  # type: ignore[arg-type]
            tag = f"{d}{'C' if s == 'column' else 'M'}"
            mb = by.get(f"{tag}-bot")
            prov = round(min(-mb.x_from_m, mb.x_to_m - ln) * 1e3, 3) if mb else 0.0
            out.append(min_check(f"slab.cutoff.{tag}.bottom", "C.12.11.1, C.13.3.8.5",
                                 "Inferior ≥ 150 mm dentro de los apoyos", prov, POS_INTO_SUPPORT_MM, unit="mm"))
            for side, lay in (("start", sb.top_start), ("end", sb.top_end)):
                if lay is None:
                    continue
                req = two_way_requirements(inp, an, d, s, side, lay, depth(d, s, "top"), h_mm)
                for nm, (ext_req, clause) in req.items():
                    mk = by.get(f"{tag}-top-{side}-{nm}")
                    ext = 0.0 if mk is None else round(mk.x_to_m if side == "start" else ln - mk.x_from_m, 6)
                    out.append(min_check(f"slab.cutoff.{tag}.top.{side}.{nm}", clause.split(":")[0].split(" (")[0],
                                         f"Extensión del superior desde la cara ({nm})", ext, ext_req, unit="m",
                                         equation=f"{ext:.3f} ≥ {ext_req:.3f} m; {clause}"))
    _ = g
    return out


def hook_note(b: str, mat: Materials) -> str:
    return f"ldh {b} = {ldh(bar(b), mat).value:.0f} mm (C.12.5): verificar en el ancho del apoyo"
