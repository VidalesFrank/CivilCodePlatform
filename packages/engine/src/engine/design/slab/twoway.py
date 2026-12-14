"""Análisis de paneles en dos direcciones: momentos por metro por franja.

Métodos:
- `"ddm"` (POR DEFECTO): Método Directo de Diseño, NSR-10 C.13.6 — normativo. Aplica a losas
  macizas y nervadas (reticulares) con o sin vigas, verificando C.13.6.1.
- `"coefficients"`: **[EMPRESA]** Método 3 de ACI 318-63 (ver `coefficients.py`), para paneles
  apoyados en vigas rígidas o muros en los cuatro bordes. Admitido por C.13.5.1.

Compartido por `slab` (losa maciza, por metro) y `joist` (losa nervada en dos direcciones:
momento por nervio = momento por metro × separación c-c de nervios).

Convenciones: dirección "x" con luz Lx y "y" con Ly (centro a centro de apoyos). Momentos
devueltos en kN·m/m (magnitudes ≥ 0), cortantes en kN/m en la CARA del apoyo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..types import TraceStep
from .coefficients import coefficients, determine_case

EdgeKind = Literal["continuous", "discontinuous", "unrestrained", "fixed"]
Method = Literal["ddm", "coefficients"]
Direction = Literal["x", "y"]


@dataclass(frozen=True)
class PanelGeometry:
    """Panel rectangular de losa en dos direcciones.

    Lx_m, Ly_m: luces centro a centro de apoyos. cx_m, cy_m: dimensión del apoyo (columna o
    viga) medida en la dirección x / y (para la luz libre ln = L − c, C.13.6.2.2).
    Bordes: x_start/x_end son los bordes que cortan la dirección x (apoyos de la luz Lx);
    y_start/y_end, los de la luz Ly.
      "continuous"    — continúa con otro panel.
      "discontinuous" — borde exterior monolítico con viga/columna de borde.
      "unrestrained"  — borde exterior simplemente apoyado (p. ej. sobre mampostería).
      "fixed"         — borde exterior totalmente restringido (muro de concreto rígido).
    alpha_f_x / alpha_f_y: αf (C.13.0) de las vigas paralelas a x / y (0 = sin vigas).
    beta_t: βt de la viga de borde (C.13.6.4.2); edge_beam: hay viga de borde (sin vigas
    interiores) para la Tabla C.13.6.3.3.
    n_spans_x / n_spans_y: número de vanos continuos (C.13.6.1.1 exige ≥ 3). None = no
    informado ⇒ el Método Directo no puede verificarse ⇒ error.
    """

    Lx_m: float
    Ly_m: float
    x_start: EdgeKind
    x_end: EdgeKind
    y_start: EdgeKind
    y_end: EdgeKind
    cx_m: float = 0.0
    cy_m: float = 0.0
    alpha_f_x: float = 0.0
    alpha_f_y: float = 0.0
    beta_t: float = 0.0
    edge_beam: bool = False
    n_spans_x: int | None = None
    n_spans_y: int | None = None
    max_adjacent_span_diff: float | None = None  # (Lmayor − Lmenor)/Lmayor entre vanos sucesivos

    def __post_init__(self) -> None:
        if self.Lx_m <= 0 or self.Ly_m <= 0:
            raise ValueError("Las luces del panel deben ser positivas")
        for e in (self.x_start, self.x_end, self.y_start, self.y_end):
            if e not in ("continuous", "discontinuous", "unrestrained", "fixed"):
                raise ValueError(f"Condición de borde no definida: {e!r} (ARCO: caso 0 silencioso)")

    def L(self, d: Direction) -> float:
        return self.Lx_m if d == "x" else self.Ly_m

    def c(self, d: Direction) -> float:
        return self.cx_m if d == "x" else self.cy_m

    def ends(self, d: Direction) -> tuple[EdgeKind, EdgeKind]:
        return (self.x_start, self.x_end) if d == "x" else (self.y_start, self.y_end)

    def alpha(self, d: Direction) -> float:
        return self.alpha_f_x if d == "x" else self.alpha_f_y

    def ln(self, d: Direction) -> float:
        """C.13.6.2.2: luz libre entre caras, ≥ 0.65·l1."""
        return max(self.L(d) - self.c(d), 0.65 * self.L(d))

    @property
    def has_beams(self) -> bool:
        return self.alpha_f_x > 0.0 or self.alpha_f_y > 0.0


@dataclass(frozen=True)
class StripMoments:
    direction: Direction
    strip: Literal["column", "middle"]
    width_m: float
    M_neg_start: float  # kN·m/m
    M_pos: float
    M_neg_end: float


@dataclass(frozen=True)
class PanelAnalysis:
    method: Method
    qu: float  # kN/m²
    governing_combo: str
    strips: tuple[StripMoments, ...]
    V_face: dict[str, float]  # kN/m por dirección, en la cara del apoyo
    ln: dict[str, float]
    beam_moments: dict[str, tuple[float, float, float]] = field(default_factory=dict)  # kN·m (info)
    Mo: dict[str, float] = field(default_factory=dict)  # kN·m (DDM)
    trace: tuple[TraceStep, ...] = ()
    warnings: tuple[str, ...] = ()

    def strip(self, d: Direction, s: Literal["column", "middle"]) -> StripMoments:
        return next(x for x in self.strips if x.direction == d and x.strip == s)


def factored_load(qD: float, qL: float) -> tuple[float, str]:
    """B.2.4.2 (C.9.2.1): qu = max(1.4D, 1.2D + 1.6L) para cargas de gravedad."""
    a, b = 1.4 * qD, 1.2 * qD + 1.6 * qL
    return (a, "1.4D") if a > b else (b, "1.2D+1.6L")


def _lerp(x: float, x0: float, x1: float, y0: float, y1: float) -> float:
    if x <= x0:
        return y0
    if x >= x1:
        return y1
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def _by_ratio(r: float, at_05: float, at_1: float, at_2: float) -> float:
    return _lerp(r, 0.5, 1.0, at_05, at_1) if r <= 1.0 else _lerp(r, 1.0, 2.0, at_1, at_2)


def cs_fraction(kind: Literal["int_neg", "ext_neg", "pos"], l2_l1: float, af_l2_l1: float,
                beta_t: float) -> float:
    """C.13.6.4.1/2/4 — fracción del momento que va a la franja de columna (interpolación lineal)."""
    beams = _by_ratio(l2_l1, 0.90, 0.75, 0.45)
    if kind == "int_neg":
        return _lerp(af_l2_l1, 0.0, 1.0, 0.75, beams)
    if kind == "pos":
        return _lerp(af_l2_l1, 0.0, 1.0, 0.60, beams)
    at_bt25 = _lerp(af_l2_l1, 0.0, 1.0, 0.75, beams)
    return _lerp(beta_t, 0.0, 2.5, 1.0, at_bt25)


# Tabla C.13.6.3.3 (vano extremo): (neg. interior, positivo, neg. exterior)
END_SPAN = {
    "unrestrained": (0.75, 0.63, 0.00),
    "beams_all": (0.70, 0.57, 0.16),
    "no_beams_no_edge_beam": (0.70, 0.52, 0.26),
    "no_beams_edge_beam": (0.70, 0.50, 0.30),
    "fixed": (0.65, 0.35, 0.65),
}


def _end_span_column(ext: EdgeKind, g: PanelGeometry) -> str:
    if ext == "unrestrained":
        return "unrestrained"
    if ext == "fixed":
        return "fixed"
    if g.alpha_f_x > 0 and g.alpha_f_y > 0:
        return "beams_all"
    return "no_beams_edge_beam" if g.edge_beam else "no_beams_no_edge_beam"


def ddm_applicability(g: PanelGeometry, qD: float, qL: float) -> list[str]:
    """C.13.6.1 — devuelve la lista de incumplimientos (vacía = aplica)."""
    errs: list[str] = []
    for d in ("x", "y"):
        n = g.n_spans_x if d == "x" else g.n_spans_y
        if n is None:
            errs.append(f"C.13.6.1.1: falta el número de vanos continuos en {d} (se requieren ≥ 3)")
        elif n < 3:
            errs.append(f"C.13.6.1.1: {n} vanos en {d} < 3")
        a, b = g.ends(d)  # type: ignore[arg-type]
        if a != "continuous" and b != "continuous":
            errs.append(f"C.13.6.1.1: panel de un solo vano en {d}")
    lmax, lmin = max(g.Lx_m, g.Ly_m), min(g.Lx_m, g.Ly_m)
    if lmax / lmin > 2.0:
        errs.append(f"C.13.6.1.2: relación de luces {lmax / lmin:.2f} > 2")
    if g.max_adjacent_span_diff is not None and g.max_adjacent_span_diff > 1.0 / 3.0 + 1e-9:
        errs.append(f"C.13.6.1.3: luces sucesivas difieren {g.max_adjacent_span_diff:.0%} > 1/3")
    if qL > 2.0 * qD + 1e-9:
        errs.append(f"C.13.6.1.5: L = {qL:.2f} > 2D = {2 * qD:.2f} kN/m²")
    if g.alpha_f_x > 0 and g.alpha_f_y > 0:
        for d1, d2 in (("x", "y"), ("y", "x")):
            l1, l2 = g.L(d1), g.L(d2)  # type: ignore[arg-type]
            r = g.alpha(d1) * l2**2 / (g.alpha(d2) * l1**2)  # type: ignore[arg-type]
            if not 0.2 <= r <= 5.0:
                errs.append(f"C.13.6.1.6: αf1·l2²/(αf2·l1²) = {r:.2f} fuera de [0.2, 5]")
    elif g.alpha_f_x > 0 or g.alpha_f_y > 0:
        errs.append("C.13.6.1.6: vigas en una sola dirección; el Método Directo exige vigas en todos los lados o ninguna")
    return errs


def analyze_ddm(g: PanelGeometry, qD: float, qL: float) -> PanelAnalysis:
    errs = ddm_applicability(g, qD, qL)
    if errs:
        raise ValueError("El Método Directo (C.13.6) no aplica: " + "; ".join(errs)
                         + ". Use method='coefficients' (criterio de empresa) o un análisis C.13.7")
    qu, combo = factored_load(qD, qL)
    trace: list[TraceStep] = [TraceStep("Carga mayorada", "B.2.4.2", f"qu = max(1.4·{qD:.2f}, 1.2·{qD:.2f} + 1.6·{qL:.2f})", f"{qu:.3f} kN/m² ({combo})")]
    warnings = ["C.13.6.1.4: desalineamiento de columnas ≤ 10 % no verificado (dato no disponible)"]
    if g.max_adjacent_span_diff is None:
        warnings.append("C.13.6.1.3: diferencia entre luces sucesivas no informada; no verificada")
    strips: list[StripMoments] = []
    V_face: dict[str, float] = {}
    lns: dict[str, float] = {}
    Mos: dict[str, float] = {}
    beam_m: dict[str, tuple[float, float, float]] = {}
    for d in ("x", "y"):
        o = "y" if d == "x" else "x"
        l1, l2 = g.L(d), g.L(o)  # type: ignore[arg-type]
        ln = g.ln(d)  # type: ignore[arg-type]
        Mo = qu * l2 * ln**2 / 8.0  # C.13.6.2.2, Ec. C.13-4
        start, end = g.ends(d)  # type: ignore[arg-type]
        if start == "continuous" and end == "continuous":
            neg_s, pos, neg_e = 0.65, 0.35, 0.65  # C.13.6.3.2
            col_s = col_e = "interior"
            ext_first = None
        else:
            ext_first = start != "continuous"
            ext = start if ext_first else end
            ni, p, ne = END_SPAN[_end_span_column(ext, g)]
            neg_s, pos, neg_e = (ne, p, ni) if ext_first else (ni, p, ne)
            col_s, col_e = ("exterior", "interior") if ext_first else ("interior", "exterior")
        af = g.alpha(d) * l2 / l1  # type: ignore[arg-type]
        r = l2 / l1
        f_s = cs_fraction("ext_neg" if col_s == "exterior" else "int_neg", r, af, g.beta_t)
        f_e = cs_fraction("ext_neg" if col_e == "exterior" else "int_neg", r, af, g.beta_t)
        f_p = cs_fraction("pos", r, af, g.beta_t)
        beam_frac = _lerp(af, 0.0, 1.0, 0.0, 0.85)  # C.13.6.5.1-2
        w_cs = min(0.5 * min(l1, l2), l2)  # C.13.2.1: l/4 a cada lado del eje
        w_ms = max(l2 - w_cs, 1e-9)
        tot = (neg_s * Mo, pos * Mo, neg_e * Mo)
        fr = (f_s, f_p, f_e)
        cs = tuple(t * f * (1.0 - beam_frac) / w_cs for t, f in zip(tot, fr))
        ms = tuple(t * (1.0 - f) / w_ms for t, f in zip(tot, fr))
        beam_m[d] = tuple(t * f * beam_frac for t, f in zip(tot, fr))  # type: ignore[assignment]
        strips.append(StripMoments(d, "column", w_cs, *cs))  # type: ignore[arg-type]
        strips.append(StripMoments(d, "middle", w_ms, *ms))  # type: ignore[arg-type]
        V_face[d] = qu * ln / 2.0  # por metro (C.13.6.8 / C.11.11.1: verificación en una dirección)
        lns[d] = ln
        Mos[d] = Mo
        trace.append(TraceStep(
            f"Momento estático total, dirección {d}", "C.13.6.2.2, Ec. C.13-4",
            f"Mo = qu·l2·ln²/8 = {qu:.3f}·{l2:.3f}·{ln:.3f}²/8",
            f"{Mo:.2f} kN·m; reparto (−, +, −) = ({neg_s:.2f}, {pos:.2f}, {neg_e:.2f}) (C.13.6.3)"))
        trace.append(TraceStep(
            f"Franja de columna, dirección {d}", "C.13.6.4, C.13.6.5",
            f"l2/l1 = {r:.3f}, αf1·l2/l1 = {af:.3f}, βt = {g.beta_t:.2f} ⇒ fracciones (−, +, −) = "
            f"({f_s:.3f}, {f_p:.3f}, {f_e:.3f}); viga {beam_frac:.0%}",
            f"franja columna {w_cs:.3f} m: ({cs[0]:.2f}, {cs[1]:.2f}, {cs[2]:.2f}) kN·m/m; "
            f"franja central {w_ms:.3f} m: ({ms[0]:.2f}, {ms[1]:.2f}, {ms[2]:.2f}) kN·m/m"))
    return PanelAnalysis("ddm", qu, combo, tuple(strips), V_face, lns, beam_m, Mos, tuple(trace), tuple(warnings))


def analyze_coefficients(g: PanelGeometry, qD: float, qL: float) -> PanelAnalysis:
    """[EMPRESA] ACI 318-63 Método 3 sobre luces libres. Bordes 'unrestrained' y
    'discontinuous' cuentan como discontinuos; 'fixed' y 'continuous' como continuos."""
    if not g.has_beams:
        warnings0 = ["Método de coeficientes: requiere bordes sobre vigas rígidas o muros; αf = 0 informado"]
    else:
        warnings0 = []
    qu, combo = factored_load(qD, qL)
    lnx, lny = g.ln("x"), g.ln("y")
    short: Direction = "x" if lnx <= lny else "y"
    long_: Direction = "y" if short == "x" else "x"
    La, Lb = min(lnx, lny), max(lnx, lny)
    m = La / Lb

    def cont(e: EdgeKind) -> bool:
        return e in ("continuous", "fixed")

    # Bordes largos (longitud Lb) restringen la dirección corta a: son los que cortan la dirección a.
    long_edges = sum(cont(e) for e in g.ends(short))
    short_edges = sum(cont(e) for e in g.ends(long_))
    case = determine_case(long_edges, short_edges)
    k = coefficients(case, m)
    warnings = list(warnings0)
    if qL > 3.0 * qD:
        warnings.append(f"Método de coeficientes: L = {qL:.2f} > 3D (fuera del alcance usual del método)")
    trace = [
        TraceStep("Carga mayorada", "B.2.4.2", f"qu = max(1.4·{qD:.2f}, 1.2·{qD:.2f} + 1.6·{qL:.2f})", f"{qu:.3f} kN/m² ({combo})"),
        TraceStep("Coeficientes [EMPRESA] ACI 318-63 M3", "C.13.5.1",
                  f"La = {La:.3f}, Lb = {Lb:.3f}, m = {m:.3f}, caso {case}",
                  f"Ca− = {k.Ca_neg:.4f}, Cb− = {k.Cb_neg:.4f}, CaD = {k.Ca_dl:.4f}, CbD = {k.Cb_dl:.4f}, "
                  f"CaL = {k.Ca_ll:.4f}, CbL = {k.Cb_ll:.4f}, Wa = {k.Wa:.3f}"),
    ]
    strips: list[StripMoments] = []
    V_face: dict[str, float] = {}
    for d, L, Cn, Cd, Cl, W in ((short, La, k.Ca_neg, k.Ca_dl, k.Ca_ll, k.Wa),
                                (long_, Lb, k.Cb_neg, k.Cb_dl, k.Cb_ll, k.Wb)):
        pos = max(Cd * 1.4 * qD, Cd * 1.2 * qD + Cl * 1.6 * qL) * L**2
        neg_cont = Cn * qu * L**2
        ends = g.ends(d)
        negs = []
        for e in ends:
            if cont(e):
                negs.append(neg_cont)
            elif e == "discontinuous":
                negs.append(pos / 3.0)  # ACI 318-63 M3: borde discontinuo = 1/3 del positivo
            else:
                negs.append(0.0)
        o_width = g.L("y" if d == "x" else "x")
        strips.append(StripMoments(d, "middle", o_width / 2.0, negs[0], pos, negs[1]))
        # Franjas de columna (borde): de M a M/3 ⇒ promedio 2/3 M (ARCO usaba M/3: no conservador)
        strips.append(StripMoments(d, "column", o_width / 2.0, *(2.0 / 3.0 * v for v in (negs[0], pos, negs[1]))))
        V_face[d] = W * qu * L / 2.0
        trace.append(TraceStep(f"Momentos dirección {d} (franja central)", "[EMPRESA] ACI 318-63 M3",
                               f"M− = C−·qu·L² ; M+ = (CD·1.2D + CL·1.6L)·L² ; L = {L:.3f}",
                               f"M− = ({negs[0]:.2f}, {negs[1]:.2f}), M+ = {pos:.2f} kN·m/m; V = W·qu·L/2 = {V_face[d]:.2f} kN/m"))
    return PanelAnalysis("coefficients", qu, combo, tuple(strips), V_face, {"x": lnx, "y": lny},
                         trace=tuple(trace), warnings=tuple(warnings))


def analyze_panel(g: PanelGeometry, qD: float, qL: float, method: Method = "ddm") -> PanelAnalysis:
    if qD <= 0:
        raise ValueError("Carga muerta del panel no positiva")
    if qL < 0:
        raise ValueError("Carga viva negativa")
    if method == "ddm":
        return analyze_ddm(g, qD, qL)
    if method == "coefficients":
        return analyze_coefficients(g, qD, qL)
    raise ValueError(f"Método de análisis desconocido: {method}")
