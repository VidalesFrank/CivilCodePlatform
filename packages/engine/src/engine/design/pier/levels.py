"""Matriz requisito × nivel de disipación para pilas y pilotes vaciados en sitio (contrato, regla 6).

Traducción literal de la matriz §12.1 de docs/engineering/methodology/04_pilas_pilotes.md,
contrastada con el texto oficial NSR-10 (Título C, 2026-12-14). El resto del módulo lee de aquí:
no hay ramas "DES o no-DES".

Fuentes por nivel:
  * Tabla C.15.11-1 (por C.15.11.5.1) — mínimos de pilotes y cajones vaciados en sitio, con una
    columna DMI y otra DES/DMO: f'c ≥ 17.5 MPa; ρ ≥ 0.0025 (DMI) / 0.0050 (DES, DMO); 4 barras;
    longitud armada ≥ tercio superior y 4 m (DMI) / mitad superior y 6 m (DES, DMO); estribos
    Nº2 hasta D = 500 mm y Nº3 mayores (DMI) / Nº3 hasta D = 750 mm y Nº4 mayores (DES, DMO);
    separación ≤ 100 mm en los 600 mm superiores (DMI) / ≤ 75 mm en los 1.20 m superiores
    (DES, DMO) y ≤ 16 db longitudinal en el resto de la zona armada.
  * C.21.12.4 — rige SOLO DES (C.21.12.1.1): zona superior max(5D, 1.8 m) + tramo sin soporte
    lateral (C.21.12.4.4(a)(b)) con refuerzo transversal según C.21.6.4.2 (espiral C.7.10.4 o
    estribos cerrados de confinamiento ⇒ gancho sísmico); tracción ⇒ refuerzo continuo
    (C.21.12.4.2).
  * Nota de la Tabla C.15.11-1 (columna DES/DMO): si el diseño prevé disipación inelástica
    (rótula plástica) en la cabeza, se cumplen los requisitos del Capítulo C.21 en la zona
    confinada. CivilCode lo modela con `hinge` (so y ρs del C.21 del nivel):
      DES → C.21.6.4.3 y C.21.6.4.4(a) (ACI 318-08 §21.12.4.4 cita 21.6.4.2 a 21.6.4.4).
      DMO → C.21.3.5.5 y C.21.3.5.6(a)-(d) (columnas DMO), en la zona de C.21.12.4.4(a)(b)
            por analogía (C.21.3.5.6(e)-(g) no tiene luz libre en un pilote).
      DMI → la Nota no aplica (solo figura en la columna DES/DMO).
    Rótula por defecto: DES sí (criterio CivilCode: la cabeza empotrada en el dado concentra el
    momento sísmico, CR21.12.4.4), DMO no, DMI no; `PierInput.head_plastic_hinge` lo sobrescribe.
  * C.15.11.3(c) — tracción sísmica ⇒ pilote armado en toda su longitud salvo que el estudio
    geotécnico defina una menor (los tres niveles).

R1 cuantía longitudinal mínima            R7 longitud armada mínima (Tabla)
R2 número mínimo de barras                 R8 calibre mínimo de los estribos
R3 zona superior de la Tabla (long., s)    R9 separación en el resto de la zona armada
R4 zona sísmica C.21.12.4.4 (DES)          R10 tracción ⇒ armado continuo
R5 rótula en la cabeza (Nota)              R11 gancho de los aros
R6 f'c mínimo                              R12 esfuerzos axiales C.15.11.3 (no varía; [EMPRESA] configurable)
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from ..common.hooks import HookKind
from ..types import Dissipation

PitchRule = Literal["des", "dmo"]

TABLE = "Tabla C.15.11-1"


@dataclass(frozen=True)
class HingeRules:
    """Requisitos del Capítulo C.21 en la zona superior cuando se prevé rótula (Nota de la Tabla)."""

    zone_k_D: float
    zone_abs_m: float
    zone_clause: str
    pitch_rule: PitchRule
    pitch_clause: str
    rho_s_coef: float  # ρs ≥ coef·f'c/fyt
    c10_5_for_hoops: bool  # C.10-5 también para aros circulares
    rho_s_clause: str
    hook: HookKind
    hook_clause: str


@dataclass(frozen=True)
class PierLevelRules:
    level: Dissipation
    # R6
    fc_min_MPa: float
    # R1, R2
    rho_min: float
    rho_min_clause: str
    min_bars: int
    min_bars_clause: str
    # R3: zona superior de la Tabla
    top_len_m: float
    top_s_max_mm: float
    top_clause: str
    # R7: longitud armada ≥ max(frac·L, abs)
    reinf_len_frac: float
    reinf_len_min_m: float
    reinf_len_clause: str
    # R8: Nº mínimo del estribo: small si D ≤ D_limit, large si mayor
    tie_min_small: int
    tie_min_large: int
    tie_D_limit_mm: float
    tie_clause: str
    # R9
    rest_s_db: float
    rest_clause: str
    # R4: zona C.21.12.4.4 (None = el nivel no la exige)
    seismic_zone_k_D: float | None
    seismic_zone_abs_m: float | None
    seismic_zone_clause: str
    # R5
    hinge: HingeRules | None  # None = la Nota no aplica al nivel
    hinge_default: bool
    hinge_clause: str
    # R10
    tension_full_length_clause: str
    # R11 (sin rótula; con rótula manda HingeRules.hook)
    hook_required: HookKind
    hook_clause: str


_SEISMIC_ZONE = "C.21.12.4.4(a)(b)"

RULES: dict[Dissipation, PierLevelRules] = {
    Dissipation.DES: PierLevelRules(
        level=Dissipation.DES,
        fc_min_MPa=17.5,
        rho_min=0.005, rho_min_clause=f"{TABLE} (DES)",
        min_bars=4, min_bars_clause=f"{TABLE}",
        top_len_m=1.20, top_s_max_mm=75.0, top_clause=f"{TABLE} (DES: 75 mm en los 1.20 m superiores)",
        reinf_len_frac=0.5, reinf_len_min_m=6.0, reinf_len_clause=f"{TABLE} (DES: mitad superior, ≥ 6 m)",
        tie_min_small=3, tie_min_large=4, tie_D_limit_mm=750.0,
        tie_clause=f"{TABLE} (DES: Nº3 hasta D = 750 mm, Nº4 mayores)",
        rest_s_db=16.0, rest_clause=f"{TABLE} (16 db en la zona armada)",
        seismic_zone_k_D=5.0, seismic_zone_abs_m=1.8, seismic_zone_clause=_SEISMIC_ZONE,
        hinge=HingeRules(
            zone_k_D=5.0, zone_abs_m=1.8, zone_clause=_SEISMIC_ZONE,
            pitch_rule="des", pitch_clause="Nota Tabla C.15.11-1 → C.21.6.4.3",
            rho_s_coef=0.12, c10_5_for_hoops=True,
            rho_s_clause="Nota Tabla C.15.11-1 → C.21.6.4.4(a), C.21-6, C.10-5",
            hook=HookKind.SEISMIC, hook_clause="C.21.12.4.4 → C.21.6.4.2 (estribo cerrado de confinamiento)",
        ),
        hinge_default=True,
        hinge_clause="Nota Tabla C.15.11-1; por defecto sí en DES (criterio CivilCode, CR21.12.4.4)",
        tension_full_length_clause="C.15.11.3(c), C.21.12.4.2",
        hook_required=HookKind.SEISMIC,
        hook_clause="C.21.12.4.4 → C.21.6.4.2 (estribo cerrado de confinamiento)",
    ),
    Dissipation.DMO: PierLevelRules(
        level=Dissipation.DMO,
        fc_min_MPa=17.5,
        rho_min=0.005, rho_min_clause=f"{TABLE} (DMO)",
        min_bars=4, min_bars_clause=f"{TABLE}",
        top_len_m=1.20, top_s_max_mm=75.0, top_clause=f"{TABLE} (DMO: 75 mm en los 1.20 m superiores)",
        reinf_len_frac=0.5, reinf_len_min_m=6.0, reinf_len_clause=f"{TABLE} (DMO: mitad superior, ≥ 6 m)",
        tie_min_small=3, tie_min_large=4, tie_D_limit_mm=750.0,
        tie_clause=f"{TABLE} (DMO: Nº3 hasta D = 750 mm, Nº4 mayores)",
        rest_s_db=16.0, rest_clause=f"{TABLE} (16 db en la zona armada)",
        seismic_zone_k_D=None, seismic_zone_abs_m=None, seismic_zone_clause="— (C.21.12 rige solo DES, C.21.12.1.1)",
        hinge=HingeRules(
            zone_k_D=5.0, zone_abs_m=1.8,
            zone_clause="C.21.12.4.4(a)(b) por analogía (criterio CivilCode: Nota Tabla C.15.11-1 en DMO)",
            pitch_rule="dmo", pitch_clause="Nota Tabla C.15.11-1 → C.21.3.5.6(a)-(d)",
            rho_s_coef=0.08, c10_5_for_hoops=True, rho_s_clause="Nota Tabla C.15.11-1 → C.21.3.5.5, C.21-1, C.10-5",
            hook=HookKind.SEISMIC, hook_clause="Nota Tabla C.15.11-1 → C.21.3.5.8 (estribo cerrado de confinamiento)",
        ),
        hinge_default=False,
        hinge_clause="Nota Tabla C.15.11-1; por defecto no en DMO",
        tension_full_length_clause="C.15.11.3(c)",
        hook_required=HookKind.TIE_90, hook_clause="C.7.1.3 (la Tabla C.15.11-1 no exige gancho sísmico)",
    ),
    Dissipation.DMI: PierLevelRules(
        level=Dissipation.DMI,
        fc_min_MPa=17.5,
        rho_min=0.0025, rho_min_clause=f"{TABLE} (DMI)",
        min_bars=4, min_bars_clause=f"{TABLE}",
        top_len_m=0.60, top_s_max_mm=100.0, top_clause=f"{TABLE} (DMI: 100 mm en los 600 mm superiores)",
        reinf_len_frac=1.0 / 3.0, reinf_len_min_m=4.0, reinf_len_clause=f"{TABLE} (DMI: tercio superior, ≥ 4 m)",
        tie_min_small=2, tie_min_large=3, tie_D_limit_mm=500.0,
        tie_clause=f"{TABLE} (DMI: Nº2 hasta D = 500 mm, Nº3 mayores)",
        rest_s_db=16.0, rest_clause=f"{TABLE} (16 db en la zona armada)",
        seismic_zone_k_D=None, seismic_zone_abs_m=None, seismic_zone_clause="— (C.21.12 rige solo DES, C.21.12.1.1)",
        hinge=None, hinge_default=False,
        hinge_clause="— (la Nota de la Tabla C.15.11-1 solo figura en la columna DES/DMO)",
        tension_full_length_clause="C.15.11.3(c)",
        hook_required=HookKind.TIE_90, hook_clause="C.7.1.3",
    ),
}


EXEMPTION_CLAUSE = "C.21.12.4.6"


def rules(level: Dissipation | str, light_exempt: bool = False) -> PierLevelRules:
    """Reglas del nivel. `light_exempt` (C.21.12.4.6: pilotes que soportan edificaciones de uno o dos
    pisos con muros de carga de aporticamiento ligero) exime del refuerzo transversal de C.21.12.4.4 y
    C.21.12.4.5: sin zona sísmica max(5D, 1.8 m) ni gancho sísmico por C.21.6.4.2, y la rótula deja de
    suponerse por defecto. La Tabla C.15.11-1 sigue rigiendo. Solo cambia DES (C.21.12 rige solo DES)."""
    R = RULES[Dissipation(level)]
    if not light_exempt or R.seismic_zone_k_D is None:
        return R
    return replace(
        R,
        seismic_zone_k_D=None, seismic_zone_abs_m=None,
        seismic_zone_clause=f"— ({EXEMPTION_CLAUSE}: exento de C.21.12.4.4)",
        hinge_default=False,
        hinge_clause=f"{R.hinge_clause}; {EXEMPTION_CLAUSE}: no se supone rótula salvo que se declare",
        hook_required=HookKind.TIE_90,
        hook_clause=f"C.7.1.3 ({EXEMPTION_CLAUSE}: exento de C.21.12.4.4 → C.21.6.4.2)",
    )


def hinge_rules(level: Dissipation | str, hinge: bool | None, light_exempt: bool = False) -> HingeRules | None:
    """Reglas de rótula activas: `hinge` None ⇒ el valor por defecto del nivel; DMI ⇒ siempre None."""
    R = rules(level, light_exempt)
    on = R.hinge_default if hinge is None else hinge
    return R.hinge if on else None


def required_hook(level: Dissipation | str, hinge: bool | None,
                  light_exempt: bool = False) -> tuple[HookKind, str]:
    R = rules(level, light_exempt)
    H = hinge_rules(level, hinge, light_exempt)
    if H is not None and _HOOK_RANK[H.hook] > _HOOK_RANK[R.hook_required]:
        return H.hook, H.hook_clause
    return R.hook_required, R.hook_clause


_HOOK_RANK = {HookKind.TIE_90: 0, HookKind.TIE_135: 1, HookKind.SEISMIC: 2}


def hook_satisfies(provided: HookKind, required: HookKind) -> bool:
    return _HOOK_RANK.get(provided, -1) >= _HOOK_RANK.get(required, 0)
