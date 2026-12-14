"""Cortante en elementos de concreto reforzado — NSR-10 C.11.

Entradas en mm, MPa, kN. Salidas en kN (fuerzas) o mm² (áreas) o mm (separaciones).
"""

from __future__ import annotations

import math

from .calc import Calc
from .materials import Materials


def vc_simple(bw_mm: float, d_mm: float, mat: Materials) -> Calc:
    """C.11.2.1.1: Vc = 0.17·λ·√f'c·bw·d."""
    val = 0.17 * mat.lambda_ * mat.sqrt_fc * bw_mm * d_mm / 1e3
    return Calc(val, "kN", "C.11.2.1.1", f"Vc = 0.17·{mat.lambda_:.2f}·{mat.sqrt_fc:.3f}·{bw_mm:.0f}·{d_mm:.0f}")


def vc_with_axial(bw_mm: float, d_mm: float, Ag_mm2: float, Nu_kN: float, mat: Materials) -> Calc:
    """C.11.2.1.2 (compresión, Nu > 0) y C.11.2.2.3 (tracción, Nu < 0).

    Compresión: Vc = 0.17(1 + Nu/(14Ag))λ√f'c·bw·d.
    Tracción:   Vc = 0.17(1 + 0.29Nu/Ag)λ√f'c·bw·d ≥ 0   (Nu negativo).
    """
    Nu = Nu_kN * 1e3  # N
    if Nu >= 0:
        k = 1.0 + Nu / (14.0 * Ag_mm2)
        clause = "C.11.2.1.2"
    else:
        k = max(0.0, 1.0 + 0.29 * Nu / Ag_mm2)
        clause = "C.11.2.2.3"
    val = 0.17 * k * mat.lambda_ * mat.sqrt_fc * bw_mm * d_mm / 1e3
    return Calc(val, "kN", clause, f"Vc = 0.17·{k:.3f}·λ√f'c·bw·d")


def vs(Av_mm2: float, s_mm: float, d_mm: float, mat: Materials) -> Calc:
    """C.11.4.7.2: Vs = Av·fyt·d/s."""
    val = Av_mm2 * mat.fyt * d_mm / s_mm / 1e3
    return Calc(val, "kN", "C.11.4.7.2", f"Vs = {Av_mm2:.0f}·{mat.fyt:.0f}·{d_mm:.0f}/{s_mm:.0f}")


def vs_max(bw_mm: float, d_mm: float, mat: Materials) -> Calc:
    """C.11.4.7.9: Vs ≤ 0.66·√f'c·bw·d (si no, aumentar la sección)."""
    val = 0.66 * mat.sqrt_fc * bw_mm * d_mm / 1e3
    return Calc(val, "kN", "C.11.4.7.9", f"Vs,max = 0.66·{mat.sqrt_fc:.3f}·{bw_mm:.0f}·{d_mm:.0f}")


def av_min(bw_mm: float, s_mm: float, mat: Materials) -> Calc:
    """C.11.4.6.3: Av,min = max(0.062√f'c, 0.35)·bw·s/fyt."""
    k = max(0.062 * math.sqrt(mat.fc_MPa), 0.35)
    val = k * bw_mm * s_mm / mat.fyt
    return Calc(val, "mm²", "C.11.4.6.3", f"Av,min = {k:.3f}·{bw_mm:.0f}·{s_mm:.0f}/{mat.fyt:.0f}")


def s_max_shear(d_mm: float, Vs_kN: float, bw_mm: float, mat: Materials) -> Calc:
    """C.11.4.5.1/3: s ≤ min(d/2, 600); si Vs > 0.33√f'c·bw·d ⇒ s ≤ min(d/4, 300)."""
    lim = 0.33 * mat.sqrt_fc * bw_mm * d_mm / 1e3
    if Vs_kN > lim:
        return Calc(min(d_mm / 4.0, 300.0), "mm", "C.11.4.5.3", f"Vs > {lim:.0f} kN ⇒ s ≤ min(d/4, 300)")
    return Calc(min(d_mm / 2.0, 600.0), "mm", "C.11.4.5.1", "s ≤ min(d/2, 600)")


def s_required(Vu_kN: float, phi: float, Vc_kN: float, Av_mm2: float, d_mm: float, mat: Materials) -> Calc:
    """Separación requerida por resistencia: s = Av·fyt·d / (Vu/φ − Vc). inf si no se requiere."""
    vs_req = abs(Vu_kN) / phi - Vc_kN
    if vs_req <= 0:
        return Calc(math.inf, "mm", "C.11.4.7.2", f"Vu/φ − Vc = {vs_req:.1f} kN ≤ 0")
    val = Av_mm2 * mat.fyt * d_mm / (vs_req * 1e3)
    return Calc(val, "mm", "C.11.4.7.2", f"s = Av·fyt·d/(Vu/φ − Vc) = {Av_mm2:.0f}·{mat.fyt:.0f}·{d_mm:.0f}/({vs_req:.1f}e3)")
