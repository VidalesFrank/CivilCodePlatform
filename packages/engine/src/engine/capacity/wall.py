"""Capacidad de muros estructurales as-built — NSR-10 C.10, C.11, C.21.9.

Funciones puras (sin diseño, sin I/O): toman geometría + refuerzo + materiales y
devuelven la capacidad estructural del muro tal como viene del plano.

Núcleo: reutiliza `engine.design.wall.flexure_axial` (build_section/curves/check_pm/
neutral_axis_for_P), `engine.design.wall.shear` (αc por hw/lw, Vn = Acv(αc·λ·√f'c + ρt·fy)),
`engine.design.wall.boundary` (c_limit, gross_props) y `engine.design.common.interaction`
(limits de P₀ / φPn,max / φPnt — con la meseta 0.80·P₀ de C.10.3.6).

API pública:
- `wall_capacity(section, story_reinf, materials, hw_m, clear_cover_mm, ...) → WallCapacity`
- `pm_dcr(cap, Pu, Mu) → PMResult`             # uniaxial en el plano (M3)
- `pm_contour(cap) → list[(Pn, Mn)]`           # puntos del diagrama P-M (extremo comprimido por Mu)
- `shear_capacity(cap, Vu, Pu, dissipation)`   # NSR-10 C.21.9.4 con αc(hw/lw)
- `edge_element_check(cap, delta_u_m, Pu, drift_min)` → EdgeElementCheck  # C.21.9.6.2 (método A)
- `alr(cap, Pu, limit=0.35) → ALRResult`

Convenciones (heredadas de `engine.design.wall.inputs`):
- P > 0 compresión (kN). M3 > 0 comprime el extremo `pos` (y = +lw/2) (kN·m).
- Ejes de la sección: y a lo largo del muro (lw); x a través del espesor (tw).
- Cortante en el plano: V2 en y, con Acv = tw·lw (C.21.9.4.1).
- El refuerzo por piso se da como `StoryReinforcement` (web + end_neg + end_pos).
"""

from __future__ import annotations

from dataclasses import dataclass

from ..design.common.interaction import PMCurve, PMResult, Section, check_uniaxial, limits
from ..design.common.materials import Materials
from ..design.wall.boundary import GrossProps, c_limit, gross_props
from ..design.wall.flexure_axial import (
    ANGLE,
    build_section,
    curves,
    neutral_axis_for_P,
    outline,
)
from ..design.wall.inputs import End, StoryReinforcement, WallSection
from ..design.wall.levels import LevelRules, as_rules
from ..design.wall.shear import ShearCapacity as DesignShearCapacity
from ..design.wall.shear import (
    alpha_c,
    aspect_ratio,
    shear_capacity as design_shear_capacity,
)
from ..design.types import Dissipation


# ─────────────────────────────────────────────────────────── P-M en el plano


@dataclass(frozen=True)
class WallCapacity:
    """Capacidad P-M en el plano de un muro as-built, con los dos contornos (neg/pos) precalculados.

    Instanciar vía `wall_capacity(...)`. `curves[end]` da el diagrama por extremo comprimido;
    `limits` cerrados (P₀ / φPn,max / φPnt) vienen de `engine.design.common.interaction.limits`,
    que ya aplica la meseta 0.80·P₀ (C.10.3.6).
    """

    section: Section
    materials: Materials
    wall_section: WallSection
    story_reinf: StoryReinforcement
    hw_m: float
    clear_cover_mm: float
    curves_by_end: dict[End, PMCurve]
    gross: GrossProps
    # Límites axiales (kN) — simétricos (dependen de Ag y Ast, no del eje neutro)
    P0_kN: float
    phiPn_max_kN: float
    Pnt_kN: float
    phiPnt_kN: float

    @property
    def Ag_mm2(self) -> float:
        return self.section.Ag_mm2

    @property
    def Ast_mm2(self) -> float:
        return self.section.Ast_mm2

    @property
    def rho(self) -> float:
        """Cuantía longitudinal total ρ = Ast / Ag (adim., incluye malla y borde)."""
        return self.section.rho

    @property
    def lw_mm(self) -> float:
        return self.wall_section.lw_mm

    @property
    def tw_mm(self) -> float:
        return self.wall_section.tw_mm

    @property
    def Acv_mm2(self) -> float:
        """Área del alma que resiste el cortante en el plano (C.21.9.4.1)."""
        return self.wall_section.Acv_mm2

    def compressed_end(self, Mu_kNm: float) -> End:
        """Extremo comprimido por M3 (convención del módulo `engine.design.wall`)."""
        return "pos" if Mu_kNm >= 0.0 else "neg"


def wall_capacity(
    wall_section: WallSection,
    story_reinf: StoryReinforcement,
    materials: Materials,
    hw_m: float,
    clear_cover_mm: float,
    n_per_curve: int = 80,
) -> WallCapacity:
    """Construye la capacidad P-M de un muro a partir del refuerzo as-built del piso.

    NO diseña: toma la malla + refuerzo de borde tal cual y precalcula los dos diagramas
    P-M (uno por extremo comprimido). La compresión axial corresponde al ángulo ANGLE[end]
    del eje neutro; `check_uniaxial` sobre ese diagrama da C/D en O(log n) por combinación.

    Args:
        wall_section: `WallSection` (tw, lw, flange_neg, flange_pos, ...).
        story_reinf: `StoryReinforcement` del piso (web + end_neg + end_pos).
        materials: f'c, fy, fyt, λ. Valida rangos NSR-10.
        hw_m: altura TOTAL del muro (no la del piso) — necesaria para la aleta efectiva
            (C.21.9.5.2) y para `edge_element_check` (método de deformaciones).
        clear_cover_mm: recubrimiento libre al estribo (mm).
        n_per_curve: puntos por curva P-M (default 80, igual que `curves` del diseño).

    Returns:
        WallCapacity con sección, diagramas (neg/pos), propiedades brutas y límites axiales.
    """
    if hw_m <= 0.0:
        raise ValueError(f"hw_m debe ser > 0, no {hw_m}")
    if clear_cover_mm < 0.0:
        raise ValueError(f"clear_cover_mm debe ser ≥ 0, no {clear_cover_mm}")
    section = build_section(wall_section, story_reinf, hw_m, clear_cover_mm)
    cv = curves(section, materials)
    # Los `curves` del diseño ya usan n=80, pero si el consumidor pide otro n reconstruimos:
    if n_per_curve != 80:
        from ..design.common.interaction import pm_curve
        cv = {e: pm_curve(section, materials, ANGLE[e], n=n_per_curve) for e in ("neg", "pos")}
    g = gross_props(outline(wall_section, hw_m))
    P0, phiPmax, Pnt, phiPnt = limits(section, materials)
    return WallCapacity(
        section=section,
        materials=materials,
        wall_section=wall_section,
        story_reinf=story_reinf,
        hw_m=hw_m,
        clear_cover_mm=clear_cover_mm,
        curves_by_end=cv,
        gross=g,
        P0_kN=P0,
        phiPn_max_kN=phiPmax,
        Pnt_kN=Pnt,
        phiPnt_kN=phiPnt,
    )


def pm_dcr(cap: WallCapacity, Pu_kN: float, Mu_kNm: float) -> PMResult:
    """C/D uniaxial en el plano (M3) por corte horizontal del diagrama P-M.

    El extremo comprimido se elige por el signo de Mu (M3 > 0 ⇒ extremo `pos`).
    Igual que columnas: fuera del diagrama devuelve C/D < 1 con `status` explícito,
    no 0 (corrige el bug A1 de ARCO en revisión).

    Status:
        "inside"              → φPnt ≤ Pu ≤ φPn,max; C/D = φMn(Pu)/|Mu|.
        "outside_compression" → Pu > φPn,max; C/D = φPn,max/Pu < 1.
        "outside_tension"     → Pu < φPnt; C/D = φPnt/Pu < 1.
    """
    end = cap.compressed_end(Mu_kNm)
    return check_uniaxial(cap.curves_by_end[end], Pu_kN, abs(Mu_kNm))


def pm_contour(cap: WallCapacity, end: End | None = None) -> list[tuple[float, float]]:
    """Puntos (φPn_kN, φMn_kNm) del diagrama P-M para plotear.

    Args:
        end: 'pos' | 'neg' | None. None devuelve el diagrama simétrico (concatena neg y pos).

    Returns:
        Lista ordenada de compresión a tracción. El eje x se interpreta como φMn (signo del
        extremo), el eje y como φPn. Siempre al menos los puntos de los extremos (P₀, φPmax)
        y (Pnt, φPnt).
    """
    if end is not None:
        return [(p.phiPn_kN, p.phiMx_kNm) for p in cap.curves_by_end[end].points]
    pos = [(p.phiPn_kN, p.phiMx_kNm) for p in cap.curves_by_end["pos"].points]
    neg = [(p.phiPn_kN, -p.phiMx_kNm) for p in cap.curves_by_end["neg"].points]
    return neg[::-1] + pos  # de −Mn a +Mn pasando por P₀


# ─────────────────────────────────────────────────────────── Cortante en el plano


@dataclass(frozen=True)
class ShearCapacity:
    """Capacidad a cortante en el plano del muro, NSR-10 C.21.9.4 (DES/DMO) o C.11.9 (DMI).

    - Acv = tw·lw (C.21.9.4.1).
    - αc por aspect_ratio hw/lw (C.21.9.4.1): 0.25 si ≤ 1.5; 0.17 si ≥ 2.0; lineal entre ambos.
    - Vn = Acv(αc·λ·√f'c + ρt·fy), con tope Vn ≤ 0.83·√f'c·Acv (C.21.9.4).
    - φ pasado por el consumidor (default 0.75; 0.60 cuando Vn < V(Mn) en zonas sísmicas por
      C.9.3.4(a) — eso lo evalúa `engine.design.wall.shear.phi_shear_wall`).

    Nota: Pu no entra en la fórmula de muros (a diferencia de columnas, donde Vc depende de Pu
    vía C.11.2.1.2/C.11.2.2.3). Se documenta el Pu usado sólo para trazabilidad.
    """

    Vu_kN: float
    Pu_kN: float
    hw_lw: float
    alpha_c: float
    rho_t: float
    Acv_mm2: float
    Vc_kN: float
    Vs_kN: float
    Vn_raw_kN: float
    Vn_max_kN: float
    Vn_kN: float
    phi: float
    phiVn_kN: float
    clause: str
    equation: str


def _rho_t_provided(cap: WallCapacity) -> float:
    """Cuantía horizontal provista en el alma ρt = n·Ab / (s·tw)."""
    from ..design.common.rebar import bar as _bar
    web = cap.story_reinf.web
    b = _bar(web.horizontal_bar)
    return web.curtains * b.area_mm2 / (web.horizontal_spacing_mm * cap.tw_mm)


def shear_capacity(
    cap: WallCapacity,
    Vu_kN: float,
    Pu_kN: float = 0.0,
    dissipation: Dissipation | LevelRules = Dissipation.DES,
    phi: float = 0.75,
) -> ShearCapacity:
    """Cortante en el plano del muro, NSR-10 C.21.9.4 (DES/DMO) o C.11.9 (DMI).

    El refuerzo horizontal sale del propio `cap.story_reinf.web` (ρt); si el consumidor quiere
    evaluar sensibilidad a ρt, puede construir una `StoryReinforcement` con la malla deseada.
    `dissipation` elige el modelo (DES/DMO: C.21.9.4; DMI: C.11.9); `phi` lo controla el
    consumidor (0.75 por defecto, 0.60 si C.9.3.4(a) aplica).
    """
    lr = as_rules(dissipation)
    # Para ρt, usamos una cuantía representativa; el modelo de muros no depende de Pu.
    rho_t = _rho_t_provided(cap)
    # Reutilizamos la implementación del diseño (no duplicamos la ecuación).
    # Pero el diseño necesita un `WallDesignInput`; para evitar construirlo, llamamos
    # directamente a las piezas públicas (aspect_ratio requiere `inp`, así que replicamos
    # el cálculo canónico aquí a partir de hw_m / lw_mm — esto es sólo multiplicación/división).
    hw_lw = (cap.hw_m * 1000.0) / cap.lw_mm
    ac = alpha_c(hw_lw).value
    mat = cap.materials
    lam, sfc, fy = mat.lambda_, mat.sqrt_fc, mat.fy_MPa
    Acv = cap.Acv_mm2
    if lr.shear_model == "C.11.9":  # DMI
        d = 0.8 * cap.lw_mm
        hd = cap.tw_mm * d
        Vc = 0.17 * lam * sfc * hd / 1e3
        Vs = rho_t * fy * hd / 1e3
        Vmax = 0.83 * sfc * hd / 1e3
        clause = lr.shear_clause
        eq = (f"DMI (C.11.9): d = 0.8·lw = {d:.0f} mm; "
              f"Vc = 0.17·λ·√f'c·h·d = {Vc:.1f} kN; "
              f"Vs = ρt·fy·h·d = {rho_t:.5f}·{fy:.0f}·{cap.tw_mm:.0f}·{d:.0f} = {Vs:.1f} kN")
    else:  # C.21.9.4 (DES / DMO)
        Vc = ac * lam * sfc * Acv / 1e3
        Vs = rho_t * fy * Acv / 1e3
        Vmax = 0.83 * sfc * Acv / 1e3
        clause = lr.shear_clause
        eq = (f"C.21.9.4: hw/lw = {hw_lw:.3f} ⇒ αc = {ac:.3f}; "
              f"Vn = Acv(αc·λ·√f'c + ρt·fy) = {Acv:.0f}·({ac:.3f}·{lam:.2f}·{sfc:.3f} + "
              f"{rho_t:.5f}·{fy:.0f})/1e3 = {Vc + Vs:.1f} kN; "
              f"Vn ≤ 0.83√f'c·Acv = {Vmax:.1f} kN")
    Vn_raw = Vc + Vs
    Vn = min(Vn_raw, Vmax)
    return ShearCapacity(
        Vu_kN=Vu_kN,
        Pu_kN=Pu_kN,
        hw_lw=hw_lw,
        alpha_c=ac,
        rho_t=rho_t,
        Acv_mm2=Acv,
        Vc_kN=Vc,
        Vs_kN=Vs,
        Vn_raw_kN=Vn_raw,
        Vn_max_kN=Vmax,
        Vn_kN=Vn,
        phi=phi,
        phiVn_kN=phi * Vn,
        clause=clause,
        equation=eq + f"; φVn = {phi:.2f}·{Vn:.1f} = {phi * Vn:.1f} kN",
    )


# ─────────────────────────────────────────────────────────── Elementos de borde (C.21.9.6.2)


@dataclass(frozen=True)
class EdgeElementCheck:
    """Chequeo del método de deformaciones NSR-10 C.21.9.6.2(a) (método A, normativo).

    c_lim = lw / (600·max(δu/hw, drift_min)); se requiere EB especial si c_dem > c_lim
    (con c_dem = c de la bisección Whitney para Pu con el extremo comprimido).

    No incluye tiers B–G (reservado para una siguiente iteración si surgen de la
    metodología de la empresa); tampoco el método de esfuerzos C.21.9.6.3 (ese es
    `edge_stress` + el inquilino que decida el umbral σ ≥ 0.20·f'c).
    """

    end: End
    Pu_kN: float
    c_dem_mm: float    # Whitney: eje neutro con Pn = Pu, extremo `end` comprimido
    c_lim_mm: float    # C.21.9.6.2(a)
    delta_u_m: float
    hw_m: float
    drift_min: float   # 0.007 (DES) o 0.0035 (DMO) o lo que pase el consumidor
    required: bool     # True ⇒ se requiere EB especial
    index: float       # c_dem / c_lim (> 1.0 ⇒ requiere)
    clause: str
    equation: str


def edge_element_check(
    cap: WallCapacity,
    delta_u_m: float,
    Pu_kN: float,
    end: End | None = None,
    drift_min: float = 0.007,
    Mu_kNm: float | None = None,
) -> EdgeElementCheck:
    """C.21.9.6.2(a): EB requerido si c_dem ≥ c_lim = lw/(600·max(δu/hw, drift_min)).

    Args:
        cap: `WallCapacity` del muro (incluye materiales y sección poligonal).
        delta_u_m: desplazamiento de diseño en el tope del muro, en el plano (m).
        Pu_kN: carga axial de diseño (compresión +, kN).
        end: 'pos' | 'neg'. None ⇒ se escoge por el signo de Mu_kNm (si se dio) o 'pos'.
        drift_min: mínimo de δu/hw (C.21.9.6.2(a) = 0.007 DES; 0.0035 DMO empresa).
        Mu_kNm: opcional, sólo para elegir `end` (M3 > 0 ⇒ 'pos'); no entra en c.

    Returns:
        `EdgeElementCheck` con c_dem (bisección Whitney), c_lim, el índice y required.
    """
    if delta_u_m < 0.0:
        raise ValueError(f"delta_u_m debe ser ≥ 0, no {delta_u_m}")
    if drift_min <= 0.0:
        raise ValueError(f"drift_min debe ser > 0, no {drift_min}")
    if end is None:
        end = cap.compressed_end(Mu_kNm if Mu_kNm is not None else 0.0)
    c_dem = neutral_axis_for_P(cap.section, cap.materials, end, Pu_kN)
    cl = c_limit(cap.lw_mm, delta_u_m, cap.hw_m, drift_min)
    import math as _math
    if _math.isinf(c_dem):
        idx = _math.inf
    elif cl.value <= 0.0:
        idx = _math.inf
    else:
        idx = c_dem / cl.value
    return EdgeElementCheck(
        end=end,
        Pu_kN=Pu_kN,
        c_dem_mm=c_dem,
        c_lim_mm=cl.value,
        delta_u_m=delta_u_m,
        hw_m=cap.hw_m,
        drift_min=drift_min,
        required=idx > 1.0,
        index=idx,
        clause=cl.clause,
        equation=(f"c_dem (Whitney, Pu = {Pu_kN:.0f} kN, extremo {end}) = {c_dem:.0f} mm; "
                  f"{cl.equation}; c/c_lim = {idx:.3f} "
                  f"⇒ {'requiere' if idx > 1.0 else 'no requiere'} EB especial"),
    )


# ─────────────────────────────────────────────────────────── ALR


@dataclass(frozen=True)
class ALRResult:
    """ALR = Pu / (f'c · Ag). Adimensional. Pu kN, f'c MPa, Ag mm².

    Por defecto el límite es 0.35 (criterio de empresa ARCO en muros; 03_muros.md §3.7);
    valores de alerta típicos: 0.20 / 0.25. Sólo evalúa compresión (Pu > 0); en tracción
    pasa trivialmente con alr ≤ 0.
    """

    Pu_kN: float
    Ag_mm2: float
    fc_MPa: float
    alr: float
    limit: float
    passes: bool

    @property
    def equation(self) -> str:
        return (f"ALR = Pu/(f'c·Ag) = {max(self.Pu_kN, 0.0) * 1e3:.0f} N / "
                f"({self.fc_MPa:.1f}·{self.Ag_mm2:.0f}) = {self.alr:.3f} "
                f"({'cumple' if self.passes else 'excede'} límite {self.limit:.2f})")


def alr(cap: WallCapacity, Pu_kN: float, limit: float = 0.35) -> ALRResult:
    """ALR de muros (criterio de empresa, 03_muros.md §3.7). Sólo compresión.

    Default 0.35; tracción da ALR ≤ 0 y pasa.
    """
    Ag = cap.Ag_mm2
    fc = cap.materials.fc_MPa
    ratio = max(Pu_kN, 0.0) * 1e3 / (fc * Ag)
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
    "EdgeElementCheck",
    "ShearCapacity",
    "WallCapacity",
    "alr",
    "edge_element_check",
    "pm_contour",
    "pm_dcr",
    "shear_capacity",
    "wall_capacity",
]
