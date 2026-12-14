"""Cortante en dos direcciones (punzonamiento) en losas sin vigas — NSR-10 C.11.11, C.13.5.3.

Sección crítica a d/2 de la cara de una columna rectangular (C.11.11.1.2) para columnas
interiores, de borde y de esquina; transferencia de momento por excentricidad del cortante
(C.11.11.7.2, C.13.5.3.2) con Jc calculado por lados de la sección crítica. Sin las
modificaciones opcionales de γv de C.13.5.3.3 (conservador).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.materials import Materials
from .inputs import ColumnPosition

PHI_PUNCH = 0.75  # C.9.3.2.3


@dataclass(frozen=True)
class CriticalSection:
    b1_mm: float  # dimensión de la sección crítica en x
    b2_mm: float  # en y
    b0_mm: float
    d_mm: float
    # lados: (orientación "x"|"y", longitud, coordenada fija, coordenada inicial) en mm
    sides: tuple[tuple[str, float, float, float], ...]
    alpha_s: float

    @property
    def Ac(self) -> float:
        return self.b0_mm * self.d_mm


def critical_section(c1_mm: float, c2_mm: float, d_mm: float, position: ColumnPosition) -> CriticalSection:
    """Origen en la cara exterior (borde libre) o en la esquina de la sección crítica."""
    if position == "interior":
        b1, b2 = c1_mm + d_mm, c2_mm + d_mm
        sides = (("x", b1, 0.0, 0.0), ("x", b1, b2, 0.0), ("y", b2, 0.0, 0.0), ("y", b2, b1, 0.0))
        a_s = 40.0
    elif position == "edge":  # borde libre en x = 0
        b1, b2 = c1_mm + d_mm / 2.0, c2_mm + d_mm
        sides = (("x", b1, 0.0, 0.0), ("x", b1, b2, 0.0), ("y", b2, b1, 0.0))
        a_s = 30.0
    elif position == "corner":  # bordes libres en x = 0 y y = 0
        b1, b2 = c1_mm + d_mm / 2.0, c2_mm + d_mm / 2.0
        sides = (("x", b1, b2, 0.0), ("y", b2, b1, 0.0))
        a_s = 20.0
    else:
        raise ValueError(f"Posición de columna desconocida: {position}")
    b0 = sum(s[1] for s in sides)
    return CriticalSection(b1, b2, b0, d_mm, sides, a_s)


def vc_two_way_MPa(cs: CriticalSection, c1_mm: float, c2_mm: float, mat: Materials) -> tuple[float, str]:
    """C.11.11.2.1: vc = min(0.17(1 + 2/β), 0.083(αs·d/b0 + 2), 0.33)·λ√f'c (esfuerzo, MPa)."""
    beta = max(c1_mm, c2_mm) / min(c1_mm, c2_mm)
    k = mat.lambda_ * mat.sqrt_fc
    a = 0.17 * (1.0 + 2.0 / beta) * k
    b = 0.083 * (cs.alpha_s * cs.d_mm / cs.b0_mm + 2.0) * k
    c = 0.33 * k
    v = min(a, b, c)
    eq = (f"vc = min(0.17(1+2/{beta:.2f}), 0.083({cs.alpha_s:.0f}·{cs.d_mm:.0f}/{cs.b0_mm:.0f}+2), 0.33)"
          f"·λ√f'c = min({a:.3f}, {b:.3f}, {c:.3f}) = {v:.3f} MPa")
    return v, eq


def polar_props(cs: CriticalSection, axis: str) -> tuple[float, float]:
    """(Jc [mm⁴], c_AB [mm]) para momento que actúa en la dirección `axis` ("x" o "y").

    Lados paralelos a `axis`: d·l³/12 + l·d³/12 + l·d·(xc − x̄)²; perpendiculares: l·d·(x − x̄)².
    """
    d = cs.d_mm
    parts: list[tuple[float, float]] = []  # (área, coordenada del centroide)
    for orient, l, fixed, start in cs.sides:
        if orient == axis:
            parts.append((l * d, start + l / 2.0))
        else:
            parts.append((l * d, fixed))
    A = sum(p[0] for p in parts)
    xb = sum(a * x for a, x in parts) / A
    J = 0.0
    for orient, l, fixed, start in cs.sides:
        if orient == axis:
            J += d * l**3 / 12.0 + l * d**3 / 12.0 + l * d * (start + l / 2.0 - xb) ** 2
        else:
            J += l * d * (fixed - xb) ** 2
    # c_AB: distancia del centroide a los lados perpendiculares a la dirección del momento
    # (cara interior en columnas de borde/esquina, donde el momento desbalanceado por gravedad
    # SUMA esfuerzo; ACI R11.11.7.2). En columnas interiores = b1/2.
    perp = [fixed for orient, _, fixed, _ in cs.sides if orient != axis]
    cmax = max(abs(p - xb) for p in perp)
    return J, cmax


def gamma_f(b1_mm: float, b2_mm: float) -> float:
    """C.13.5.3.2, Ec. C.13-1: γf = 1/(1 + (2/3)√(b1/b2)); b1 en la dirección del momento."""
    return 1.0 / (1.0 + (2.0 / 3.0) * math.sqrt(b1_mm / b2_mm))


@dataclass(frozen=True)
class PunchingResult:
    vu_MPa: float
    phi_vc_MPa: float
    Vu_kN: float
    governing_dir: str
    gamma_v: float
    equation: str


def punching_stress(cs: CriticalSection, Vu_kN: float, Mu_kNm: dict[str, float], c1_mm: float,
                    c2_mm: float, mat: Materials) -> PunchingResult:
    """vu = Vu/(b0·d) + γv·Mu·c/Jc (C.11.11.7.2) para cada dirección; gobierna la mayor."""
    v_direct = Vu_kN * 1e3 / cs.Ac
    vc, eq_vc = vc_two_way_MPa(cs, c1_mm, c2_mm, mat)
    best = (v_direct, "—", 0.0, "")
    for axis, M in Mu_kNm.items():
        if abs(M) < 1e-12:
            continue
        b1, b2 = (cs.b1_mm, cs.b2_mm) if axis == "x" else (cs.b2_mm, cs.b1_mm)
        gv = 1.0 - gamma_f(b1, b2)
        J, c = polar_props(cs, axis)
        v = v_direct + gv * abs(M) * 1e6 * c / J
        if v > best[0]:
            best = (v, axis, gv, f"γv·Mu·c/Jc = {gv:.3f}·{abs(M):.2f}e6·{c:.0f}/{J:.4g}")
    eq = (f"vu = Vu/(b0·d) [+ γv·Mu·c/Jc] = {Vu_kN:.1f}e3/({cs.b0_mm:.0f}·{cs.d_mm:.0f})"
          f"{' + ' + best[3] if best[3] else ''} = {best[0]:.3f} MPa; {eq_vc}")
    return PunchingResult(best[0], PHI_PUNCH * vc, Vu_kN, best[1], best[2], eq)
