"""Capacidad de columnas as-built — NSR-10 C.10, C.11, C.21.6.

Funciones puras (sin diseño, sin I/O): toman geometría + refuerzo + materiales y
devuelven la capacidad estructural de la columna tal como viene del plano.

Núcleo: reutiliza `engine.design.column.flexure_axial.BiaxialEvaluator` y
`engine.design.common.interaction.limits` (contorno de carga por rotación del eje
neutro, compatibilidad de deformaciones, meseta 0.80/0.85·P₀, φ variable con εt).

API pública:
- `column_capacity(geom, longitudinal, tie_label, cover, materials, ...) → ColumnCapacity`
- `pm_dcr(cap, Pu, Mx, My) → PMResult`     # C/D biaxial
- `pm_contour(cap, Pu) → list[(φMx, φMy)]` # contorno a Pu constante (para plotear)
- `shear_capacity(cap, axis, Pu, transverse, zone) → ShearCapacity`
- `alr(cap, Pu, limit=0.30) → ALRResult`

Convenciones (heredadas de `engine.design.column.inputs`):
- P > 0 compresión (kN). Mx = M3 (sobre eje local 3 de ETABS), My = M2 (kN·m).
- Ejes de la sección: y ≡ eje local 2 de ETABS; x ≡ eje local 3.
- Cortante "2" = V2 (en y, bw = t2, d sobre t3, ramas legs_y).
- Cortante "3" = V3 (en x, bw = t3, d sobre t2, ramas legs_x).
- Cortante "r" = circular (Vu = √(V2²+V3²), bw = D, d = 0.8·D, Av = 2·Ab).
"""

from __future__ import annotations

from dataclasses import dataclass

from ..design.column.flexure_axial import BiaxialEvaluator, build_section
from ..design.column.inputs import (
    ColumnGeometry,
    LongitudinalBars,
    TransverseBars,
    TransverseType,
)
from ..design.column.shear import shear_sections
from ..design.common.interaction import PMResult, Section, limits
from ..design.common.materials import Materials
from ..design.common.rebar import Bar, bar
from ..design.common.shear import vc_with_axial, vs_max


# ─────────────────────────────────────────────────────────── P-M biaxial

@dataclass(frozen=True)
class ColumnCapacity:
    """Capacidad P-M biaxial de una columna as-built, con las 72 curvas precalculadas.

    Instanciar vía `column_capacity(...)`. `evaluator.check(Pu, Mx, My)` da C/D en O(1).
    """

    section: Section
    materials: Materials
    geometry: ColumnGeometry
    longitudinal: LongitudinalBars
    tie: Bar
    clear_cover_mm: float
    transverse_type: TransverseType
    evaluator: BiaxialEvaluator
    # Límites axiales (kN)
    P0_kN: float          # 0.85·f'c·(Ag−Ast) + fy·Ast
    phiPn_max_kN: float   # φ·k·P₀ (meseta compresión)
    Pnt_kN: float         # −fy·Ast
    phiPnt_kN: float      # 0.9·Pnt

    @property
    def Ag_mm2(self) -> float:
        return self.section.Ag_mm2

    @property
    def Ast_mm2(self) -> float:
        return self.section.Ast_mm2

    @property
    def rho(self) -> float:
        """Cuantía longitudinal ρ = Ast / Ag (adim.)."""
        return self.section.rho


def column_capacity(
    geometry: ColumnGeometry,
    longitudinal: LongitudinalBars,
    tie_label: str,
    clear_cover_mm: float,
    materials: Materials,
    transverse_type: TransverseType = TransverseType.TIES,
    n_angles: int = 72,
    n_per_curve: int = 60,
) -> ColumnCapacity:
    """Construye la capacidad P-M biaxial de una columna a partir del refuerzo as-built.

    NO diseña: toma el refuerzo tal cual, construye la sección poligonal y precalcula
    las `n_angles` curvas P-M (una por ángulo del eje neutro). Posteriores llamadas a
    `pm_dcr` evalúan C/D en O(1) por combinación.

    Args:
        geometry: `ColumnGeometry.rect(t2, t3, clear_height)` o `.circ(D, clear_height)`.
        longitudinal: distribución de barras (rectangular n_x×n_y con esquinas, o circular n_circ).
        tie_label: designación del estribo ('#3', '#4', ...) para calcular el recubrimiento al
            eje de las barras longitudinales (cover + db_tie + db_long/2).
        clear_cover_mm: recubrimiento libre al estribo (mm).
        materials: f'c, fy, fyt, λ. Valida rangos NSR-10.
        transverse_type: TIES o SPIRAL (sólo circulares). Afecta k y φ en la meseta.
        n_angles: ángulos del contorno de carga (72 = igual que `check_biaxial` por defecto).
        n_per_curve: puntos por curva P-M (60 = igual que `BiaxialEvaluator`).

    Returns:
        ColumnCapacity con sección, evaluator (cacheado) y límites axiales.
    """
    tie = bar(tie_label)
    section = build_section(geometry, longitudinal, tie, clear_cover_mm, transverse_type)
    evaluator = BiaxialEvaluator(section, materials, n_angles=n_angles, n=n_per_curve)
    P0, phiPmax, Pnt, phiPnt = limits(section, materials)
    return ColumnCapacity(
        section=section,
        materials=materials,
        geometry=geometry,
        longitudinal=longitudinal,
        tie=tie,
        clear_cover_mm=clear_cover_mm,
        transverse_type=transverse_type,
        evaluator=evaluator,
        P0_kN=P0,
        phiPn_max_kN=phiPmax,
        Pnt_kN=Pnt,
        phiPnt_kN=phiPnt,
    )


def pm_dcr(cap: ColumnCapacity, Pu_kN: float, Mx_kNm: float, My_kNm: float) -> PMResult:
    """C/D biaxial por contorno de carga (compatibilidad de deformaciones).

    Status:
        "inside"              → Pu dentro del rango φPnt ≤ Pu ≤ φPn,max; C/D = φMn/Mu.
        "outside_compression" → Pu > φPn,max; C/D = φPn,max/Pu < 1 (no colapsa a 0: bug A1 ARCO).
        "outside_tension"     → Pu < φPnt; C/D = φPnt/Pu < 1.
    """
    return cap.evaluator.check(Pu_kN, Mx_kNm, My_kNm)


def pm_contour(cap: ColumnCapacity, Pu_kN: float) -> list[tuple[float, float]] | None:
    """Contorno (φMx, φMy) a carga axial constante. None si Pu fuera del diagrama.

    Útil para plotear la "huella" del diagrama P-M a una Pu específica en el plano Mx-My.
    """
    return cap.evaluator.contour(Pu_kN)


# ─────────────────────────────────────────────────────────── Cortante

@dataclass(frozen=True)
class ShearCapacity:
    """Capacidad a cortante en un eje, a una Pu y separación específicas.

    Vc por C.11.2.1.2 (compresión, Pu > 0) o C.11.2.2.3 (tracción, Pu < 0), incluyendo
    la carga axial con Ag (corrige A2 de ARCO que usaba Ac).
    Vs = Av·fyt·d/s con tope Vs_max = 0.66·√f'c·bw·d (C.11.4.7.9).
    φ pasado por el consumidor (default 0.75; 0.60 en zonas sísmicas DES/DMO cuando
    Vn < V@Mn por C.9.3.4(a) — eso lo evalúa `engine.design.column.shear.phi_for`).
    """

    axis: str          # "2" | "3" | "r"
    Pu_kN: float
    bw_mm: float
    d_mm: float
    Av_mm2: float
    s_mm: float
    Vc_kN: float
    Vs_kN: float
    Vn_kN: float
    phi: float
    phiVn_kN: float
    clause: str
    equation: str


def shear_capacity(
    cap: ColumnCapacity,
    axis: str,
    Pu_kN: float,
    transverse: TransverseBars,
    zone: str = "mid",
    phi: float = 0.75,
) -> ShearCapacity:
    """Cortante en un eje ('2', '3', 'r'), para una Pu y zona ('lo' confinada / 'mid' fuera de lo).

    El refuerzo transversal se pasa aparte (`TransverseBars`) porque la capacidad depende
    tanto del armado longitudinal (vía recubrimiento al eje y d) como del transversal
    (Av y s).
    """
    secs = shear_sections(cap.geometry, cap.longitudinal, transverse, cap.clear_cover_mm)
    ss = next((s for s in secs if s.axis == axis), None)
    if ss is None:
        valid = [s.axis for s in secs]
        raise ValueError(f"Eje de cortante '{axis}' inválido; disponibles: {valid}")
    if zone not in ("lo", "mid"):
        raise ValueError(f"zone debe ser 'lo' o 'mid', no {zone!r}")

    mat = cap.materials
    s_mm = transverse.s_lo_mm if zone == "lo" else transverse.s_mid_mm
    vc = vc_with_axial(ss.bw_mm, ss.d_mm, cap.Ag_mm2, Pu_kN, mat)
    vs_cap = vs_max(ss.bw_mm, ss.d_mm, mat).value
    vs_raw = ss.Av_mm2 * mat.fyt * ss.d_mm / s_mm / 1e3
    vs = min(vs_raw, vs_cap)
    Vn = vc.value + vs
    return ShearCapacity(
        axis=axis,
        Pu_kN=Pu_kN,
        bw_mm=ss.bw_mm,
        d_mm=ss.d_mm,
        Av_mm2=ss.Av_mm2,
        s_mm=s_mm,
        Vc_kN=vc.value,
        Vs_kN=vs,
        Vn_kN=Vn,
        phi=phi,
        phiVn_kN=phi * Vn,
        clause=f"{vc.clause} + C.11.4.7.2",
        equation=(
            f"Vc = {vc.value:.1f} kN ({vc.clause}, Pu = {Pu_kN:.0f} kN); "
            f"Vs = Av·fyt·d/s = {ss.Av_mm2:.0f}·{mat.fyt:.0f}·{ss.d_mm:.0f}/{s_mm:.0f} = {vs:.1f} kN "
            f"(cap. Vs,max = {vs_cap:.1f} kN); Vn = {Vn:.1f}; φVn = {phi * Vn:.1f} kN (φ = {phi})"
        ),
    )


# ─────────────────────────────────────────────────────────── ALR

@dataclass(frozen=True)
class ALRResult:
    """ALR = Pu / (f'c · Ag). Adimensional. Pu en kN, f'c en MPa, Ag en mm²."""

    Pu_kN: float
    Ag_mm2: float
    fc_MPa: float
    alr: float
    limit: float
    passes: bool

    @property
    def equation(self) -> str:
        return (
            f"ALR = Pu/(f'c·Ag) = {self.Pu_kN * 1e3:.0f} N / ({self.fc_MPa:.1f}·{self.Ag_mm2:.0f}) "
            f"= {self.alr:.3f} ({'cumple' if self.passes else 'excede'} límite {self.limit:.2f})"
        )


def alr(cap: ColumnCapacity, Pu_kN: float, limit: float = 0.30) -> ALRResult:
    """ALR = Pu/(f'c·Ag). El límite por defecto es 0.30 (ARCO default); editable por proyecto."""
    Ag = cap.Ag_mm2
    fc = cap.materials.fc_MPa
    ratio = (Pu_kN * 1e3) / (fc * Ag)
    return ALRResult(
        Pu_kN=Pu_kN,
        Ag_mm2=Ag,
        fc_MPa=fc,
        alr=ratio,
        limit=limit,
        passes=ratio <= limit,
    )


__all__ = [
    "ALRResult",
    "ColumnCapacity",
    "ShearCapacity",
    "alr",
    "column_capacity",
    "pm_contour",
    "pm_dcr",
    "shear_capacity",
]
