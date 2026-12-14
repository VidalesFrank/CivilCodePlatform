"""design() / check() de zapatas aisladas — NSR-10 C.15 (+ C.10, C.11, C.12) y H.4.

Flujo:
- Combinaciones de SERVICIO → suelo (presión, contacto, equilibrio, deslizamiento) con
  pesos de zapata + pedestal + relleno (C.15.2.2).
- Combinaciones MAYORADAS → diseño estructural (C.15.2.1) con la presión neta producida
  solo por las cargas de la columna (el peso propio y el relleno, uniformes, se equilibran
  con su propia reacción y no producen cortante ni flexión).

design(): (1) planta B×L con pasos de 50 mm hasta que todas las combinaciones de servicio
cumplan q ≤ q_adm, contacto mínimo y equilibrio (voladizos iguales, o L/B fijo; posición
excéntrica por linderos o centrando la resultante de una combinación); (2) espesor h en
pasos de 50 mm desde el mínimo de C.15.7 hasta que exista una parrilla que cumpla TODAS las
verificaciones estructurales con C/D ≥ 1.0 (el diseño no usa la tolerancia del umbral);
(3) parrilla de mínimo peso entre las barras permitidas (recta antes que con gancho);
(4) se repite (1)-(3) hasta que h no cambie, porque el peso propio depende de h.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from ..common.checks import cd_check, ratio_check
from ..common.flexure import rho_temperature
from ..common.rebar import Bar, bar, bars
from ..types import Check, Demand, DemandSet, DesignOptions, DesignResult, Dissipation, ElementType, TraceStep
from .detailing import (
    band_geometry,
    bearing_check,
    development_check,
    direction_layout,
    dmin_check,
    layer_depths_mm,
    spacing_checks,
)
from .flexure import (
    as_min_check,
    as_min_mm2,
    as_required_mm2,
    band_check,
    band_factor,
    face_moments,
    flexure_check,
    short_direction,
    width_for,
)
from .inputs import (
    ColumnShape,
    DirectionBars,
    Dowels,
    FootingDesign,
    FootingGeometry,
    FootingInput,
    FootingReinforcement,
)
from . import levels
from .punching import punching_check
from .shear import one_way_check
from .soil import BaseActions, PressureField, base_actions, self_weights, soil_checks_for, solve_pressure

VERSION = "0.1.0"
DEFAULT_BARS = ("#4", "#5", "#6", "#7", "#8")
SOIL_IDS = ("FTG-EQ", "FTG-BRG", "FTG-CONTACT", "FTG-SLIDE")
# No dependen de h ni de la parrilla (p. ej. la proyección de dovelas en DES exige la luz de la columna):
# se reportan pero no gobiernan la búsqueda de espesor.
NON_SIZING_IDS = (*SOIL_IDS, "FTG-SPLICE")


# --------------------------------------------------------------------------- utilidades


def split_demands(inp: FootingInput, demands: DemandSet) -> tuple[list[Demand], list[Demand]]:
    """Separa servicio / mayoradas. Nunca inventa cargas: lo que falte o sobre es error."""
    if not inp.service_combos:
        raise ValueError("Faltan combinaciones de SERVICIO (necesarias para el suelo, C.15.2.2)")
    if not inp.factored_combos:
        raise ValueError("Faltan combinaciones MAYORADAS (necesarias para el diseño, C.15.2.1)")
    names = set(demands.combos)
    missing = (set(inp.service_combos) | set(inp.factored_combos)) - names
    if missing:
        raise ValueError(f"Combinaciones sin demandas en el DemandSet: {sorted(missing)}")
    extra = names - set(inp.service_combos) - set(inp.factored_combos)
    if extra:
        raise ValueError(f"Combinaciones sin clasificar (servicio/mayorada): {sorted(extra)}")
    svc = [d for d in demands.demands if d.combo in inp.service_combos]
    fac = [d for d in demands.demands if d.combo in inp.factored_combos]
    return svc, fac


def _margin(c: Check) -> float:
    if c.kind == "cd":
        return c.value / c.limit if c.limit else c.value
    return c.limit / c.value if c.value else math.inf


def govern(checks: list[Check]) -> list[Check]:
    """La peor verificación por id, conservando el orden de aparición."""
    best: dict[str, Check] = {}
    for c in checks:
        if c.id not in best or _margin(c) < _margin(best[c.id]):
            best[c.id] = c
    return list(best.values())


def _ceil_step(x: float, step: float) -> float:
    return round(math.ceil(x / step - 1e-9) * step, 6)


# --------------------------------------------------------------------------- análisis por geometría


@dataclass
class Analysis:
    """Todo lo que depende solo de la geometría (no del refuerzo)."""

    inp: FootingInput
    g: FootingGeometry
    soil_checks: list[Check]
    service_acts: list[tuple[BaseActions, PressureField | None]]
    factored: list[tuple[BaseActions, PressureField | None]]
    Mu: dict[str, tuple[float, str]]  # dirección → (Mu máx, combo)
    Pu: tuple[float, str]
    eq_checks: list[Check]
    Pu_min: float = 0.0
    uplift: tuple[float, str] = (0.0, "")  # (T = −Pu máx, combo)
    col_bars_compression: bool = False  # todas las barras de la columna a compresión en toda combinación

    @classmethod
    def build(cls, inp: FootingInput, g: FootingGeometry, svc: list[Demand], fac: list[Demand],
              company: dict[str, object]) -> Analysis:
        soil: list[Check] = []
        sacts = []
        for d in svc:
            cks, act, fld = soil_checks_for(d, inp, g, company)
            soil += cks
            sacts.append((act, fld))
        facts = []
        eqc: list[Check] = []
        uplift = (0.0, "")
        for d in fac:
            act = base_actions(d, inp, g, with_weight=False)
            if act.N <= 0:  # levantamiento: lo resiste 0.9·(peso de zapata + pedestal + relleno), B.2.4-7
                W = self_weights(inp, g)[0]
                T = -act.N
                eqc.append(cd_check(
                    "FTG-UPLIFT", "B.2.4-7, C.15.2.1", "Levantamiento resistido por 0.9·peso propio y relleno",
                    0.9 * W, T, umbral=1.0, unit="kN", combo=d.combo,
                    equation=f"0.9·W = 0.9·{W:.1f} = {0.9 * W:.1f} kN ≥ T = {T:.1f} kN"))
                if T > uplift[0]:
                    uplift = (T, d.combo)
                facts.append((act, None))
                continue
            fld = solve_pressure(act.N, act.ex, act.ey, g.B_m, g.L_m)
            rel = max(abs(act.ex) / (g.B_m / 2), abs(act.ey) / (g.L_m / 2))
            eqc.append(ratio_check(
                "FTG-EQ-U", "C.15.2.1", "Resultante mayorada dentro de la planta (presión definida)",
                rel, 1.0, combo=d.combo,
                equation=f"Pu = {act.N:.1f} kN; ex = {act.ex:.3f}, ey = {act.ey:.3f} m",
            ))
            facts.append((act, fld))
        Mu: dict[str, tuple[float, str]] = {"x": (0.0, ""), "y": (0.0, "")}
        for act, fld in facts:
            if fld is None:
                continue
            for dr in ("x", "y"):
                m = max(face_moments(fld, g, inp.column, dr))
                if m > Mu[dr][0]:
                    Mu[dr] = (m, act.combo)
        Pu = max(((act.N, act.combo) for act, _ in facts), default=(0.0, ""))
        Pu_min = min((act.N for act, _ in facts), default=0.0)
        # Barras de la columna siempre a compresión ⇔ Pu > 0 y resultante dentro del núcleo (rombo) de la
        # sección bruta de la columna: 6|ex|/cx + 6|ey|/cy ≤ 1 (aproximación elástica)
        cx, cy = inp.column.dims
        comp = all(d.P > 0 and 6 * abs(d.M3 / d.P) / cx + 6 * abs(d.M2 / d.P) / cy <= 1.0 for d in fac)
        return cls(inp, g, soil, sacts, facts, Mu, Pu, eqc, Pu_min, uplift, comp)

    @property
    def soil_ok(self) -> bool:
        return all(c.passes for c in self.soil_checks)


def evaluate(an: Analysis, r: FootingReinforcement, opts: DesignOptions, umbral: float
             ) -> tuple[list[Check], list[str], list[TraceStep], FootingDesign]:
    inp, g, col, mat, cov = an.inp, an.g, an.inp.column, an.inp.materials, an.inp.cover_mm
    warnings: list[str] = []
    d_x, d_y = layer_depths_mm(g, r, cov)
    d_avg = (d_x + d_y) / 2 / 1e3
    lay = {
        "x": direction_layout(g, r.x, "x", d_x, cov),
        "y": direction_layout(g, r.y, "y", d_y, cov),
    }
    dirs = {"x": r.x, "y": r.y}
    struct: list[Check] = list(an.eq_checks)
    for act, fld in an.factored:
        if fld is None:
            continue
        struct.append(punching_check(fld, g, col, mat, d_avg, act.combo, umbral))
        struct.append(one_way_check(fld, g, col, mat, d_x / 1e3, "x", act.combo, umbral))
        struct.append(one_way_check(fld, g, col, mat, d_y / 1e3, "y", act.combo, umbral))
        for dr in ("x", "y"):
            m = max(face_moments(fld, g, col, dr))
            struct.append(flexure_check(m, dirs[dr].area_mm2, g, dr, lay[dr].d_mm, mat, act.combo, umbral))
        struct.append(bearing_check(act.N, g, col, mat, act.combo, umbral))
    struct = govern(struct)
    det: list[Check] = []
    for dr in ("x", "y"):
        det.append(as_min_check(dirs[dr].area_mm2, g, dr, mat))
        det += spacing_checks(lay[dr], dirs[dr], g, opts.aggregate_max_mm)
        other = r.y if dr == "x" else r.x
        det.append(development_check(g, col, dirs[dr], lay[dr], mat, cov, r.bottom == dr,
                                     bar(other.bar).db_mm))
    sd = short_direction(g)
    if sd is not None:
        db = dirs[sd]
        Mu = an.Mu[sd][0]
        as_req = max(as_required_mm2(Mu, g, sd, lay[sd].d_mm, mat), as_min_mm2(g, sd, mat)[0])
        if db.n_band is not None:
            as_band = db.n_band * bar(db.bar).area_mm2
        else:  # distribución uniforme: lo que cae dentro de la banda
            wb = band_geometry(g, sd)[0]
            as_band = db.area_mm2 * wb / width_for(g, sd)
        det.append(band_check(as_band, as_req, g, sd))
    det.append(dmin_check(d_x, d_y))
    # Filas de la matriz por nivel de disipación (levels.py, 06_cimentaciones.md §3.1.1)
    lv = opts.dissipation
    ck, wn = levels.dowel_checks(lv, r, an.Pu[0], an.Pu_min, g, col, mat, cov)  # N2
    det += ck
    warnings += wn
    ck, wn = levels.anchorage_checks(lv, g, col, r, mat, cov, an.Pu_min)  # N1
    det += ck
    warnings += wn
    det += levels.uplift_checks(lv, an.uplift[0], an.uplift[1], g, col, r, mat, umbral)  # N5
    det += levels.splice_check(lv, col, g, r, mat, cov, an.col_bars_compression)  # N3
    det += levels.confinement_checks(lv, g, col, r, mat)  # N4
    detail, wn = levels.level_detail(lv, g, col, r, mat, an.Pu[0], an.Pu_min, an.uplift[0], inp.Aa,
                                     an.col_bars_compression)  # N9 (reportado) + resumen
    warnings += wn
    checks = govern(an.soil_checks) + struct + det
    # advertencias
    if col.shape == ColumnShape.CIRCULAR:
        warnings.append("Columna circular tratada como cuadrado de igual área (C.15.3).")
    for act, fld in an.service_acts:
        if fld is not None and not fld.full_contact:
            warnings.append(f"Contacto parcial en '{act.combo}': {fld.contact_ratio:.0%} de la base en contacto.")
    trace = _trace(an, r, d_x, d_y, checks)
    design = FootingDesign(g, r, lay["x"], lay["y"], detail)
    return checks, warnings, trace, design


def _trace(an: Analysis, r: FootingReinforcement, d_x: float, d_y: float, checks: list[Check]) -> list[TraceStep]:
    g = an.g
    steps = [
        TraceStep("Geometría", "C.15", f"B×L×h = {g.B_m:.2f}×{g.L_m:.2f}×{g.h_m:.2f} m; columna en "
                  f"({g.col_x_m:.3f}, {g.col_y_m:.3f}) m", f"d_x = {d_x:.0f} mm, d_y = {d_y:.0f} mm"),
        TraceStep("Momentos en la cara", "C.15.4.2",
                  f"Mu,x = {an.Mu['x'][0]:.1f} kN·m ({an.Mu['x'][1]}); Mu,y = {an.Mu['y'][0]:.1f} kN·m "
                  f"({an.Mu['y'][1]})",
                  f"x: {r.x.n}{r.x.bar}; y: {r.y.n}{r.y.bar}; capa inferior: {r.bottom}"),
    ]
    for c in checks:
        op = "≥" if c.kind == "cd" else "≤"
        steps.append(TraceStep(f"{c.id}: {c.description}", c.clause, c.equation,
                               f"{c.value:.3f} {op} {c.limit:.3f} ⇒ {'cumple' if c.passes else 'NO CUMPLE'}"))
    return steps


# --------------------------------------------------------------------------- dimensionamiento


def _candidate_bars(opts: DesignOptions) -> tuple[Bar, ...]:
    allowed = opts.allowed_bars or tuple(opts.company.get("footing_bars", DEFAULT_BARS))  # type: ignore[arg-type]
    return bars(tuple(allowed))


def _desired_offset(inp: FootingInput, svc: list[Demand], h: float) -> tuple[float, float]:
    name = inp.constraints.center_on_resultant_combo
    if name is None:
        return 0.0, 0.0
    ds = [d for d in svc if d.combo == name]
    if not ds:
        raise ValueError(f"center_on_resultant_combo '{name}' no es una combinación de servicio")
    d = ds[0]
    if d.P <= 0:
        raise ValueError(f"'{name}': P ≤ 0, no se puede centrar la resultante")
    lever = inp.shear_lever_m if inp.shear_lever_m is not None else h
    ex = (d.M3 + d.V2 * lever) / d.P
    ey = -(d.M2 - d.V3 * lever) / d.P
    return -ex, -ey  # posición de la columna respecto al centroide de la zapata


def _place(size: float, c: float, desired: float, max_neg: float | None, max_pos: float | None) -> float:
    lo = c / 2 - size / 2
    hi = size / 2 - c / 2
    if max_pos is not None:
        lo = max(lo, size / 2 - max_pos)
    if max_neg is not None:
        hi = min(hi, max_neg - size / 2)
    return round(min(max(desired, lo), hi), 3)


def _plan_geometry(inp: FootingInput, a: float, h: float, offset: tuple[float, float]) -> FootingGeometry:
    cons = inp.constraints
    cx, cy = inp.column.dims
    st = cons.plan_step_m
    if cons.aspect_L_over_B:
        r = cons.aspect_L_over_B
        B = _ceil_step(max(cx, cy / r) + 2 * a, st)
        L = _ceil_step(max(r * B, cy), st)
    else:
        B, L = _ceil_step(cx + 2 * a, st), _ceil_step(cy + 2 * a, st)
    caps = []
    for lo, hi, dim in ((cons.max_xneg_m, cons.max_xpos_m, cx), (cons.max_yneg_m, cons.max_ypos_m, cy)):
        cap = cons.max_side_m
        if lo is not None and hi is not None:
            if lo < dim / 2 - 1e-9 or hi < dim / 2 - 1e-9:
                raise ValueError("Las restricciones de planta no dejan espacio para la columna")
            cap = min(cap, lo + hi)
        caps.append(cap)
    B, L = min(B, caps[0]), min(L, caps[1])
    ox = _place(B, cx, offset[0], cons.max_xneg_m, cons.max_xpos_m)
    oy = _place(L, cy, offset[1], cons.max_yneg_m, cons.max_ypos_m)
    return FootingGeometry(B, L, h, ox, oy)


def size_plan(inp: FootingInput, svc: list[Demand], h: float, company: dict[str, object], a_min: float = 0.0
              ) -> tuple[FootingGeometry, bool, float]:
    """Menor planta (paso plan_step_m) que cumple el suelo en todas las combinaciones de servicio.

    Devuelve (geometría, cumple, voladizo base a). a_min fuerza una planta mayor (p. ej. por desarrollo).
    """
    cons = inp.constraints
    if inp.Df_m < h:
        raise ValueError(f"Df = {inp.Df_m} m < h = {h} m")
    offset = _desired_offset(inp, svc, h)
    a = 0.0
    if not cons.aspect_L_over_B:  # cota inferior: A ≥ P/q_adm
        pmax = max(d.P for d in svc)
        qa = max(inp.soil.q_adm_static_kPa, inp.soil.q_adm_seismic_kPa or 0.0)
        a = max(0.0, (math.sqrt(max(pmax, 0.0) / qa) - max(inp.column.dims)) / 2 - 0.1)
    a = max(a, a_min)
    prev = None
    while True:
        g = _plan_geometry(inp, a, h, offset)
        if g == prev:
            return g, False, a  # restricciones de planta agotadas
        if all(all(c.passes for c in soil_checks_for(d, inp, g, company)[0]) for d in svc):
            return g, True, a
        if max(g.B_m, g.L_m) > cons.max_side_m - 1e-9:
            return g, False, a
        prev = g
        a += cons.plan_step_m / 2


def _bars_for(g: FootingGeometry, dr: str, b: Bar, d_mm: float, Mu: float, inp: FootingInput,
              band: bool, hooked: bool) -> DirectionBars | None:
    mat, cov = inp.materials, inp.cover_mm
    as_req = as_required_mm2(Mu, g, dr, d_mm, mat)
    if not math.isfinite(as_req):
        return None
    need = max(as_req, as_min_mm2(g, dr, mat)[0])
    s_max = min(3 * g.h_m * 1e3, 450.0)
    W = width_for(g, dr) * 1e3
    Ab = b.area_mm2
    if not band:
        n = max(math.ceil(need / Ab - 1e-9), math.ceil((W - 2 * cov - b.db_mm) / s_max - 1e-9) + 1, 2)
        return DirectionBars(b.label, n, hooked)
    wb, _, _, _ = band_geometry(g, dr)
    gs = band_factor(g)
    n_band = max(math.ceil(gs * need / Ab - 1e-9), math.ceil(wb * 1e3 / s_max - 1e-9), 1)
    n_out = max(math.ceil((1 - gs) * need / Ab - 1e-9), 0)
    for _ in range(200):
        db = DirectionBars(b.label, max(n_band + n_out, 2), hooked, n_band)
        lay = direction_layout(g, db, dr, d_mm, cov)
        if (lay.spacing_outside_mm or 0.0) <= s_max:
            return db
        n_out += 1
    return None


def _dowels(an: Analysis, level: Dissipation, cands: tuple[Bar, ...]) -> Dowels:
    """Dovelas propuestas según el nivel (fila N2 de la matriz)."""
    inp, g = an.inp, an.g
    col = inp.column
    req, _, _ = levels.dowel_area_required_mm2(level, an.Pu[0], an.Pu_min, g, col, inp.materials)
    b = bar(col.bar) if col.bar else next((c for c in cands if c.number >= 5), cands[-1])
    if level == Dissipation.DES:
        n = max(4, col.n_bars or 0)  # todas las barras de la columna llegan a la zapata (C.21.12.2.1)
    elif level == Dissipation.DMO:
        n = max(4, col.n_bars or 0)  # ídem, [EMPRESA] criterio conservador (C.21.12 rige solo DES)
    else:  # DMI: solo el área de C.15.8
        n = 4
    n = max(n, math.ceil(req / b.area_mm2 - 1e-9))
    probe = FootingReinforcement(DirectionBars(b.label, 2), DirectionBars(b.label, 2), "x", Dowels(b.label, n))
    proj = levels.required_projection_mm(level, col, probe, inp.materials, an.col_bars_compression)  # N3
    return Dowels(b.label, n, proj)


def _with_top(an: Analysis, r: FootingReinforcement, level: Dissipation, cands: tuple[Bar, ...]
              ) -> FootingReinforcement:
    """Estribos en la zapata (N4) y parrilla superior si hay levantamiento (N5)."""
    T = an.uplift[0]
    mat, col = an.inp.materials, an.inp.column
    r = replace(r, col_ties=levels.propose_ties(level, an.g, col, mat, r.dowels.bar if r.dowels else None))  # N4
    if T <= 0:
        return r
    return replace(r, top_x=levels.top_bars_for(level, T, an.g, col, mat, cands, "x"),
                   top_y=levels.top_bars_for(level, T, an.g, col, mat, cands, "y"))


def select_reinforcement(an: Analysis, opts: DesignOptions, cands: tuple[Bar, ...]
                         ) -> tuple[FootingReinforcement, bool]:
    """Parrilla de mínimo peso que cumple todas las verificaciones estructurales con C/D ≥ 1.0."""
    g, inp = an.g, an.inp
    bottom = "y" if g.L_m > g.B_m + 1e-9 else "x"
    top = "x" if bottom == "y" else "y"
    sd = short_direction(g)
    s_min = float(opts.company.get("s_min_mm", 100.0))  # type: ignore[arg-type]
    best: tuple[float, int, FootingReinforcement] | None = None
    fallback: FootingReinforcement | None = None
    h = g.h_m * 1e3
    cov = inp.cover_mm
    for hooked in (False, True):
        for b1 in cands:
            d1 = h - cov - b1.db_mm / 2
            db1 = _bars_for(g, bottom, b1, d1, an.Mu[bottom][0], inp, sd == bottom, hooked)
            if db1 is None:
                continue
            for b2 in cands:
                d2 = h - cov - b1.db_mm - b2.db_mm / 2
                db2 = _bars_for(g, top, b2, d2, an.Mu[top][0], inp, sd == top, hooked)
                if db2 is None:
                    continue
                xb, yb = (db1, db2) if bottom == "x" else (db2, db1)
                r = FootingReinforcement(xb, yb, bottom, _dowels(an, opts.dissipation, cands))
                r = _with_top(an, r, opts.dissipation, cands)
                fallback = fallback or r
                lays = [direction_layout(g, db, dr, 0.0, cov) for db, dr in ((xb, "x"), (yb, "y"))]
                if min(min(ly.spacing_mm, ly.spacing_outside_mm or math.inf) for ly in lays) < s_min:
                    continue
                checks, _, _, des = evaluate(an, r, opts, 1.0)
                if not all(c.passes for c in checks if c.id not in NON_SIZING_IDS):
                    continue
                w = xb.area_mm2 * des.layout_x.bar_length_m + yb.area_mm2 * des.layout_y.bar_length_m
                key = (round(w, 3), xb.n + yb.n, r)
                if best is None or key[:2] < best[:2]:
                    best = key
        if best is not None:
            return best[2], True
    if fallback is None:
        b = cands[-1]
        fallback = FootingReinforcement(DirectionBars(b.label, 2), DirectionBars(b.label, 2), bottom,
                                        _dowels(an, opts.dissipation, cands))
    return fallback, False


def size_thickness(inp: FootingInput, g_plan: FootingGeometry, svc: list[Demand], fac: list[Demand],
                   opts: DesignOptions, cands: tuple[Bar, ...], h_start: float
                   ) -> tuple[FootingGeometry, FootingReinforcement, bool]:
    cons = inp.constraints
    h = h_start
    last: tuple[FootingGeometry, FootingReinforcement] | None = None
    while h <= min(cons.h_max_m, inp.Df_m) + 1e-9:
        g = replace(g_plan, h_m=round(h, 3))
        an = Analysis.build(inp, g, svc, fac, opts.company)
        r, ok = select_reinforcement(an, opts, cands)
        last = (g, r)
        if ok:
            return g, r, True
        h += cons.h_step_m
    if last is None:
        raise ValueError("No hay espesor posible: h_min > min(h_max, Df)")
    return last[0], last[1], False


def h_minimum(inp: FootingInput, cands: tuple[Bar, ...]) -> float:
    """C.15.7: d ≥ 150 mm sobre el refuerzo inferior (dos capas de la barra menor)."""
    st = inp.constraints.h_step_m
    if inp.constraints.h_min_m is not None:
        return inp.constraints.h_min_m
    return _ceil_step((inp.cover_mm + 150.0 + 2 * cands[0].db_mm) / 1e3, st)


# --------------------------------------------------------------------------- módulo


class FootingModule:
    element_type = ElementType.FOOTING
    code = "NSR-10"
    version = VERSION

    def design(self, inp: FootingInput, demands: DemandSet, opts: DesignOptions) -> DesignResult:
        svc, fac = split_demands(inp, demands)
        cands = _candidate_bars(opts)
        h0 = h_minimum(inp, cands)
        h = h0
        warnings: list[str] = []
        if inp.geometry is not None:
            warnings.append("design(): se ignora la geometría dada; la planta y el espesor se dimensionan.")
        # El peso propio depende de h: se repite planta → espesor hasta que h no crezca. Si el espesor
        # requerido resulta menor que el supuesto, la planta (dimensionada con más peso) sigue cumpliendo.
        # Si ningún espesor sirve (p. ej. el voladizo no alcanza para desarrollar las barras ni con
        # gancho), se agranda la planta un paso y se reintenta (máx. company['plan_growth_steps']).
        a_min, grow = 0.0, int(opts.company.get("plan_growth_steps", 10))  # type: ignore[arg-type]
        for _ in range(12 + grow):
            g_plan, ok_plan, a = size_plan(inp, svc, h, opts.company, a_min)
            g, r, ok_h = size_thickness(inp, g_plan, svc, fac, opts, cands, h0)
            if not ok_h and ok_plan and grow > 0:
                g_next, _, _ = size_plan(inp, svc, h, opts.company, a + inp.constraints.plan_step_m / 2)
                if (g_next.B_m, g_next.L_m) != (g_plan.B_m, g_plan.L_m):
                    a_min, grow = a + inp.constraints.plan_step_m / 2, grow - 1
                    continue
            if g.h_m <= h + 1e-9:
                break
            h = g.h_m
        an = Analysis.build(inp, g, svc, fac, opts.company)
        if not ok_plan:
            warnings.append("No se encontró una planta que cumpla las verificaciones de suelo dentro de las "
                            "restricciones (lindero, L/B, lado máximo).")
        if not ok_h:
            warnings.append(f"No se encontró espesor ≤ {inp.constraints.h_max_m} m (o ≤ Df) con refuerzo que "
                            "cumpla todas las verificaciones estructurales.")
        cons = inp.constraints
        if any(v is not None for v in (cons.max_xneg_m, cons.max_xpos_m, cons.max_yneg_m, cons.max_ypos_m)) \
                and (abs(g.col_x_m) > 1e-9 or abs(g.col_y_m) > 1e-9):
            warnings.append("Zapata excéntrica por lindero: sin viga de enlace la excentricidad P·e gobierna la "
                            "planta (contacto mínimo en servicio). Evaluar viga de enlace o revisar "
                            "company['min_contact_static'].")
        checks, w2, trace, des = evaluate(an, r, opts, opts.umbral_cd)
        warnings += w2
        trace.insert(0, TraceStep(
            "Dimensionamiento", "C.15.2.2, C.15.7",
            f"Planta por servicio (q ≤ q_adm, contacto, equilibrio) en pasos de {inp.constraints.plan_step_m} m; "
            f"h desde {h0:.2f} m en pasos de {inp.constraints.h_step_m} m hasta C/D ≥ 1.0 en todo lo estructural; "
            f"ρ_temp = {rho_temperature(inp.materials.fy_MPa):.4f}",
            f"B = {g.B_m:.2f} m, L = {g.L_m:.2f} m, h = {g.h_m:.2f} m"))
        return DesignResult(ElementType.FOOTING, VERSION, DesignResult.status_from(tuple(checks), tuple(warnings)),
                            tuple(checks), des, tuple(warnings), tuple(trace))

    def check(self, inp: FootingInput, provided: FootingReinforcement, demands: DemandSet,
              opts: DesignOptions) -> DesignResult:
        if inp.geometry is None:
            raise ValueError("check() requiere FootingInput.geometry (B, L, h y posición de la columna)")
        svc, fac = split_demands(inp, demands)
        an = Analysis.build(inp, inp.geometry, svc, fac, opts.company)
        checks, warnings, trace, des = evaluate(an, provided, opts, opts.umbral_cd)
        return DesignResult(ElementType.FOOTING, VERSION,
                            DesignResult.status_from(tuple(checks), tuple(warnings)),
                            tuple(checks), des, tuple(warnings), tuple(trace))
