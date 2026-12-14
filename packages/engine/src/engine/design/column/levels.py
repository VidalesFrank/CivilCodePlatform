"""Matriz requisito × nivel de disipación para columnas (contrato, regla 6).

Es la traducción literal de la tabla "Matriz de requisitos por nivel de disipación" de
docs/engineering/methodology/02_columnas.md §12. Todos los archivos del módulo leen de aquí:
no hay ramas "DES o no-DES" en el resto del código. Artículos y números de ecuación
contrastados con el texto oficial NSR-10 (Título C, 2026-12-14).

DMO tiene DOS juegos de reglas por C.21.3.2: si la carga axial mayorada de compresión del
elemento Pu ≤ Ag·f'c/10, el detallado es el de C.21.3.4 (`DMO_LOW_AXIAL`); si es mayor, el de
C.21.3.5 (`RULES[DMO]`). `frame_rules()` elige el juego explícitamente con el Pu máximo de las
combinaciones. C.21.3.3 (cortante) y C.21.3.6 (columna fuerte – viga débil) rigen ambos.

DMI: C.21.2.3 exige diseñar a cortante según C.21.3.3 las columnas con ln ≤ 5·c1 (c1 = dimensión
de la columna en la dirección de la luz para la que se determinan los momentos, C.2): se evalúa
por eje de cortante en `shear.capacity_shear` (regla `short_mn_or_amplified_e`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from ..common.hooks import HookKind
from ..types import Dissipation

SoRule = Literal["des", "dmo", "dmo_beam", "general"]
LoRule = Literal["column", "beam_2h"]
SpliceZone = Literal["mid_half", "outside_lo", "any"]
# short_mn_or_amplified_e: C.21.3.3 solo en los ejes con ln ≤ short_column_ratio·c1 (DMI, C.21.2.3)
CapacityRule = Literal["mpr", "mn_or_amplified_e", "short_mn_or_amplified_e", "none"]


@dataclass(frozen=True)
class LevelRules:
    level: Dissipation
    # dimensiones
    dims_min_mm: float | None
    dims_aspect_min: float | None
    dims_clause: str
    # cuantía longitudinal
    rho_clause: str
    # zona confinada
    lo_abs_min_mm: float | None  # None = no hay lo
    lo_clause: str
    so_rule: SoRule
    so_clause: str
    s_mid_rule: Literal["des", "dmo", "dmo_beam", "general"]
    s_mid_clause: str
    # confinamiento
    ash: tuple[float, float] | None  # (coef. con (Ag/Ach − 1), coef. mínimo) o None
    ash_clause: str
    rho_s_hoop_coef: float | None  # ρs ≥ coef·f'c/fyt (espiral y aro circular)
    c10_5_for_hoops: bool  # C.10-5 también para aros circulares (no solo espiral)
    rho_s_clause: str
    hx_max_mm: float
    hx_clause: str
    hook_required: HookKind
    hook_clause: str
    # cortante
    capacity: CapacityRule
    capacity_clause: str
    vc_zero_in_lo: bool
    phi_060: Literal["yes", "no"]  # C.9.3.4: estructuras DMO y DES
    # traslapos
    splice_zone: SpliceZone
    splice_confined: bool  # refuerzo de lo (s ≤ so) en todo el traslapo
    splice_clause: str
    # columna fuerte – viga débil
    scwb_factor: float | None
    scwb_clause: str
    scwb_alt_note: str  # alternativa normativa si no se cumple (no la aplica el motor)
    lo_rule: LoRule = "column"  # column: max(h, ln/6, lo_abs_min); beam_2h: 2h (C.21.3.4.6)
    short_column_ratio: float | None = None  # DMI C.21.2.3: ln ≤ 5·c1
    variant: str = ""  # juego de reglas dentro del nivel (DMO: C.21.3.4 o C.21.3.5 por C.21.3.2)


RULES: dict[Dissipation, LevelRules] = {
    Dissipation.DES: LevelRules(
        level=Dissipation.DES,
        dims_min_mm=300.0, dims_aspect_min=0.4, dims_clause="C.21.6.1.1, C.21.6.1.2",
        rho_clause="C.21.6.3.1",
        lo_abs_min_mm=450.0, lo_clause="C.21.6.4.1",
        so_rule="des", so_clause="C.21.6.4.3 (C.21-5)",
        s_mid_rule="des", s_mid_clause="C.21.6.4.5",
        ash=(0.3, 0.09), ash_clause="C.21.6.4.4(b), C.21-7, C.21-8",
        rho_s_hoop_coef=0.12, c10_5_for_hoops=True, rho_s_clause="C.21.6.4.4(a), C.10-5, C.21-6",
        hx_max_mm=350.0, hx_clause="C.21.6.4.2",
        hook_required=HookKind.SEISMIC, hook_clause="C.2 (estribo cerrado de confinamiento), C.21.6.4.2",
        capacity="mpr", capacity_clause="C.21.6.5.1, C.21.6.5.2",
        vc_zero_in_lo=True, phi_060="yes",
        splice_zone="mid_half", splice_confined=True, splice_clause="C.21.6.3.2, C.12.15.1",
        scwb_factor=1.2, scwb_clause="C.21.6.2.2 (C.21-4)",
        scwb_alt_note="Si no cumple: C.21.6.2.3 (despreciar resistencia y rigidez de la columna; cumplir C.21.13)",
    ),
    Dissipation.DMO: LevelRules(
        level=Dissipation.DMO,
        dims_min_mm=250.0, dims_aspect_min=None, dims_clause="C.21.3.5.1",
        rho_clause="C.21.3.5.2",
        lo_abs_min_mm=500.0, lo_clause="C.21.3.5.6(e)-(g)",
        so_rule="dmo", so_clause="C.21.3.5.6(a)-(d)",
        s_mid_rule="dmo", s_mid_clause="C.21.3.5.11, C.7.10.5.2",
        ash=(0.20, 0.06), ash_clause="C.21.3.5.7, C.21-2, C.21-3",
        rho_s_hoop_coef=0.08, c10_5_for_hoops=True, rho_s_clause="C.21.3.5.5, C.21-1, C.10-5",
        hx_max_mm=350.0, hx_clause="C.21.3.5.8",
        hook_required=HookKind.SEISMIC, hook_clause="C.2 (estribo cerrado de confinamiento), C.21.3.5.8",
        capacity="mn_or_amplified_e", capacity_clause="C.21.3.3",
        vc_zero_in_lo=False, phi_060="yes",
        splice_zone="mid_half", splice_confined=False, splice_clause="C.21.3.5.3, C.12.15.1",
        scwb_factor=1.2, scwb_clause="C.21.3.6.2 (C.21-4)",
        scwb_alt_note="Si no cumple: C.21.3.6.3 (despreciar resistencia y rigidez de la columna, confinarla "
                      "en toda su altura hasta la cimentación; máximo 10 % de las columnas del piso)",
        variant="C.21.3.2: Pu > Ag·f'c/10 ⇒ C.21.3.5",
    ),
    Dissipation.DMI: LevelRules(
        level=Dissipation.DMI,
        dims_min_mm=None, dims_aspect_min=None, dims_clause="—",
        rho_clause="C.10.9.1",
        lo_abs_min_mm=None, lo_clause="—",
        so_rule="general", so_clause="C.7.10.5.2",
        s_mid_rule="general", s_mid_clause="C.7.10.5.2",
        ash=None, ash_clause="—",
        rho_s_hoop_coef=None, c10_5_for_hoops=False, rho_s_clause="C.10.9.3",
        hx_max_mm=math.inf, hx_clause="C.7.10.5.3",
        hook_required=HookKind.TIE_90, hook_clause="C.7.1.3",
        capacity="short_mn_or_amplified_e",
        capacity_clause="C.21.2.3 → C.21.3.3 (solo ejes con ln ≤ 5·c1; si no, C.11 con el cortante del análisis)",
        short_column_ratio=5.0,
        vc_zero_in_lo=False, phi_060="no",
        splice_zone="any", splice_confined=False, splice_clause="C.12.15.1, C.12.17",
        scwb_factor=None, scwb_clause="—", scwb_alt_note="",
    ),
}


# DMO con Pu ≤ Ag·f'c/10 (C.21.3.2 → C.21.3.4, detallado de elemento de pórtico tipo viga).
# Interpretación CivilCode del traslado a columna: h = mayor dimensión de la sección (2h de
# C.21.3.4.6) y d = la menor altura efectiva (d/4 y d/2): ambas conservadoras. La cuantía sigue
# C.10.9.1 (la columna sigue siendo elemento a compresión; C.21.3.4.3 se formula para el refuerzo
# superior e inferior de una viga) y C.7.10.5.2 se mantiene como tope fuera de 2h.
DMO_LOW_AXIAL = LevelRules(
    level=Dissipation.DMO,
    dims_min_mm=200.0, dims_aspect_min=None, dims_clause="C.21.3.2 → C.21.3.4.1",
    rho_clause="C.10.9.1 (C.21.3.2 → C.21.3.4)",
    lo_abs_min_mm=0.0, lo_clause="C.21.3.2 → C.21.3.4.6 (2h)", lo_rule="beam_2h",
    so_rule="dmo_beam", so_clause="C.21.3.2 → C.21.3.4.6(a)-(d)",
    s_mid_rule="dmo_beam", s_mid_clause="C.21.3.2 → C.21.3.4.8, C.7.10.5.2",
    ash=None, ash_clause="—",
    rho_s_hoop_coef=None, c10_5_for_hoops=False, rho_s_clause="C.10.9.3",
    hx_max_mm=math.inf, hx_clause="C.21.3.4.7 → C.7.10.5.3",
    hook_required=HookKind.SEISMIC, hook_clause="C.21.3.4.6 (estribos cerrados de confinamiento), C.21.3.4.8",
    capacity="mn_or_amplified_e", capacity_clause="C.21.3.3",
    vc_zero_in_lo=False, phi_060="yes",
    splice_zone="any", splice_confined=False, splice_clause="C.21.3.4.5 (no en el nudo), C.12.15.1",
    scwb_factor=1.2, scwb_clause="C.21.3.6.2 (C.21-4)",
    scwb_alt_note=RULES[Dissipation.DMO].scwb_alt_note,
    variant="C.21.3.2: Pu ≤ Ag·f'c/10 ⇒ C.21.3.4",
)

Level = Dissipation | LevelRules


def rules(level: Level) -> LevelRules:
    """Reglas del nivel. Acepta un `LevelRules` ya resuelto (p. ej. el de `frame_rules`)."""
    if isinstance(level, LevelRules):
        return level
    return RULES[Dissipation(level)]


def dmo_axial_limit_kN(Ag_mm2: float, fc_MPa: float) -> float:
    """C.21.3.2: Ag·f'c/10 (kN)."""
    return Ag_mm2 * fc_MPa / 10.0 / 1e3


def frame_rules(level: Dissipation, Pu_max_kN: float, Ag_mm2: float, fc_MPa: float) -> LevelRules:
    """Juego de reglas del elemento según el nivel y, en DMO, según C.21.3.2.

    DES: C.21.6 (siempre). DMO: C.21.3.5 si Pu,max > Ag·f'c/10; C.21.3.4 si no. DMI: C.21.2/C.7.
    """
    match Dissipation(level):
        case Dissipation.DES:
            return RULES[Dissipation.DES]
        case Dissipation.DMO:
            if Pu_max_kN > dmo_axial_limit_kN(Ag_mm2, fc_MPa):
                return RULES[Dissipation.DMO]
            return DMO_LOW_AXIAL
        case Dissipation.DMI:
            return RULES[Dissipation.DMI]
    raise ValueError(f"Nivel de disipación desconocido: {level}")


_HOOK_RANK = {HookKind.TIE_90: 0, HookKind.TIE_135: 1, HookKind.SEISMIC: 2}


def hook_satisfies(provided: HookKind, required: HookKind) -> bool:
    return _HOOK_RANK.get(provided, -1) >= _HOOK_RANK[required]
