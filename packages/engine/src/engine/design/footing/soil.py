"""Presión de contacto bajo zapata rígida y verificaciones geotécnicas — NSR-10 C.15.2.2, H.4.

Distribución lineal q(x, y) = max(0, a + b·x + c·y) (zapata rígida, suelo sin tracción).
Con contacto total es la fórmula clásica P/A ± M·c/I. Con contacto parcial se resuelven
(a, b, c) por Newton exacto: las ecuaciones de equilibrio son el gradiente de la función
convexa Φ = ½∫q₊² dA − P·(a + b·ex + c·ey), cuyo hessiano son los momentos geométricos
del área en contacto (los términos de frontera se anulan porque q = 0 en el eje neutro).
Converge globalmente con búsqueda lineal siempre que la resultante esté dentro de la planta.

Corrige respecto a ARCO/CivilCode: contacto parcial real (ARCO solo fallaba con qmin < 0),
presión de SERVICIO contra q_adm (CivilCode comparaba la mayorada), y la verificación
geotécnica NO usa el umbral C/D 0.895: se reporta como `ratio` q/q_adm con límite 1.0
(q_adm ya contiene el factor de seguridad de H.4).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..common.checks import cd_check, min_check, ratio_check
from ..types import Check, Demand
from .inputs import FootingGeometry, FootingInput

Point = tuple[float, float]


# --------------------------------------------------------------------------- geometría


def rect(x0: float, x1: float, y0: float, y1: float) -> list[Point]:
    """Rectángulo antihorario."""
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def clip(poly: Sequence[Point], nx: float, ny: float, t: float) -> list[Point]:
    """Sutherland–Hodgman: conserva la parte con nx·x + ny·y ≥ t."""
    out: list[Point] = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        dp = nx * p[0] + ny * p[1] - t
        dq = nx * q[0] + ny * q[1] - t
        if dp >= 0:
            out.append(p)
        if (dp >= 0) != (dq >= 0):
            r = dp / (dp - dq)
            out.append((p[0] + r * (q[0] - p[0]), p[1] + r * (q[1] - p[1])))
    return out


def clip_box(poly: Sequence[Point], x0: float, x1: float, y0: float, y1: float) -> list[Point]:
    out = clip(poly, 1.0, 0.0, x0)
    out = clip(out, -1.0, 0.0, -x1)
    out = clip(out, 0.0, 1.0, y0)
    return clip(out, 0.0, -1.0, -y1)


@dataclass(frozen=True)
class Moments:
    """∫dA, ∫x, ∫y, ∫x², ∫y², ∫xy sobre un polígono."""

    A: float = 0.0
    Sx: float = 0.0
    Sy: float = 0.0
    Ixx: float = 0.0
    Iyy: float = 0.0
    Ixy: float = 0.0


def moments(poly: Sequence[Point]) -> Moments:
    n = len(poly)
    if n < 3:
        return Moments()
    A = Sx = Sy = Ixx = Iyy = Ixy = 0.0
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cr = x0 * y1 - x1 * y0
        A += cr
        Sx += (x0 + x1) * cr
        Sy += (y0 + y1) * cr
        Ixx += (x0 * x0 + x0 * x1 + x1 * x1) * cr
        Iyy += (y0 * y0 + y0 * y1 + y1 * y1) * cr
        Ixy += (x0 * y1 + 2 * x0 * y0 + 2 * x1 * y1 + x1 * y0) * cr
    s = 1.0 if A >= 0 else -1.0
    return Moments(s * A / 2, s * Sx / 6, s * Sy / 6, s * Ixx / 12, s * Iyy / 12, s * Ixy / 24)


# --------------------------------------------------------------------------- campo de presión


@dataclass(frozen=True)
class PressureField:
    """q(x, y) = max(0, a + b·x + c·y) en kPa sobre la planta B×L centrada en el origen."""

    a: float
    b: float
    c: float
    B: float
    L: float
    P: float
    ex: float
    ey: float

    @property
    def footing(self) -> list[Point]:
        return rect(-self.B / 2, self.B / 2, -self.L / 2, self.L / 2)

    def _contact(self, poly: Sequence[Point]) -> list[Point]:
        if abs(self.b) + abs(self.c) < 1e-14:
            return list(poly) if self.a > 0 else []
        return clip(poly, self.b, self.c, -self.a)

    @property
    def contact_polygon(self) -> list[Point]:
        return self._contact(self.footing)

    @property
    def contact_ratio(self) -> float:
        return moments(self.contact_polygon).A / (self.B * self.L)

    def linear(self, x: float, y: float) -> float:
        return self.a + self.b * x + self.c * y

    @property
    def q_max(self) -> float:
        return max(self.linear(x, y) for x, y in self.footing)

    @property
    def q_min_linear(self) -> float:
        """Mínimo del plano (negativo ⇒ hay levantamiento en esa esquina)."""
        return min(self.linear(x, y) for x, y in self.footing)

    @property
    def full_contact(self) -> bool:
        return self.q_min_linear >= -1e-9 * max(1.0, self.q_max)

    def integrate(self, x0: float, x1: float, y0: float, y1: float) -> tuple[float, float, float]:
        """(∫q, ∫q·x, ∫q·y) sobre el rectángulo dado ∩ planta ∩ contacto. kN, kN·m."""
        reg = clip_box(rect(x0, x1, y0, y1), -self.B / 2, self.B / 2, -self.L / 2, self.L / 2)
        m = moments(self._contact(reg))
        a, b, c = self.a, self.b, self.c
        return (
            a * m.A + b * m.Sx + c * m.Sy,
            a * m.Sx + b * m.Ixx + c * m.Ixy,
            a * m.Sy + b * m.Ixy + c * m.Iyy,
        )


def solve_pressure(P: float, ex: float, ey: float, B: float, L: float) -> PressureField | None:
    """Distribución de presiones para la carga P (kN) aplicada en (ex, ey) respecto al centroide.

    None si P ≤ 0 o la resultante no cae estrictamente dentro de la planta (sin equilibrio).
    """
    if P <= 0 or abs(ex) >= B / 2 or abs(ey) >= L / 2:
        return None
    A = B * L
    a, b, c = P / A, 12 * P * ex / (L * B**3), 12 * P * ey / (B * L**3)
    fld = PressureField(a, b, c, B, L, P, ex, ey)
    if fld.full_contact:
        return fld

    def state(a: float, b: float, c: float) -> tuple[float, list[float], list[list[float]]]:
        f = PressureField(a, b, c, B, L, P, ex, ey)
        m = moments(f.contact_polygon)
        g = [
            a * m.A + b * m.Sx + c * m.Sy - P,
            a * m.Sx + b * m.Ixx + c * m.Ixy - P * ex,
            a * m.Sy + b * m.Ixy + c * m.Iyy - P * ey,
        ]
        q2 = (a * a * m.A + b * b * m.Ixx + c * c * m.Iyy
              + 2 * a * b * m.Sx + 2 * a * c * m.Sy + 2 * b * c * m.Ixy)
        phi = 0.5 * q2 - P * (a + b * ex + c * ey)
        H = [[m.A, m.Sx, m.Sy], [m.Sx, m.Ixx, m.Ixy], [m.Sy, m.Ixy, m.Iyy]]
        return phi, g, H

    phi, g, H = state(a, b, c)
    scale = [1.0, 1.0 / B, 1.0 / L]
    for _ in range(200):
        if math.sqrt(sum((gi * si) ** 2 for gi, si in zip(g, scale, strict=True))) < 1e-10 * P:
            break
        delta = _solve3(H, [-gi for gi in g])
        if delta is None:
            break
        slope = sum(gi * di for gi, di in zip(g, delta, strict=True))
        t = 1.0
        for _ in range(60):
            na, nb, nc = a + t * delta[0], b + t * delta[1], c + t * delta[2]
            nphi, ng, nH = state(na, nb, nc)
            if nH[0][0] > 0 and nphi <= phi + 1e-4 * t * slope:
                break
            t *= 0.5
        else:
            break
        a, b, c, phi, g, H = na, nb, nc, nphi, ng, nH
    return PressureField(a, b, c, B, L, P, ex, ey)


def _solve3(M: list[list[float]], r: list[float]) -> list[float] | None:
    """Gauss con pivoteo parcial para 3×3."""
    A = [row[:] + [ri] for row, ri in zip(M, r, strict=True)]
    for i in range(3):
        p = max(range(i, 3), key=lambda k: abs(A[k][i]))
        if abs(A[p][i]) < 1e-18:
            return None
        A[i], A[p] = A[p], A[i]
        for k in range(i + 1, 3):
            f = A[k][i] / A[i][i]
            for j in range(i, 4):
                A[k][j] -= f * A[i][j]
    x = [0.0, 0.0, 0.0]
    for i in (2, 1, 0):
        x[i] = (A[i][3] - sum(A[i][j] * x[j] for j in range(i + 1, 3))) / A[i][i]
    return x


# --------------------------------------------------------------------------- cargas en la base


@dataclass(frozen=True)
class BaseActions:
    """Resultante en la base de la zapata respecto a su centroide."""

    combo: str
    N: float  # kN (incluye pesos si se pidieron)
    Mx: float  # kN·m (mano derecha)
    My: float
    H: float  # cortante horizontal resultante (kN)
    seismic: bool
    W: float = 0.0  # pesos incluidos (kN)

    @property
    def ex(self) -> float:
        return self.My / self.N if self.N > 0 else math.inf

    @property
    def ey(self) -> float:
        return -self.Mx / self.N if self.N > 0 else math.inf


def self_weights(inp: FootingInput, g: FootingGeometry) -> tuple[float, float, float]:
    """(W total, ΔMx, ΔMy) de zapata + pedestal + relleno sobre la zapata (kN, kN·m)."""
    if inp.Df_m < g.h_m:
        raise ValueError(f"Df = {inp.Df_m} m < h = {g.h_m} m")
    hs = inp.Df_m - g.h_m
    Ac = inp.column.area_m2
    w_ftg = g.area_m2 * g.h_m * inp.gamma_c_kN_m3
    w_ped = Ac * hs * inp.gamma_c_kN_m3
    w_soil = (g.area_m2 - Ac) * hs * inp.soil.gamma_kN_m3
    dw = (inp.gamma_c_kN_m3 - inp.soil.gamma_kN_m3) * Ac * hs  # excentricidad del pedestal vs relleno
    return w_ftg + w_ped + w_soil, -dw * g.col_y_m, dw * g.col_x_m


def base_actions(d: Demand, inp: FootingInput, g: FootingGeometry, *, with_weight: bool) -> BaseActions:
    lever = inp.shear_lever_m if inp.shear_lever_m is not None else g.h_m
    P, Mx, My, Vx, Vy = d.P, d.M2, d.M3, d.V2, d.V3
    Mx_c = Mx - Vy * lever - P * g.col_y_m
    My_c = My + Vx * lever + P * g.col_x_m
    W = 0.0
    if with_weight:
        W, dMx, dMy = self_weights(inp, g)
        Mx_c += dMx
        My_c += dMy
    return BaseActions(d.combo, P + W, Mx_c, My_c, math.hypot(Vx, Vy), d.seismic, W)


# --------------------------------------------------------------------------- verificaciones


def soil_checks_for(
    d: Demand, inp: FootingInput, g: FootingGeometry, company: dict[str, object]
) -> tuple[list[Check], BaseActions, PressureField | None]:
    """FTG-EQ, FTG-BRG, FTG-CONTACT (y FTG-SLIDE si hay μ) para una combinación de servicio."""
    act = base_actions(d, inp, g, with_weight=True)
    soil = inp.soil
    out: list[Check] = []
    B, L = g.B_m, g.L_m
    fld = solve_pressure(act.N, act.ex, act.ey, B, L) if act.N > 0 else None
    rel = math.inf if act.N <= 0 else max(abs(act.ex) / (B / 2), abs(act.ey) / (L / 2))
    out.append(ratio_check(
        "FTG-EQ", "C.15.2.2, H.4", "Resultante de servicio dentro de la planta (equilibrio)",
        rel, 1.0, combo=d.combo,
        equation=f"N = {act.N:.1f} kN; ex = {act.ex:.3f} m, ey = {act.ey:.3f} m; "
                 f"max(|ex|/(B/2), |ey|/(L/2)) = {rel:.3f} < 1",
    ))
    q_adm = soil.q_adm(act.seismic)
    if fld is None:
        out.append(ratio_check("FTG-BRG", "C.15.2.2, H.4", "Presión de contacto de servicio ≤ q_adm",
                               math.inf, 1.0, unit="kPa", combo=d.combo,
                               equation="Sin equilibrio: la resultante sale de la planta"))
        out.append(replace(min_check("FTG-CONTACT", "H.4 [EMPRESA]", "Área en contacto mínima", 0.0, 1.0),
                           governing_combo=d.combo))
        return out, act, None
    q_max = fld.q_max
    over = soil.gamma_kN_m3 * inp.Df_m if soil.q_adm_is_net else 0.0
    q_eff = q_max - over
    kind = "neta" if soil.q_adm_is_net else "bruta"
    out.append(ratio_check(
        "FTG-BRG", "C.15.2.2, H.4", f"Presión de contacto de servicio ≤ q_adm ({kind})",
        q_eff / q_adm, 1.0, unit="kPa", combo=d.combo,
        equation=(f"N = P + W = {act.N - act.W:.1f} + {act.W:.1f} kN; q_max = {q_max:.1f} kPa"
                  + (f" − γs·Df = {over:.1f}" if over else "")
                  + f"; q/q_adm = {q_eff:.1f}/{q_adm:.1f} = {q_eff / q_adm:.3f} ≤ 1.0"),
        note="Geotécnica: límite 1.0 (q_adm ya incluye el FS de H.4); no se aplica el umbral C/D.",
    ))
    req = float(company.get("min_contact_seismic" if act.seismic else "min_contact_static",
                            0.75 if act.seismic else 1.0))
    cr = fld.contact_ratio
    out.append(replace(min_check(
        "FTG-CONTACT", "H.4 [EMPRESA]",
        f"Fracción de la base en contacto ≥ {req:.2f} ({'sismo' if act.seismic else 'estático'})",
        cr, req,
        equation=f"A_contacto/A = {cr:.3f} ≥ {req:.2f}; q_min(plano) = {fld.q_min_linear:.1f} kPa",
        note="[EMPRESA] 1.0 estático (sin levantamiento), 0.75 sismo (equivale a e ≤ B/4 uniaxial).",
    ), governing_combo=d.combo))
    if soil.mu_base is not None and act.H > 1e-9:
        fs_req = float(company.get("fs_sliding", 1.5))
        out.append(cd_check(
            "FTG-SLIDE", "H.4 [EMPRESA]", "Deslizamiento: FS = μ·N/H",
            soil.mu_base * act.N, act.H, umbral=fs_req, unit="kN", combo=d.combo,
            equation=f"FS = {soil.mu_base:.2f}·{act.N:.1f}/{act.H:.1f} = "
                     f"{soil.mu_base * act.N / act.H:.2f} ≥ {fs_req}",
        ))
    return out, act, fld
