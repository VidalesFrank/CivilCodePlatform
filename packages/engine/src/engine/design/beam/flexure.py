"""Flexión de vigas rectangulares — NSR-10 C.10.2, C.10.3.5, C.10.5, C.9.3.2, C.7.6.

- Acomodo de barras en capas (C.7.6.1 separación libre, C.7.6.2 25 mm entre capas) y `d` real
  desde el recubrimiento libre (no "recubrimiento al centroide" como ARCO).
- Resistencia por compatibilidad de deformaciones con todas las capas (acero a compresión
  incluido, elastoplástico con tope α·fy): sirve para φMn (α = 1), Mn y Mpr (α = 1.25).
- Acero requerido con Whitney (common.flexure) + mínimo C.10.5.1 con la excepción 4/3 (C.10.5.3).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.calc import Calc
from ..common.cover import min_clear_spacing_mm
from ..common.flexure import as_min_flexure, as_required_rect
from ..common.materials import EPS_CU, Materials
from ..common.phi import phi_flexure_axial
from ..common.rebar import bar
from .inputs import FaceBars

LAYER_CLEAR_MM = 25.0  # C.7.6.2


@dataclass(frozen=True)
class Layer:
    n: int
    area_mm2: float
    y_mm: float  # profundidad del centroide de la capa desde la cara traccionada/propia
    sum_db_mm: float
    db_max_mm: float


@dataclass(frozen=True)
class Arrangement:
    """Acomodo de una cara: capas medidas desde la fibra extrema de esa cara."""

    layers: tuple[Layer, ...]
    n_max_per_layer: int
    clear_spacing_mm: float  # separación libre en la capa 1 (inf si 1 barra)
    min_clear_spacing_mm: float
    max_layers: int

    @property
    def area_mm2(self) -> float:
        return sum(l.area_mm2 for l in self.layers)

    @property
    def centroid_mm(self) -> float:
        a = self.area_mm2
        return sum(l.area_mm2 * l.y_mm for l in self.layers) / a if a > 0 else 0.0

    @property
    def fits(self) -> bool:
        return len(self.layers) <= self.max_layers and self.clear_spacing_mm >= self.min_clear_spacing_mm - 1e-9

    @property
    def n_layer1(self) -> int:
        return self.layers[0].n if self.layers else 0


def arrange(fb: FaceBars, b_mm: float, edge_mm: float, aggregate_mm: float = 19.0,
            max_layers: int = 2) -> Arrangement:
    """Distribuye las barras (mayores primero) en capas que quepan en el ancho libre.

    edge_mm = recubrimiento libre + diámetro del estribo.
    """
    items = sorted((bar(lbl) for lbl, n in fb.bars for _ in range(n)), key=lambda b: -b.db_mm)
    if not items:
        return Arrangement((), 0, math.inf, 0.0, max_layers)
    db_max = items[0].db_mm
    s_min = max(min_clear_spacing_mm(b, aggregate_mm) for b in items)
    w = b_mm - 2.0 * edge_mm
    n_max = max(1, int(math.floor((w + s_min) / (db_max + s_min) + 1e-9)))
    layers: list[Layer] = []
    y_prev_bottom = edge_mm  # cara inferior (hacia el centro) de la capa anterior
    k = 0
    while k < len(items):
        chunk = items[k:k + n_max]
        dbm = max(b.db_mm for b in chunk)
        y = (y_prev_bottom + dbm / 2.0) if not layers else (y_prev_bottom + LAYER_CLEAR_MM + dbm / 2.0)
        layers.append(Layer(len(chunk), sum(b.area_mm2 for b in chunk), y, sum(b.db_mm for b in chunk), dbm))
        y_prev_bottom = y + dbm / 2.0
        k += n_max
    l1 = layers[0]
    sc = (w - l1.sum_db_mm) / (l1.n - 1) if l1.n > 1 else math.inf
    return Arrangement(tuple(layers), n_max, sc, s_min, max_layers)


def effective_depth(arr: Arrangement, h_mm: float) -> float:
    """d = h − (profundidad del centroide del acero de la cara)."""
    return h_mm - arr.centroid_mm


# --------------------------------------------------------------------------- resistencia


@dataclass(frozen=True)
class FlexStrength:
    Mn_kNm: float  # nominal (con α·fy)
    c_mm: float
    a_mm: float
    eps_t: float  # deformación neta de tracción en la capa extrema
    dt_mm: float
    phi: float

    @property
    def phi_Mn_kNm(self) -> float:
        return self.phi * self.Mn_kNm


def strength(b_mm: float, h_mm: float, tension: Arrangement, compression: Arrangement | None,
             mat: Materials, *, alpha: float = 1.0) -> FlexStrength:
    """Mn por compatibilidad de deformaciones (C.10.2), carga axial nula.

    Capas de la cara traccionada a profundidad h − y desde la fibra comprimida; capas de la
    cara opuesta a profundidad y. Acero elastoplástico con tope ±α·fy; el concreto desplazado
    por barras dentro del bloque se descuenta. φ según εt (C.9.3.2) con fy nominal.
    """
    fc, fy_eff, Es = mat.fc_MPa, alpha * mat.fy_MPa, mat.Es_MPa
    steel: list[tuple[float, float]] = [(l.area_mm2, h_mm - l.y_mm) for l in tension.layers]
    if compression is not None:
        steel += [(l.area_mm2, l.y_mm) for l in compression.layers]
    if not tension.layers or tension.area_mm2 <= 0:
        return FlexStrength(0.0, 0.0, 0.0, math.inf, 0.0, 0.9)
    dt = max(h_mm - l.y_mm for l in tension.layers)
    b1 = mat.beta1

    def forces(c: float) -> tuple[float, float, float]:
        a = min(b1 * c, h_mm)
        cc = 0.85 * fc * b_mm * a
        net = cc
        mom = cc * a / 2.0  # momento de fuerzas (compresión +) respecto a la fibra comprimida
        for area, y in steel:
            eps = EPS_CU * (c - y) / c
            sig = max(-fy_eff, min(fy_eff, Es * eps))
            f = area * (sig - 0.85 * fc) if (y < a and sig > 0) else area * sig
            net += f
            mom += f * y
        return net, mom, a

    lo, hi = 1e-6, 2.0 * h_mm
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if forces(mid)[0] > 0:
            hi = mid
        else:
            lo = mid
    c = 0.5 * (lo + hi)
    _, mom, a = forces(c)
    Mn = -mom / 1e6
    eps_t = EPS_CU * (dt - c) / c
    phi = phi_flexure_axial(eps_t, mat.eps_y)
    return FlexStrength(Mn, c, a, eps_t, dt, phi)


def mn_whitney(As_mm2: float, b_mm: float, d_mm: float, mat: Materials, alpha: float = 1.0) -> float:
    """Mn (kN·m) simplemente reforzada, acero en fluencia: As·αfy·(d − a/2)."""
    fy = alpha * mat.fy_MPa
    a = As_mm2 * fy / (0.85 * mat.fc_MPa * b_mm)
    return As_mm2 * fy * (d_mm - a / 2.0) / 1e6


# --------------------------------------------------------------------------- requerimientos


def as_needed(Mu_kNm: float, b_mm: float, d_mm: float, mat: Materials) -> Calc:
    """As requerido en una sección: max(As,resistencia, min(As,min, 4/3·As,resistencia)).

    C.10.2 (Whitney, φ = 0.90), C.10.5.1 y la excepción C.10.5.3 (que C.21.5.2.1 conserva en DES).
    Sin demanda (Mu ≈ 0) devuelve 0. inf si la sección no alcanza.
    """
    if abs(Mu_kNm) < 1e-9:
        return Calc(0.0, "mm²", "C.10.5.3", "Mu = 0 ⇒ As,req = 0")
    req = as_required_rect(Mu_kNm, b_mm, d_mm, mat)
    if math.isinf(req.value):
        return req
    amin = as_min_flexure(b_mm, d_mm, mat).value
    eff_min = min(amin, 4.0 / 3.0 * req.value)
    val = max(req.value, eff_min)
    return Calc(
        val, "mm²", "C.10.2, C.10.5.1, C.10.5.3",
        f"{req.equation} = {req.value:.0f} mm²; As,min = {amin:.0f}; 4/3·As = {4 / 3 * req.value:.0f} ⇒ As,req = {val:.0f} mm²",
    )


def as_for_nominal_mn(Mn_kNm: float, b_mm: float, d_mm: float, mat: Materials) -> float:
    """As (mm²) para alcanzar un Mn nominal dado (φ = 1, Whitney). inf si no alcanza."""
    if Mn_kNm <= 0:
        return 0.0
    return as_required_rect(Mn_kNm, b_mm, d_mm, mat, phi=1.0).value
