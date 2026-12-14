"""Servicio de elementos a flexión de losas, nervios y escaleras — NSR-10 C.9.5.

Funciones puras compartidas por `slab`, `joist` y `stair` (propuesta para
`engine.design.common.deflection` / `common.hmin`; ver reporte del módulo).

Unidades: mm, MPa, N·mm salvo indicación. Los momentos de servicio en kN·m.

Corrección frente a ARCO: `Ie` SIEMPRE con el momento de SERVICIO `Ma` (C.9.5.2.3);
ARCO usaba el momento mayorado `Mu`, lo que subestima la fisuración y la deflexión.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Sequence

from ..common.calc import Calc

OneWaySupport = Literal["simple", "one_end", "both_ends", "cantilever"]
OneWayMember = Literal["solid", "ribbed"]

# Tabla C.9.5(a): divisor de L (fy = 420 MPa, concreto de peso normal).
_TABLE_C95A: dict[OneWayMember, dict[OneWaySupport, float]] = {
    "solid": {"simple": 20.0, "one_end": 24.0, "both_ends": 28.0, "cantilever": 10.0},
    "ribbed": {"simple": 16.0, "one_end": 18.5, "both_ends": 21.0, "cantilever": 8.0},
}


def fy_factor_c95a(fy_MPa: float) -> float:
    """Nota (b) de la Tabla C.9.5(a): multiplicar por (0.4 + fy/700) si fy ≠ 420 MPa."""
    return 1.0 if abs(fy_MPa - 420.0) < 1e-9 else 0.4 + fy_MPa / 700.0


def h_min_one_way(L_m: float, support: OneWaySupport, member: OneWayMember, fy_MPa: float) -> Calc:
    """Tabla C.9.5(a) — espesor mínimo de losas macizas / nervadas en una dirección (mm).

    Aplica a elementos que NO soportan ni están ligados a particiones susceptibles de
    dañarse con deflexiones grandes; si las hay, además hay que calcular deflexiones.
    """
    div = _TABLE_C95A[member][support]
    k = fy_factor_c95a(fy_MPa)
    val = L_m * 1e3 / div * k
    eq = f"h_min = L/{div:g}·(0.4 + fy/700) = {L_m * 1e3:.0f}/{div:g}·{k:.3f}"
    return Calc(val, "mm", "C.9.5.2.1, Tabla C.9.5(a)", eq)


TwoWayPanel = Literal["exterior_no_edge_beam", "exterior_edge_beam", "interior"]

# Tabla C.9.5(c) — divisores de ln por fy (sin ábacos / con ábacos).
_TABLE_C95C: dict[float, dict[bool, tuple[float, float, float]]] = {
    280.0: {False: (33.0, 36.0, 36.0), True: (36.0, 40.0, 40.0)},
    420.0: {False: (30.0, 33.0, 33.0), True: (33.0, 36.0, 36.0)},
    520.0: {False: (28.0, 31.0, 31.0), True: (31.0, 34.0, 34.0)},
}
_PANEL_IDX = {"exterior_no_edge_beam": 0, "exterior_edge_beam": 1, "interior": 2}


def h_min_two_way_no_beams(ln_m: float, fy_MPa: float, panel: TwoWayPanel, drop_panels: bool) -> Calc:
    """C.9.5.3.2, Tabla C.9.5(c) — losas sin vigas interiores (αfm ≤ 0.2), en mm.

    Mínimos absolutos: 125 mm sin ábacos, 100 mm con ábacos (C.9.5.3.2 (a)/(b)).
    Para fy intermedio se interpola linealmente (nota de la tabla).
    """
    fys = sorted(_TABLE_C95C)
    fy = min(max(fy_MPa, fys[0]), fys[-1])
    i = _PANEL_IDX[panel]
    for lo, hi in zip(fys, fys[1:]):
        if lo <= fy <= hi:
            a, b = _TABLE_C95C[lo][drop_panels][i], _TABLE_C95C[hi][drop_panels][i]
            div = a + (b - a) * (fy - lo) / (hi - lo)
            break
    floor = 100.0 if drop_panels else 125.0
    raw = ln_m * 1e3 / div
    eq = f"h_min = ln/{div:.1f} = {ln_m * 1e3:.0f}/{div:.1f} = {raw:.0f} mm ≥ {floor:.0f} mm"
    return Calc(max(raw, floor), "mm", "C.9.5.3.2, Tabla C.9.5(c)", eq)


def h_min_two_way_with_beams(ln_m: float, fy_MPa: float, beta: float, alpha_fm: float) -> Calc:
    """C.9.5.3.3 — losas con vigas entre apoyos en todos los lados (mm).

    αfm ≤ 0.2 → usar Tabla C.9.5(c) (esta función lanza error);
    0.2 < αfm ≤ 2.0 → Ec. C.9-12, ≥ 125 mm;  αfm > 2.0 → Ec. C.9-13, ≥ 90 mm.
    β = luz libre larga / luz libre corta. El aumento del 10 % por borde discontinuo sin
    viga con αf ≥ 0.80 (C.9.5.3.3(d)) lo aplica quien llama.
    """
    if alpha_fm <= 0.2:
        raise ValueError("αfm ≤ 0.2: usar h_min_two_way_no_beams (Tabla C.9.5(c))")
    num = ln_m * 1e3 * (0.8 + fy_MPa / 1400.0)
    if alpha_fm <= 2.0:
        den = 36.0 + 5.0 * beta * (alpha_fm - 0.2)
        floor, eqn = 125.0, "C.9-12"
    else:
        den = 36.0 + 9.0 * beta
        floor, eqn = 90.0, "C.9-13"
    raw = num / den
    eq = f"h_min = ln(0.8 + fy/1400)/{den:.2f} = {raw:.0f} mm ≥ {floor:.0f} mm (Ec. {eqn})"
    return Calc(max(raw, floor), "mm", f"C.9.5.3.3, Ec. {eqn}", eq)


# --------------------------------------------------------------------------- secciones


@dataclass(frozen=True)
class GrossSection:
    """Sección bruta: rectangular (bf = bw) o T con ala de espesor hf arriba."""

    bw_mm: float
    h_mm: float
    bf_mm: float | None = None
    hf_mm: float = 0.0

    @property
    def is_T(self) -> bool:
        return self.bf_mm is not None and self.bf_mm > self.bw_mm and self.hf_mm > 0

    @property
    def area(self) -> float:
        if not self.is_T:
            return self.bw_mm * self.h_mm
        return self.bw_mm * self.h_mm + (self.bf_mm - self.bw_mm) * self.hf_mm  # type: ignore[operator]

    @property
    def y_top(self) -> float:
        """Distancia del centroide a la fibra superior (mm)."""
        if not self.is_T:
            return self.h_mm / 2.0
        bf, bw, h, hf = self.bf_mm, self.bw_mm, self.h_mm, self.hf_mm
        a_web, a_fl = bw * h, (bf - bw) * hf  # type: ignore[operator]
        return (a_web * h / 2.0 + a_fl * hf / 2.0) / (a_web + a_fl)

    @property
    def Ig(self) -> float:
        yc = self.y_top
        Ig = self.bw_mm * self.h_mm**3 / 12.0 + self.bw_mm * self.h_mm * (self.h_mm / 2.0 - yc) ** 2
        if self.is_T:
            bo = self.bf_mm - self.bw_mm  # type: ignore[operator]
            Ig += bo * self.hf_mm**3 / 12.0 + bo * self.hf_mm * (self.hf_mm / 2.0 - yc) ** 2
        return Ig

    def yt(self, tension_bottom: bool) -> float:
        """Distancia del centroide a la fibra en tracción (C.9.5.2.3)."""
        return self.h_mm - self.y_top if tension_bottom else self.y_top


def mcr_kNm(sec: GrossSection, fr_MPa: float, tension_bottom: bool) -> Calc:
    """C.9.5.2.3, Ec. C.9-9: Mcr = fr·Ig/yt."""
    yt = sec.yt(tension_bottom)
    val = fr_MPa * sec.Ig / yt / 1e6
    return Calc(val, "kN·m", "C.9.5.2.3", f"Mcr = fr·Ig/yt = {fr_MPa:.3f}·{sec.Ig:.4g}/{yt:.1f}")


def icr_mm4(b_comp_mm: float, d_mm: float, As_mm2: float, n: float, *,
            bw_mm: float | None = None, hf_mm: float = 0.0) -> tuple[float, float]:
    """Inercia fisurada transformada (sin acero a compresión). Devuelve (Icr, c).

    b_comp: ancho de la zona comprimida (ala si es T con compresión arriba).
    Si se da bw y el eje neutro cae bajo el ala (c > hf), se resuelve como T.
    """
    nA = n * As_mm2
    b = b_comp_mm
    c = (-nA + math.sqrt(nA**2 + 2.0 * b * nA * d_mm)) / b
    if bw_mm is not None and hf_mm > 0 and c > hf_mm and b > bw_mm:
        bo = b - bw_mm
        # bw·c²/2 + bo·hf·(c − hf/2) = nA(d − c)
        A = bw_mm / 2.0
        B = bo * hf_mm + nA
        C = -(bo * hf_mm**2 / 2.0 + nA * d_mm)
        c = (-B + math.sqrt(B * B - 4 * A * C)) / (2 * A)
        Icr = (bw_mm * c**3 / 3.0 + bo * hf_mm**3 / 12.0 + bo * hf_mm * (c - hf_mm / 2.0) ** 2
               + nA * (d_mm - c) ** 2)
        return Icr, c
    Icr = b * c**3 / 3.0 + nA * (d_mm - c) ** 2
    return Icr, c


def ie_branson(Mcr_kNm: float, Ma_kNm: float, Ig: float, Icr: float) -> Calc:
    """C.9.5.2.3, Ec. C.9-8: Ie = (Mcr/Ma)³Ig + [1 − (Mcr/Ma)³]Icr ≤ Ig, con Ma de SERVICIO."""
    Ma = abs(Ma_kNm)
    if Ma <= Mcr_kNm or Ma < 1e-12:
        return Calc(Ig, "mm⁴", "C.9.5.2.3", f"Ma = {Ma:.2f} ≤ Mcr = {Mcr_kNm:.2f} ⇒ Ie = Ig")
    r3 = (Mcr_kNm / Ma) ** 3
    val = min(r3 * Ig + (1.0 - r3) * Icr, Ig)
    return Calc(val, "mm⁴", "C.9.5.2.3, Ec. C.9-8",
                f"Ie = ({Mcr_kNm:.2f}/{Ma:.2f})³·{Ig:.4g} + [1 − ({Mcr_kNm:.2f}/{Ma:.2f})³]·{Icr:.4g}")


def lambda_delta(rho_prime: float, xi: float = 2.0) -> Calc:
    """C.9.5.2.5, Ec. C.9-11: λΔ = ξ/(1 + 50ρ'); ξ = 2.0 para 5 años o más."""
    val = xi / (1.0 + 50.0 * rho_prime)
    return Calc(val, "-", "C.9.5.2.5", f"λΔ = ξ/(1 + 50ρ') = {xi}/(1 + 50·{rho_prime:.5f})")


MemberUse = Literal["floor", "roof"]
Partitions = Literal["none", "not_damageable", "damageable"]


def deflection_limits(L_m: float, use: MemberUse, partitions: Partitions) -> dict[str, tuple[float, str]]:
    """Tabla C.9.5(b): límites (mm) por id → (límite, descripción).

    - "live": deflexión inmediata por carga viva: L/360 (pisos) o L/180 (cubiertas planas).
    - "after": deflexión que ocurre después de unir los elementos no estructurales (diferida
      por cargas sostenidas + inmediata por viva adicional): L/480 si hay elementos
      susceptibles de daño, L/240 si no. No se verifica si `partitions == "none"`.
    """
    L = L_m * 1e3
    out: dict[str, tuple[float, str]] = {}
    if use == "floor":
        out["live"] = (L / 360.0, "L/360 (piso, viva inmediata)")
    else:
        out["live"] = (L / 180.0, "L/180 (cubierta plana, viva inmediata)")
    if partitions == "damageable":
        out["after"] = (L / 480.0, "L/480 (elementos no estructurales susceptibles de daño)")
    elif partitions == "not_damageable":
        out["after"] = (L / 240.0, "L/240 (elementos no estructurales no susceptibles de daño)")
    return out


def deflection_from_curvature(xs_m: Sequence[float], kappa_per_m: Sequence[float], *,
                              cantilever: bool = False) -> list[float]:
    """Doble integración numérica (trapecios) de la curvatura κ(x) = M/(Ec·Ie) [1/m].

    Convención: M > 0 = momento positivo (tracción abajo). Devuelve la flecha δ(x) en
    metros, POSITIVA HACIA ABAJO (δ = −y con y'' = κ).
    Apoyos: y(0) = y(L) = 0 (vano entre apoyos; los momentos ya incluyen los de extremo),
    o voladizo empotrado en x = 0: y(0) = y'(0) = 0.
    """
    n = len(xs_m)
    if n < 3:
        raise ValueError("Se requieren al menos 3 estaciones para integrar la curvatura")
    th = [0.0] * n
    for i in range(1, n):
        th[i] = th[i - 1] + 0.5 * (kappa_per_m[i] + kappa_per_m[i - 1]) * (xs_m[i] - xs_m[i - 1])
    y = [0.0] * n
    for i in range(1, n):
        y[i] = y[i - 1] + 0.5 * (th[i] + th[i - 1]) * (xs_m[i] - xs_m[i - 1])
    if cantilever:
        return [-yi for yi in y]
    L = xs_m[-1] - xs_m[0]
    return [-(yi - y[-1] * (x - xs_m[0]) / L) for x, yi in zip(xs_m, y)]


def max_abs(values: Sequence[float]) -> float:
    return max((abs(v) for v in values), default=0.0)
