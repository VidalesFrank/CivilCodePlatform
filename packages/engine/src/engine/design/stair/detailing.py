"""Despiece de escaleras: marcas de barras, extensiones y verificaciones C.12.10–C.12.12.

x horizontal desde la CARA del apoyo inicial (x = 0) hasta la cara final (x = L).

Reglas:
- Inferior (I): todas las barras continuas; entran ≥ 150 mm en cada apoyo (C.12.11.1). En
  apoyos analizados como articulados ("pinned", "integral") se verifica C.12.11.3:
  ld ≤ 1.3·Mn/Vu + la, con la = 0 (conservador: ancho de apoyo desconocido).
- Esquina ENTRANTE del intradós (unión tramo inclinado → descanso SUPERIOR): el intradós
  forma un ángulo > 180° del lado del concreto; una barra traccionada que siga la cara
  interior tiende a salirse (empuje hacia afuera). Las barras se CRUZAN: I1 (tramo) sigue
  recta hasta ≥ ld más allá del quiebre y I2 (descanso) arranca ≥ ld antes del quiebre.
  En la unión descanso INFERIOR → tramo el intradós es convexo (ángulo < 180°): la barra
  puede doblarse siguiendo la cara (el empuje va hacia el concreto).
- Superior (S) en extremos restringidos:
  · "fixed": diagrama de compatibilidad (envolvente mayorada); extensión desde la cara
    ≥ max(x_inflexión + max(d, 12db, ln/16), ld) (C.12.12.2/3); todo el As− llega allí (no se
    cortan barras: el 1/3 de C.12.12.3 queda cubierto). Continúa sobre el apoyo ≥ ld.
  · "integral": no hay región negativa en el análisis (articulado). Se usa el diagrama de
    estática con M− = wu·ln²/24 en esa cara (misma analogía C.8.3.3 que el diseño) para el
    punto de inflexión y C.12.12.3, y además ≥ ln/4 **[EMPRESA]** (práctica usual de
    detallado de losas con C.8.3.3). Anclaje en la viga de apoyo con gancho estándar
    90° (ldh, C.12.5).
- Transversal (T): repartición en todo el ancho de la escalera, a lo largo de la longitud
  desarrollada.
Longitudes redondeadas hacia arriba a 50 mm.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..common.checks import min_check
from ..common.development import ld_simplified, ldh
from ..common.materials import Materials
from ..common.rebar import bar
from ..slab.cutoffs import POS_INTO_SUPPORT_MM, BarMark, ceil_to, simple_support_anchorage, top_requirements
from ..slab.strips import BarSpacing
from ..types import Check
from .inputs import StairInput, StairReinforcement

EMPRESA_TOP_FRACTION = 0.25  # [EMPRESA] ln/4 para acero superior de extremos "integral"


def ld_mm(b: BarSpacing, mat: Materials, h_mm: float, cover_mm: float, *, top: bool) -> float:
    """C.12.2.2. Favorable si recubrimiento ≥ db y separación libre ≥ 2db (losas)."""
    bb = bar(b.bar)
    favorable = cover_mm >= bb.db_mm and (b.s_mm - bb.db_mm) >= 2 * bb.db_mm
    concrete_below = h_mm - cover_mm - bb.db_mm
    return ld_simplified(bb, mat, favorable=favorable, top=top and concrete_below > 300.0).value


@dataclass(frozen=True)
class TopRule:
    required_m: float  # extensión desde la cara del apoyo
    clause: str
    equation: str


def top_rule(inp: StairInput, an, r: StairReinforcement, which: str, h_mm: float, cover: float) -> TopRule | None:
    cond = inp.start if which == "start" else inp.end
    lay = r.top_start if which == "start" else r.top_end
    if cond == "pinned" or lay is None:
        return None
    mat = inp.materials
    L = inp.geometry.span_m
    bb = bar(lay.bar)
    d = h_mm - cover - bb.db_mm / 2.0
    ld = ld_mm(lay, mat, h_mm, cover, top=True)
    first = next(iter(an.factored.values()))
    xs = list(first.xs)
    if cond == "fixed":
        # envolvente SIN recortar en 0: la interpolación lineal del cruce debe ver el cambio de signo
        M_hog = [max(-res.M[i] for res in an.factored.values()) for i in range(len(xs))]
        req = top_requirements(xs, M_hog, side=which, ln_m=L, d_mm=d, db_mm=bb.db_mm, ld_mm=ld, phiMn_cont=None)["cont"]
        return TopRule(req.required_m, req.clause, req.equation)
    # integral: estática con M− = wu·ln²/24 en esa cara (envolvente de combinaciones)
    best: TopRule | None = None
    for name, res in an.factored.items():
        w = an.w_eq[name]
        M0 = w * L**2 / 24.0
        if which == "start":
            M = [res.M[i] - M0 * (1 - x / L) for i, x in enumerate(xs)]
        else:
            M = [res.M[i] - M0 * x / L for i, x in enumerate(xs)]
        M_hog = [-m for m in M]  # sin recortar en 0 (cruce interpolado exacto)
        req = top_requirements(xs, M_hog, side=which, ln_m=L, d_mm=d, db_mm=bb.db_mm, ld_mm=ld, phiMn_cont=None)["cont"]
        emp = EMPRESA_TOP_FRACTION * L
        val = max(req.required_m, emp)
        tr = TopRule(val, req.clause + ", [EMPRESA] ln/4",
                     f"{name}: M− = wu·ln²/24 = {M0:.2f} kN·m; {req.equation}; ≥ ln/4 = {emp:.3f} m [EMPRESA]")
        if best is None or tr.required_m > best.required_m:
            best = tr
    return best


def _developed(inp: StairInput, x0: float, x1: float) -> float:
    """Longitud real de una barra que sigue la losa entre x0 y x1 (horizontales)."""
    g = inp.geometry
    a, b = g.landing_bottom_m, g.landing_bottom_m + g.flight
    inside = max(0.0, min(x1, b) - max(x0, a))
    return (x1 - x0) - inside + inside / g.cos_theta


def kink_x(inp: StairInput) -> float | None:
    """Quiebre con esquina entrante en el intradós (tramo → descanso superior)."""
    g = inp.geometry
    return g.landing_bottom_m + g.flight if g.landing_top_m > 0 else None


def make_marks(inp: StairInput, an, r: StairReinforcement, h_mm: float, cover: float) -> tuple[BarMark, ...]:
    mat = inp.materials
    g = inp.geometry
    L = g.span_m
    e = POS_INTO_SUPPORT_MM / 1e3
    marks: list[BarMark] = []
    xk = kink_x(inp)
    ldb = ceil_to(ld_mm(r.bottom, mat, h_mm, cover, top=False) / 1e3)
    bq = f"@ {r.bottom.s_mm:.0f} mm"
    if xk is None:
        marks.append(BarMark("I1", r.bottom.bar, "bottom", bq, -e, L + e, "C.12.11.1", s_mm=r.bottom.s_mm,
                             note=f"continua, {POS_INTO_SUPPORT_MM:.0f} mm dentro de cada apoyo; "
                                  f"long. desarrollada = {_developed(inp, -e, L + e):.2f} m"))
    else:
        a_end = xk + ldb  # si supera L + 150 mm, la barra entra más en el apoyo final
        marks.append(BarMark("I1", r.bottom.bar, "bottom", bq, -e, a_end, "C.12.11.1, C.12.10.4", s_mm=r.bottom.s_mm,
                             note=f"tramo: recta ≥ ld = {ldb:.2f} m más allá del quiebre entrante (x = {xk:.2f}); "
                                  f"long. desarrollada = {_developed(inp, -e, a_end):.2f} m"))
        b_start = xk - ldb
        marks.append(BarMark("I2", r.bottom.bar, "bottom", bq, b_start, L + e, "C.12.11.1, C.12.10.4", s_mm=r.bottom.s_mm,
                             note=f"descanso: arranca ld = {ldb:.2f} m antes del quiebre y cruza I1 (no seguir la cara "
                                  f"interior); long. desarrollada = {_developed(inp, b_start, L + e):.2f} m"))
    for which, lay, name in (("start", r.top_start, "S1"), ("end", r.top_end, "S2")):
        rule = top_rule(inp, an, r, which, h_mm, cover)
        if rule is None or lay is None:
            continue
        ext = ceil_to(rule.required_m)
        cond = inp.start if which == "start" else inp.end
        bb = bar(lay.bar)
        if cond == "fixed":
            emb = ceil_to(ld_mm(lay, mat, h_mm, cover, top=True) / 1e3)
            anc = f"continúa sobre el apoyo ≥ ld = {emb:.2f} m"
            hook = False
        else:
            emb = ceil_to(ldh(bb, mat).value / 1e3)
            anc = f"gancho estándar 90° en la viga de apoyo, ldh = {emb:.2f} m (C.12.5)"
            hook = True
        if which == "start":
            x0, x1 = -emb, ext
        else:
            x0, x1 = L - ext, L + emb
        marks.append(BarMark(name, lay.bar, "top", f"@ {lay.s_mm:.0f} mm", x0, x1, rule.clause,
                             hook_start=hook and which == "start", hook_end=hook and which == "end",
                             continues_start=cond == "fixed" and which == "start",
                             continues_end=cond == "fixed" and which == "end", s_mm=lay.s_mm,
                             note=f"extensión desde la cara {ext:.2f} m; {anc}; "
                                  f"long. desarrollada = {_developed(inp, x0, x1):.2f} m"))
    width = g.b_m - 2 * cover / 1e3
    marks.append(BarMark("T1", r.transverse.bar, "bottom", f"@ {r.transverse.s_mm:.0f} mm", 0.0, ceil_to(width),
                         "C.7.12.2", s_mm=r.transverse.s_mm,
                         note=f"repartición transversal de {ceil_to(width):.2f} m (ancho − 2·rec) a lo largo de "
                              f"{g.developed_m:.2f} m desarrollados"))
    return tuple(marks)


def anchorage_checks(inp: StairInput, an, r: StairReinforcement, h_mm: float, cover: float) -> list[Check]:
    """C.12.11.3 en apoyos analizados como simples ("pinned" e "integral")."""
    mat = inp.materials
    b_mm = inp.geometry.b_m * 1e3
    bb = bar(r.bottom.bar)
    d = h_mm - cover - bb.db_mm / 2.0
    As = r.bottom.area_in(b_mm)
    a = As * mat.fy_MPa / (0.85 * mat.fc_MPa * b_mm)
    Mn = As * mat.fy_MPa * (d - a / 2.0) / 1e6
    ld = ld_mm(r.bottom, mat, h_mm, cover, top=False)
    out = []
    for which in ("start", "end"):
        cond = inp.start if which == "start" else inp.end
        if cond == "fixed":
            continue
        Vu = max(abs(res.R_A if which == "start" else res.R_B) for res in an.factored.values())
        ld_, cap = simple_support_anchorage(ld, Mn, Vu)
        out.append(min_check(f"stair.anchorage.{which}", "C.12.11.3", f"Anclaje del inferior en apoyo simple ({which})",
                             cap, ld_, unit="mm",
                             equation=f"1.3·Mn/Vu + la = 1.3·{Mn:.2f}/{Vu:.2f} + 0 = {cap:.0f} mm ≥ ld = {ld_:.0f} mm"))
    return out


def cutoff_checks(inp: StairInput, an, r: StairReinforcement, h_mm: float, cover: float) -> list[Check]:
    """Verifica las marcas dadas (`r.marks`)."""
    assert r.marks is not None
    L = inp.geometry.span_m
    e = POS_INTO_SUPPORT_MM / 1e3
    out: list[Check] = []
    bottoms = [m for m in r.marks if m.layer == "bottom" and m.mark != "T1" and m.bar == r.bottom.bar]
    tops = [m for m in r.marks if m.layer == "top"]
    s_in = round(max((-m.x_from_m for m in bottoms), default=0.0), 6)
    e_in = round(max((m.x_to_m - L for m in bottoms), default=0.0), 6)
    out.append(min_check("stair.cutoff.bottom.start", "C.12.11.1", "Inferior dentro del apoyo inicial",
                         s_in * 1e3, POS_INTO_SUPPORT_MM, unit="mm", equation=f"{s_in * 1e3:.0f} ≥ 150 mm"))
    out.append(min_check("stair.cutoff.bottom.end", "C.12.11.1", "Inferior dentro del apoyo final",
                         e_in * 1e3, POS_INTO_SUPPORT_MM, unit="mm", equation=f"{e_in * 1e3:.0f} ≥ 150 mm"))
    xk = kink_x(inp)
    if xk is not None:
        ldb = ld_mm(r.bottom, inp.materials, h_mm, cover, top=False) / 1e3
        A = [i for i, m in enumerate(bottoms) if m.x_from_m < xk and m.x_to_m >= xk + ldb - 1e-9]
        B = [i for i, m in enumerate(bottoms) if m.x_to_m > xk and m.x_from_m <= xk - ldb + 1e-9]
        # dos marcas DISTINTAS que se cruzan (una sola barra doblada por la cara interior no vale)
        n_ok = 2.0 if any(i != j for i in A for j in B) else (1.0 if A or B else 0.0)
        out.append(min_check("stair.cutoff.kink", "C.12.10.4, C.12.1",
                             "Esquina entrante tramo/descanso: barras inferiores cruzadas ≥ ld (no seguir la cara interior)",
                             n_ok, 2.0, equation=f"marcas que cruzan el quiebre x = {xk:.2f} m con ≥ ld = {ldb:.2f} m: {n_ok:.0f} de 2"))
    for which in ("start", "end"):
        rule = top_rule(inp, an, r, which, h_mm, cover)
        if rule is None:
            continue
        if which == "start":
            ext = max((m.x_to_m for m in tops if m.x_from_m <= 0.0), default=0.0)
        else:
            ext = max((L - m.x_from_m for m in tops if m.x_to_m >= L), default=0.0)
        out.append(min_check(f"stair.cutoff.top.{which}", f"C.12.10–C.12.12 ({rule.clause})",
                             f"Extensión del acero superior desde la cara ({which})", ext, rule.required_m, unit="m",
                             equation=f"extensión = {ext:.3f} m ≥ {rule.required_m:.3f} m; {rule.equation}"))
    return out
