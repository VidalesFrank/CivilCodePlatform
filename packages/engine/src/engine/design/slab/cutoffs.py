"""Despiece: puntos de corte y extensiones del refuerzo de flexión — NSR-10 C.12.10–C.12.12
y Fig. C.13.3.8. Compartido por `slab`, `joist` y `stair` (propuesta para
`engine.design.common.cutoffs`).

Convenciones: x se mide desde la CARA del apoyo inicial (x = 0) hasta la cara final (x = ln).
Los diagramas son ENVOLVENTES MAYORADAS CON SIGNO: `M_hog(x)` = −M (positivo donde hay
tracción arriba) y `M_sag(x)` = M; NO recortarlas en cero (max(−M, 0)): el punto de inflexión
se interpola linealmente y un diagrama recortado lo desplaza hasta una estación. As y φMn se refieren al mismo ancho (por nervio o por metro).

Reglas implementadas
- C.12.10.3: la barra se extiende más allá del punto donde deja de requerirse una distancia
  ≥ max(d, 12db) (salvo en apoyos de luces simples y en el extremo libre de voladizos).
- C.12.10.4: el refuerzo que continúa tiene ≥ ld más allá del punto donde el cortado deja de
  requerirse; toda barra tiene ≥ ld desde su punto de esfuerzo máximo.
- C.12.10.5: no cortar en zona de tracción salvo Vu ≤ (2/3)·φVn en el punto de corte
  (C.12.10.5.1); se reporta como verificación.
- C.12.11.1: ≥ 1/3 (vano simple) o 1/4 (continuo) del As+ entra ≥ 150 mm en el apoyo.
- C.12.11.3: en apoyos simples, ld ≤ 1.3·Mn/Vu + la (la = 0 si no se conoce: conservador).
- C.12.12.2/3: ≥ 1/3 del As− se extiende más allá del punto de inflexión
  ≥ max(d, 12db, ln/16); todo el As− tiene ≥ ld desde la cara del apoyo.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Literal, Sequence

POS_INTO_SUPPORT_MM = 150.0  # C.12.11.1


@dataclass(frozen=True)
class BarMark:
    """Marca de despiece. x_from/x_to en m desde la cara del apoyo inicial (negativo = dentro
    del apoyo inicial; > ln = dentro del apoyo final). `quantity` texto: '2 por nervio',
    '@ 200 mm'. Las barras superiores sobre apoyos continuos siguen hacia el vano vecino
    (`continues_*`): su longitud total la suma el despiece del sistema."""

    mark: str
    bar: str
    layer: Literal["top", "bottom"]
    quantity: str
    x_from_m: float
    x_to_m: float
    clause: str
    hook_start: bool = False
    hook_end: bool = False
    continues_start: bool = False
    continues_end: bool = False
    note: str = ""
    s_mm: float | None = None  # separación (losas/escaleras)
    n: int | None = None  # número de barras (nervios)

    @property
    def length_m(self) -> float:
        return self.x_to_m - self.x_from_m


@dataclass(frozen=True)
class CutoffRule:
    """Resultado de una regla: punto requerido (m desde la cara inicial) y explicación."""

    required_m: float
    clause: str
    equation: str


def _crossing_from(xs: Sequence[float], ys: Sequence[float], level: float, *, from_start: bool) -> float:
    """Última x (desde el apoyo indicado hacia el vano) donde y(x) > level; interpolada."""
    idx = range(len(xs)) if from_start else range(len(xs) - 1, -1, -1)
    idx = list(idx)
    last = None
    for k in range(len(idx) - 1):
        i, j = idx[k], idx[k + 1]
        if ys[i] > level + 1e-12:
            last = (i, j)
            if ys[j] <= level + 1e-12:
                t = (ys[i] - level) / (ys[i] - ys[j])
                return xs[i] + t * (xs[j] - xs[i])
    if last is None:
        return xs[idx[0]]
    return xs[idx[-1]]


def top_requirements(xs: Sequence[float], M_hog: Sequence[float], *, side: Literal["start", "end"],
                     ln_m: float, d_mm: float, db_mm: float, ld_mm: float,
                     phiMn_cont: float | None) -> dict[str, CutoffRule]:
    """Extensiones requeridas del refuerzo superior de un apoyo (distancias desde SU cara).

    - "cont": grupo que llega más allá del punto de inflexión (≥ 1/3 del As−, C.12.12.3).
    - "cut":  grupo que se corta donde φMn(continuo) basta (si phiMn_cont no es None).
    """
    start = side == "start"
    xs_f = list(xs) if start else [ln_m - x for x in reversed(xs)]
    m_f = list(M_hog) if start else list(reversed(M_hog))
    out: dict[str, CutoffRule] = {}
    x_ip = _crossing_from(xs_f, m_f, 0.0, from_start=True)
    ext = max(d_mm, 12 * db_mm, ln_m * 1e3 / 16.0) / 1e3
    ld = ld_mm / 1e3
    req = max(x_ip + ext, ld)
    out["cont"] = CutoffRule(
        req, "C.12.12.3, C.12.12.2",
        f"x_inflexión = {x_ip:.3f} m + max(d, 12db, ln/16) = max({d_mm:.0f}, {12 * db_mm:.0f}, {ln_m * 1e3 / 16:.0f}) mm"
        f" ⇒ {x_ip + ext:.3f} m; ≥ ld = {ld:.3f} m ⇒ {req:.3f} m")
    if phiMn_cont is not None:
        x_th = _crossing_from(xs_f, m_f, phiMn_cont, from_start=True)
        e2 = max(d_mm, 12 * db_mm) / 1e3
        req_cut = max(x_th + e2, ld)
        out["cut"] = CutoffRule(
            req_cut, "C.12.10.3, C.12.10.4",
            f"M−(x) ≤ φMn,cont = {phiMn_cont:.2f} en x = {x_th:.3f} m; + max(d, 12db) = {e2:.3f} ⇒ "
            f"{x_th + e2:.3f} m; ≥ ld = {ld:.3f} m ⇒ {req_cut:.3f} m")
        # el grupo continuo debe tener ld más allá del punto teórico del cortado
        out["cont"] = CutoffRule(
            max(out["cont"].required_m, x_th + ld), out["cont"].clause + ", C.12.10.4",
            out["cont"].equation + f"; ≥ x_teórico + ld = {x_th + ld:.3f} m")
        out["theoretical"] = CutoffRule(x_th, "C.12.10.3", f"x_teórico = {x_th:.3f} m")
    return out


def bottom_cut_requirements(xs: Sequence[float], M_sag: Sequence[float], *, d_mm: float, db_mm: float,
                            ld_mm: float, phiMn_cont: float) -> tuple[float, float, str] | None:
    """Tramo (x_a, x_b) que deben cubrir las barras inferiores CORTADAS (el resto es continuo).

    x_a/x_b: puntos teóricos donde M+ ≤ φMn(continuo) extendidos max(d, 12db) (C.12.10.3) y
    con longitud ≥ ld a cada lado del punto de momento máximo (C.12.10.4). None = no hace falta.
    """
    if max(M_sag, default=0.0) <= phiMn_cont + 1e-9:
        return None
    i_max = max(range(len(xs)), key=lambda i: M_sag[i])
    x_m = xs[i_max]
    left = [(x, m) for x, m in zip(xs, M_sag) if x <= x_m]
    right = [(x, m) for x, m in zip(xs, M_sag) if x >= x_m]
    xa = _crossing_from([x for x, _ in reversed(left)], [m for _, m in reversed(left)], phiMn_cont, from_start=True)
    xb = _crossing_from([x for x, _ in right], [m for _, m in right], phiMn_cont, from_start=True)
    e = max(d_mm, 12 * db_mm) / 1e3
    ld = ld_mm / 1e3
    a = min(xa - e, x_m - ld)
    b = max(xb + e, x_m + ld)
    eq = (f"M+ > φMn,cont = {phiMn_cont:.2f} entre x = {xa:.3f} y {xb:.3f} m; ± max(d, 12db) = {e:.3f}; "
          f"≥ ld = {ld:.3f} desde x(Mmáx) = {x_m:.3f} ⇒ [{a:.3f}, {b:.3f}] m")
    return a, b, eq


def shear_at_cut_ok(x_m: float, Vu_fn: Callable[[float], float], phiVn_fn: Callable[[float], float]) -> tuple[float, float]:
    """C.12.10.5.1: (Vu, (2/3)·φVn) en el punto de corte."""
    return abs(Vu_fn(x_m)), 2.0 / 3.0 * phiVn_fn(x_m)


def simple_support_anchorage(ld_mm: float, Mn_kNm: float, Vu_kN: float, la_mm: float = 0.0) -> tuple[float, float]:
    """C.12.11.3: (ld, 1.3·Mn/Vu + la) en mm; Mn del refuerzo que llega al apoyo."""
    if Vu_kN <= 1e-9:
        return ld_mm, math.inf
    return ld_mm, 1.3 * Mn_kNm / Vu_kN * 1e3 + la_mm


# --------------------------------------------------------------------------- Fig. C.13.3.8

# Extensiones mínimas desde la CARA del apoyo, como fracción de la luz libre ln, para losas
# SIN vigas (C.13.3.8.1, Fig. C.13.3.8). (fracción del As, extensión/ln). Con ábacos el 50 %
# largo de franja de columna llega a 0.33·ln.
FIG_C1338_TOP = {
    "column": ((0.5, 0.30), (0.5, 0.20)),  # 50 % ≥ 0.30ln (0.33ln con ábaco), resto ≥ 0.20ln
    "middle": ((1.0, 0.22),),  # 100 % ≥ 0.22ln
}
# Inferior: franja de columna ≥ 50 % continuo (resto ≥ 150 mm dentro del apoyo; aquí todo continuo
# o anclado 150 mm); franja central: ≥ 50 % entra 150 mm en el apoyo, el resto puede cortarse a
# ≤ 0.15·l del eje. CivilCode lleva TODO el inferior 150 mm dentro del apoyo (conservador).


def fig_c1338_top_extensions(strip: Literal["column", "middle"], ln_m: float, drop_panel: bool = False
                             ) -> tuple[tuple[float, float], ...]:
    """((fracción de As, extensión mínima desde la cara en m), ...)."""
    rows = FIG_C1338_TOP[strip]
    out = []
    for frac, k in rows:
        if strip == "column" and k == 0.30 and drop_panel:
            k = 0.33
        out.append((frac, k * ln_m))
    return tuple(out)


def ceil_to(x_m: float, step_m: float = 0.05) -> float:
    """Redondeo de despiece hacia arriba (por defecto a 50 mm)."""
    return round(math.ceil(x_m / step_m - 1e-9) * step_m, 6)
