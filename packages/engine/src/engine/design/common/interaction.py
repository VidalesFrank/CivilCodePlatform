"""Diagramas de interacción P-M normativos para secciones arbitrarias — NSR-10 C.10.2, C.10.3, C.9.3.2.

Núcleo compartido por columnas, muros y pilas (ver methodology/02_columnas.md §9).

Hipótesis (C.10.2): secciones planas; εcu = 0.003; acero elastoplástico (Es = 200 GPa);
bloque rectangular de Whitney 0.85·f'c en profundidad a = β1·c; concreto a tracción nulo;
el concreto desplazado por las barras en el bloque se descuenta.
φ variable con εt (C.9.3.2.2); φPn ≤ φ·0.80·P₀ con estribos y φ·0.85·P₀ con espiral (C.10.3.6).

La sección es un polígono (con huecos opcionales), así que el mismo código sirve para
rectangulares, T, L, circulares, huecas y muros con aletas. El eje neutro puede tener
cualquier ángulo, lo que permite flexión biaxial por contorno de carga (compatibilidad
de deformaciones, sin Bresler).

Convenciones: x, y en mm; P > 0 compresión (kN); Mx > 0 comprime la fibra +y y My > 0 comprime
la fibra +x (kN·m), ambos respecto al centroide bruto.

Corrige el bug A1 de ARCO: si Pu cae fuera del diagrama la verificación NO devuelve 0 (que
haría parecer segura una columna sobrecargada) sino C/D < 1 con estado explícito.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from .materials import EPS_CU, Materials
from .phi import PHI_TENSION_CONTROLLED, phi_flexure_axial

Point = tuple[float, float]
Polygon = tuple[Point, ...]

# --------------------------------------------------------------------------- geometría


def _area_centroid(poly: Sequence[Point]) -> tuple[float, float, float]:
    """Área (con signo según orientación) y centroide (shoelace)."""
    a = cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    a *= 0.5
    if abs(a) < 1e-12:
        return 0.0, 0.0, 0.0
    return a, cx / (6.0 * a), cy / (6.0 * a)


def _clip_halfplane(poly: Sequence[Point], nx: float, ny: float, t: float) -> list[Point]:
    """Sutherland–Hodgman: conserva la parte con nx·x + ny·y ≥ t."""
    out: list[Point] = []
    n = len(poly)
    if n == 0:
        return out
    for i in range(n):
        p = poly[i]
        q = poly[(i + 1) % n]
        dp = nx * p[0] + ny * p[1] - t
        dq = nx * q[0] + ny * q[1] - t
        if dp >= 0:
            out.append(p)
        if (dp >= 0) != (dq >= 0):
            r = dp / (dp - dq)
            out.append((p[0] + r * (q[0] - p[0]), p[1] + r * (q[1] - p[1])))
    return out


@dataclass(frozen=True)
class RebarPoint:
    x_mm: float
    y_mm: float
    area_mm2: float


@dataclass(frozen=True)
class Section:
    outer: Polygon
    bars: tuple[RebarPoint, ...]
    holes: tuple[Polygon, ...] = ()
    spiral: bool = False  # refuerzo transversal en espiral (φ y P₀ de C.9.3.2.2a / C.10.3.6.1)

    def __post_init__(self) -> None:
        if len(self.outer) < 3:
            raise ValueError("La sección necesita al menos 3 vértices")
        if not self.bars:
            raise ValueError("La sección no tiene barras")

    @cached_property
    def _props(self) -> tuple[float, float, float]:
        a, cx, cy = _area_centroid(self.outer)
        a, sx, sy = abs(a), abs(a) * cx, abs(a) * cy
        for h in self.holes:
            ah, hx, hy = _area_centroid(h)
            ah = abs(ah)
            a -= ah
            sx -= ah * hx
            sy -= ah * hy
        return a, sx / a, sy / a

    @property
    def Ag_mm2(self) -> float:
        return self._props[0]

    @property
    def centroid(self) -> Point:
        return self._props[1], self._props[2]

    @property
    def Ast_mm2(self) -> float:
        return sum(b.area_mm2 for b in self.bars)

    @property
    def rho(self) -> float:
        return self.Ast_mm2 / self.Ag_mm2

    def compressed_area(self, nx: float, ny: float, t: float) -> tuple[float, float, float]:
        """Área y centroide de la parte con n·p ≥ t (descontando huecos)."""
        a, cx, cy = _area_centroid(_clip_halfplane(self.outer, nx, ny, t))
        a = abs(a)
        sx, sy = a * cx, a * cy
        for h in self.holes:
            ah, hx, hy = _area_centroid(_clip_halfplane(h, nx, ny, t))
            ah = abs(ah)
            a -= ah
            sx -= ah * hx
            sy -= ah * hy
        if a <= 1e-9:
            return 0.0, 0.0, 0.0
        return a, sx / a, sy / a


# --------------------------------------------------------------------------- fábricas


def rectangle(b_mm: float, h_mm: float) -> Polygon:
    """Rectángulo centrado en el origen: b en x, h en y."""
    x, y = b_mm / 2.0, h_mm / 2.0
    return ((-x, -y), (x, -y), (x, y), (-x, y))


def circle(d_mm: float, n: int = 120, cx: float = 0.0, cy: float = 0.0) -> Polygon:
    r = d_mm / 2.0
    return tuple(
        (cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)
    )


def rect_perimeter_bars(
    b_mm: float, h_mm: float, cover_to_center_mm: float, nx: int, ny: int, area_mm2: float,
    corner_area_mm2: float | None = None,
) -> tuple[RebarPoint, ...]:
    """Barras en el perímetro: nx por cara paralela a x (incluye esquinas), ny por cara paralela a y."""
    if nx < 2 or ny < 2:
        raise ValueError("nx y ny deben ser ≥ 2 (incluyen las esquinas)")
    x0 = b_mm / 2.0 - cover_to_center_mm
    y0 = h_mm / 2.0 - cover_to_center_mm
    ca = corner_area_mm2 if corner_area_mm2 is not None else area_mm2
    pts: dict[tuple[float, float], float] = {}
    for i in range(nx):
        x = -x0 + 2 * x0 * i / (nx - 1)
        for y in (-y0, y0):
            corner = i in (0, nx - 1)
            pts[(round(x, 6), round(y, 6))] = ca if corner else area_mm2
    for j in range(1, ny - 1):
        y = -y0 + 2 * y0 * j / (ny - 1)
        for x in (-x0, x0):
            pts[(round(x, 6), round(y, 6))] = area_mm2
    return tuple(RebarPoint(x, y, a) for (x, y), a in pts.items())


def circular_bars(d_mm: float, cover_to_center_mm: float, n: int, area_mm2: float) -> tuple[RebarPoint, ...]:
    r = d_mm / 2.0 - cover_to_center_mm
    return tuple(
        RebarPoint(r * math.cos(2 * math.pi * i / n + math.pi / 2), r * math.sin(2 * math.pi * i / n + math.pi / 2), area_mm2)
        for i in range(n)
    )


# --------------------------------------------------------------------------- análisis


@dataclass(frozen=True)
class PMPoint:
    c_mm: float  # profundidad del eje neutro (inf = compresión pura, 0 = tracción pura)
    Pn_kN: float
    Mx_kNm: float
    My_kNm: float
    eps_t: float  # deformación neta de tracción de la barra extrema (tracción +)
    phi: float
    phiPn_kN: float  # ya limitado a φPn,max
    phiMx_kNm: float
    phiMy_kNm: float

    @property
    def phiM_kNm(self) -> float:
        return math.hypot(self.phiMx_kNm, self.phiMy_kNm)


def _limits(sec: Section, mat: Materials) -> tuple[float, float, float, float]:
    """P₀, φPn,max, Pnt, φPnt (kN)."""
    fc, fy = mat.fc_MPa, mat.fy_MPa
    Ast = sec.Ast_mm2
    P0 = (0.85 * fc * (sec.Ag_mm2 - Ast) + fy * Ast) / 1e3
    phi_c = phi_flexure_axial(0.0, mat.eps_y, spiral=sec.spiral)
    k = 0.85 if sec.spiral else 0.80  # C.10.3.6
    Pnt = -fy * Ast / 1e3
    return P0, phi_c * k * P0, Pnt, PHI_TENSION_CONTROLLED * Pnt


def limits(sec: Section, mat: Materials) -> tuple[float, float, float, float]:
    """Límites axiales de la sección (kN): (P₀, φPn,max, Pnt, φPnt).

    P₀ = 0.85·f'c·(Ag − Ast) + fy·Ast                    (C.10.3.6, carga axial nominal pura).
    φPn,max = φ·k·P₀  con k = 0.80 (estribos) o 0.85 (espiral) (meseta C.10.3.6).
    Pnt = −fy·Ast                                         (tracción nominal pura).
    φPnt = 0.9·Pnt                                        (controlada por tracción, C.9.3.2).

    API pública de `_limits` para `engine.capacity.column`. No calcula φ a nivel biaxial
    (ese φ es el de compresión pura); el φ variable con εt está en cada PMPoint.
    """
    return _limits(sec, mat)


def _state(sec: Section, mat: Materials, nx: float, ny: float, c: float) -> PMPoint:
    """Resultantes para eje neutro perpendicular a n=(nx,ny) (n apunta a la fibra comprimida)."""
    fc, fy, Es = mat.fc_MPa, mat.fy_MPa, mat.Es_MPa
    xg, yg = sec.centroid
    verts = list(sec.outer)
    dmax = max(nx * x + ny * y for x, y in verts)
    dmin = min(nx * x + ny * y for x, y in verts)
    a = min(mat.beta1 * c, dmax - dmin)

    P = Mx = My = 0.0  # N, N·mm
    if a > 0:
        Ac, cx, cy = sec.compressed_area(nx, ny, dmax - a)
        Cc = 0.85 * fc * Ac
        P += Cc
        Mx += Cc * (cy - yg)
        My += Cc * (cx - xg)

    eps_t = -math.inf
    for b in sec.bars:
        depth = dmax - (nx * b.x_mm + ny * b.y_mm)
        eps = EPS_CU * (c - depth) / c  # compresión +
        fs = max(-fy, min(fy, Es * eps))
        if eps > 0 and depth <= a:
            fs -= 0.85 * fc  # concreto desplazado
        F = fs * b.area_mm2
        P += F
        Mx += F * (b.y_mm - yg)
        My += F * (b.x_mm - xg)
        eps_t = max(eps_t, -eps)

    phi = phi_flexure_axial(eps_t, mat.eps_y, spiral=sec.spiral)
    return PMPoint(
        c_mm=c, Pn_kN=P / 1e3, Mx_kNm=Mx / 1e6, My_kNm=My / 1e6, eps_t=eps_t, phi=phi,
        phiPn_kN=phi * P / 1e3, phiMx_kNm=phi * Mx / 1e6, phiMy_kNm=phi * My / 1e6,
    )


@dataclass(frozen=True)
class PMCurve:
    """Curva φPn–φMn para un ángulo de eje neutro, ordenada de compresión a tracción."""

    angle_deg: float
    points: tuple[PMPoint, ...]
    P0_kN: float
    phiPn_max_kN: float
    Pnt_kN: float
    phiPnt_kN: float

    def moment_at(self, Pu_kN: float) -> tuple[float, float] | None:
        """(φMx, φMy) de la frontera para φPn = Pu. None si Pu está fuera del diagrama."""
        if Pu_kN > self.phiPn_max_kN + 1e-9 or Pu_kN < self.phiPnt_kN - 1e-9:
            return None
        best: tuple[float, float] | None = None
        pts = self.points
        for p, q in zip(pts, pts[1:], strict=False):
            lo, hi = sorted((p.phiPn_kN, q.phiPn_kN))
            if lo - 1e-9 <= Pu_kN <= hi + 1e-9:
                dp = q.phiPn_kN - p.phiPn_kN
                r = 0.0 if abs(dp) < 1e-12 else (Pu_kN - p.phiPn_kN) / dp
                mx = p.phiMx_kNm + r * (q.phiMx_kNm - p.phiMx_kNm)
                my = p.phiMy_kNm + r * (q.phiMy_kNm - p.phiMy_kNm)
                if best is None or math.hypot(mx, my) > math.hypot(*best):
                    best = (mx, my)
        return best


def pm_curve(sec: Section, mat: Materials, angle_deg: float = 90.0, n: int = 80) -> PMCurve:
    """Diagrama de interacción para un ángulo del vector n (90° = compresión en +y ⇒ Mx > 0)."""
    th = math.radians(angle_deg)
    nx, ny = math.cos(th), math.sin(th)
    P0, phiPmax, Pnt, phiPnt = _limits(sec, mat)
    proj = [nx * x + ny * y for x, y in sec.outer]
    h = max(proj) - min(proj)

    phi_c = phi_flexure_axial(0.0, mat.eps_y, spiral=sec.spiral)
    pts: list[PMPoint] = [
        PMPoint(math.inf, P0, 0.0, 0.0, -EPS_CU, phi_c, phiPmax, 0.0, 0.0)
    ]
    # c desde 5h (casi compresión pura) hasta 0.002h (casi tracción pura), espaciado geométrico
    c_hi, c_lo = 5.0 * h, 0.002 * h
    for i in range(n):
        c = c_hi * (c_lo / c_hi) ** (i / (n - 1))
        p = _state(sec, mat, nx, ny, c)
        if p.phiPn_kN > phiPmax:  # meseta C.10.3.6
            p = PMPoint(p.c_mm, p.Pn_kN, p.Mx_kNm, p.My_kNm, p.eps_t, p.phi, phiPmax, p.phiMx_kNm, p.phiMy_kNm)
        pts.append(p)
    pts.append(PMPoint(0.0, Pnt, 0.0, 0.0, math.inf, PHI_TENSION_CONTROLLED, phiPnt, 0.0, 0.0))
    return PMCurve(angle_deg, tuple(pts), P0, phiPmax, Pnt, phiPnt)


# --------------------------------------------------------------------------- verificación


@dataclass(frozen=True)
class PMResult:
    cd: float  # capacidad/demanda (≥ umbral cumple)
    status: str  # "inside" | "outside_compression" | "outside_tension"
    phiMn_at_Pu_kNm: float  # 0 si fuera de rango
    method: str
    equation: str


def _ray_scale(contour: Sequence[Point], dx: float, dy: float) -> float:
    """Factor λ tal que λ·(dx,dy) toca el contorno cerrado (que contiene al origen)."""
    best = math.inf
    n = len(contour)
    for i in range(n):
        (x1, y1), (x2, y2) = contour[i], contour[(i + 1) % n]
        ex, ey = x2 - x1, y2 - y1
        den = dx * ey - dy * ex
        if abs(den) < 1e-15:
            continue
        lam = (x1 * ey - y1 * ex) / den
        u = (x1 * dy - y1 * dx) / den
        if lam > 1e-12 and -1e-9 <= u <= 1 + 1e-9:
            best = min(best, lam)
    return best


def check_uniaxial(curve: PMCurve, Pu_kN: float, Mu_kNm: float) -> PMResult:
    """C/D por corte horizontal (φMn(Pu)/Mu), igual que ARCO pero SIN el bug A1.

    Fuera del diagrama: C/D = φPn,max/Pu (compresión) o φPnt/Pu (tracción) — siempre < 1.
    """
    Mu = abs(Mu_kNm)
    m = curve.moment_at(Pu_kN)
    if m is None:
        if Pu_kN > 0:
            cd = curve.phiPn_max_kN / Pu_kN
            return PMResult(cd, "outside_compression", 0.0, "horizontal",
                            f"Pu = {Pu_kN:.0f} kN > φPn,max = {curve.phiPn_max_kN:.0f} kN ⇒ C/D = {cd:.3f}")
        cd = curve.phiPnt_kN / Pu_kN
        return PMResult(cd, "outside_tension", 0.0, "horizontal",
                        f"Pu = {Pu_kN:.0f} kN < φPnt = {curve.phiPnt_kN:.0f} kN ⇒ C/D = {cd:.3f}")
    phiMn = math.hypot(*m)
    cd = math.inf if Mu < 1e-9 else phiMn / Mu
    return PMResult(cd, "inside", phiMn, "horizontal",
                    f"φMn(Pu = {Pu_kN:.0f} kN) = {phiMn:.1f} kN·m; Mu = {Mu:.1f} kN·m")


def check_radial(curve: PMCurve, Pu_kN: float, Mu_kNm: float) -> PMResult:
    """C/D radial: distancia al contorno sobre el rayo origen→(Mu, Pu) en el plano P-M."""
    pts = curve.points
    pos = [(p.phiM_kNm, p.phiPn_kN) for p in pts]
    contour = pos + [(-m, p) for m, p in reversed(pos[1:-1])]  # simétrico para cerrar
    Mu = abs(Mu_kNm)
    if Mu < 1e-9 and abs(Pu_kN) < 1e-9:
        return PMResult(math.inf, "inside", 0.0, "radial", "Demanda nula")
    lam = _ray_scale(contour, Mu, Pu_kN)
    status = "inside" if lam >= 1 else ("outside_compression" if Pu_kN > 0 else "outside_tension")
    m = curve.moment_at(Pu_kN)
    return PMResult(lam, status, math.hypot(*m) if m else 0.0, "radial",
                    f"λ tal que λ·(Mu, Pu) toca el diagrama: λ = {lam:.3f}")


def load_contour(sec: Section, mat: Materials, Pu_kN: float, n_angles: int = 72) -> list[Point] | None:
    """Contorno (φMx, φMy) a carga axial Pu constante. None si Pu fuera de rango."""
    pts: list[Point] = []
    for i in range(n_angles):
        m = pm_curve(sec, mat, 360.0 * i / n_angles, n=60).moment_at(Pu_kN)
        if m is None:
            return None
        pts.append(m)
    # orden angular para formar un polígono simple
    pts.sort(key=lambda p: math.atan2(p[1], p[0]))
    return pts


def check_biaxial(sec: Section, mat: Materials, Pu_kN: float, Mux_kNm: float, Muy_kNm: float,
                  n_angles: int = 72) -> PMResult:
    """C/D biaxial por contorno de carga (compatibilidad de deformaciones en cualquier ángulo)."""
    _, phiPmax, _, phiPnt = _limits(sec, mat)
    if Pu_kN > phiPmax:
        cd = phiPmax / Pu_kN
        return PMResult(cd, "outside_compression", 0.0, "contour",
                        f"Pu = {Pu_kN:.0f} kN > φPn,max = {phiPmax:.0f} kN ⇒ C/D = {cd:.3f}")
    if Pu_kN < phiPnt:
        cd = phiPnt / Pu_kN
        return PMResult(cd, "outside_tension", 0.0, "contour",
                        f"Pu = {Pu_kN:.0f} kN < φPnt = {phiPnt:.0f} kN ⇒ C/D = {cd:.3f}")
    contour = load_contour(sec, mat, Pu_kN, n_angles)
    if contour is None:  # borde numérico de la meseta
        return PMResult(1.0, "inside", 0.0, "contour", "Pu en el límite φPn,max")
    Mu = math.hypot(Mux_kNm, Muy_kNm)
    if Mu < 1e-9:
        return PMResult(math.inf, "inside", 0.0, "contour", "Momento nulo")
    lam = _ray_scale(contour, Mux_kNm, Muy_kNm)
    return PMResult(lam, "inside", lam * Mu, "contour",
                    f"Contorno a Pu = {Pu_kN:.0f} kN: φMn en la dirección de Mu = {lam * Mu:.1f} kN·m; "
                    f"Mu = {Mu:.1f} kN·m")
