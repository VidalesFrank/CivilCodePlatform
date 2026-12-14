"""Presiones horizontales sobre el muro de sótano (kPa = kN/m por metro de muro).

Estado en reposo (H.6.4.4: muros perimetrales de cimentación ⇒ "por lo menos los del suelo en
estado de reposo"): p_H = K0·σ'v(z) + γw·(zw); sobrecarga p = K0·q (H.6.6, se combina por separado).
Sismo (H.6.8, coeficiente de H.5.2.5: kh = (Kst/amax)·amax):
    Wood (muro rígido):      p = kh·γ·Hs uniforme en la altura retenida        (ΔPE = kh·γ·Hs²)
    Seed-Whitman:            p = 0.75·kh·γ·Hs·(1 − z/Hs), máximo arriba          (ΔPE = 3/8·kh·γ·Hs²)
z = profundidad bajo la superficie; Hs = altura retenida sobre la base del muro.

Combinaciones NSR-10 B.2.4.2 (H incluye el agua en el suelo; L/D la sobrecarga según su origen):
    B.2.4-1  1.4D
    B.2.4-2  1.2D + 1.6L + 1.6H
    B.2.4-7  0.9D + 1.0E + 1.6H          (B.2.4-5 no contiene H)
Servicio (reacciones informativas): D + L + H.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .inputs import BasementWallInput, SeismicMethod, SurchargeKind

Pressure = Callable[[float], float]


@dataclass(frozen=True)
class LoadCases:
    H: Pressure
    L: Pressure
    D: Pressure
    E: Pressure | None
    breakpoints: tuple[float, ...]
    K0: float
    kh: float


def load_cases(inp: BasementWallInput) -> LoadCases:
    s = inp.soil
    K0 = s.K0h
    ground = s.ground_elev_m
    w = inp.water_elev_m
    gw = inp.gamma_w_kN_m3
    gsub = (s.gamma_sat_kN_m3 or s.gamma_kN_m3) - gw
    base = inp.geometry.base

    def sigma_v_eff(y: float) -> float:
        z = ground - y
        if z <= 0:
            return 0.0
        if w is None:
            return s.gamma_kN_m3 * z
        zw = max(ground - w, 0.0)  # profundidad del nivel freático
        return s.gamma_kN_m3 * min(z, zw) + gsub * max(z - zw, 0.0)

    def H(y: float) -> float:
        p = K0 * sigma_v_eff(y)
        if w is not None and y < w:
            p += gw * (w - y)
        return p

    qL = sum(x.q_kPa for x in inp.surcharges if x.kind == SurchargeKind.LIVE)
    qD = sum(x.q_kPa for x in inp.surcharges if x.kind == SurchargeKind.DEAD)

    def L(y: float) -> float:
        return K0 * qL if y < ground else 0.0

    def D(y: float) -> float:
        return K0 * qD if y < ground else 0.0

    E: Pressure | None = None
    kh = 0.0
    if inp.seismic is not None:
        kh = inp.seismic.kh
        Hs = ground - base
        g = s.gamma_kN_m3
        if inp.seismic.method == SeismicMethod.WOOD:
            def E(y: float) -> float:  # noqa: E306
                return kh * g * Hs if base <= y < ground else 0.0
        else:
            def E(y: float) -> float:  # noqa: E306
                if not base <= y < ground:
                    return 0.0
                z = ground - y
                return 0.75 * kh * g * Hs * (1.0 - z / Hs)

    bps = tuple(sorted({b for b in (ground, w) if b is not None}))
    return LoadCases(H, L, D, E, bps, K0, kh)


@dataclass(frozen=True)
class Combo:
    name: str
    clause: str
    fH: float
    fL: float
    fD: float
    fE: float
    seismic: bool = False


def strength_combos(inp: BasementWallInput) -> tuple[Combo, ...]:
    has_D = any(x.kind == SurchargeKind.DEAD and x.q_kPa > 0 for x in inp.surcharges)
    out = [Combo("1.2D+1.6L+1.6H", "B.2.4-2", 1.6, 1.6, 1.2, 0.0)]
    if has_D:
        out.insert(0, Combo("1.4D", "B.2.4-1", 0.0, 0.0, 1.4, 0.0))
    if inp.seismic is not None:
        out.append(Combo("0.9D+1.0E+1.6H", "B.2.4-7", 1.6, 0.0, 0.9, 1.0, True))
    return tuple(out)


SERVICE = Combo("D+L+H", "B.2.3-2", 1.0, 1.0, 1.0, 0.0)


def combined(lc: LoadCases, c: Combo) -> Pressure:
    def p(y: float) -> float:
        v = c.fH * lc.H(y) + c.fL * lc.L(y) + c.fD * lc.D(y)
        if c.fE and lc.E is not None:
            v += c.fE * lc.E(y)
        return v

    return p
