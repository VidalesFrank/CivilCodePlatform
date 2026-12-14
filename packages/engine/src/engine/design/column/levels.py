"""Matriz requisito × nivel de disipación para columnas (contrato, regla 6).

Es la traducción literal de la tabla "Matriz de requisitos por nivel de disipación" de
docs/engineering/methodology/02_columnas.md §12. Todos los archivos del módulo leen de aquí:
no hay ramas "DES o no-DES" en el resto del código. Los valores marcados (verificar) están
pendientes de contrastar con el texto NSR-10.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from ..common.hooks import HookKind
from ..types import Dissipation

SoRule = Literal["des", "dmo", "general"]
SpliceZone = Literal["mid_half", "outside_lo", "any"]
CapacityRule = Literal["mpr", "mn_or_amplified_e", "none"]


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
    s_mid_rule: Literal["des", "general"]
    s_mid_clause: str
    # confinamiento
    ash: tuple[float, float] | None  # (coef. C.21-4, coef. C.21-5) o None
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
    phi_060: Literal["yes", "option", "no"]
    # traslapos
    splice_zone: SpliceZone
    splice_confined: bool  # refuerzo de lo (s ≤ so) en todo el traslapo
    splice_clause: str
    # columna fuerte – viga débil
    scwb_factor: float | None
    scwb_clause: str


RULES: dict[Dissipation, LevelRules] = {
    Dissipation.DES: LevelRules(
        level=Dissipation.DES,
        dims_min_mm=300.0, dims_aspect_min=0.4, dims_clause="C.21.6.1.1, C.21.6.1.2",
        rho_clause="C.21.6.3.1",
        lo_abs_min_mm=450.0, lo_clause="C.21.6.4.1",
        so_rule="des", so_clause="C.21.6.4.3",
        s_mid_rule="des", s_mid_clause="C.21.6.4.5",
        ash=(0.3, 0.09), ash_clause="C.21.6.4.4(b), C.21-4, C.21-5",
        rho_s_hoop_coef=0.12, c10_5_for_hoops=True, rho_s_clause="C.21.6.4.4(a), C.10-5, C.21-3",
        hx_max_mm=350.0, hx_clause="C.21.6.4.2",
        hook_required=HookKind.SEISMIC, hook_clause="C.21.1 (gancho sísmico), C.21.6.4.2",
        capacity="mpr", capacity_clause="C.21.6.5.1, C.21.6.5.2",
        vc_zero_in_lo=True, phi_060="yes",
        splice_zone="mid_half", splice_confined=True, splice_clause="C.21.6.3.3, C.12.15.1",
        scwb_factor=1.2, scwb_clause="C.21.6.2.2",
    ),
    Dissipation.DMO: LevelRules(
        level=Dissipation.DMO,
        dims_min_mm=250.0, dims_aspect_min=None, dims_clause="C.21.3.5.1 (verificar texto NSR-10)",
        rho_clause="C.10.9.1",
        lo_abs_min_mm=500.0, lo_clause="C.21.3.5.6 (verificar texto NSR-10)",
        so_rule="dmo", so_clause="C.21.3.5.6 (verificar texto NSR-10)",
        s_mid_rule="general", s_mid_clause="C.21.3.5.8 → C.7.10.5.2 (verificar texto NSR-10)",
        ash=(0.20, 0.06), ash_clause="C.21.3.5.7 (verificar texto NSR-10)",
        rho_s_hoop_coef=0.08, c10_5_for_hoops=False, rho_s_clause="C.10.9.3, C.21.3.5.7 (verificar texto NSR-10)",
        hx_max_mm=math.inf, hx_clause="C.7.10.5.3",
        hook_required=HookKind.SEISMIC, hook_clause="C.21.1, C.21.3.5 (verificar texto NSR-10)",
        capacity="mn_or_amplified_e", capacity_clause="C.21.3.3",
        vc_zero_in_lo=False, phi_060="option",
        splice_zone="outside_lo", splice_confined=False, splice_clause="C.12.15.1, C.12.17 (fuera de lo: criterio CivilCode)",
        scwb_factor=None, scwb_clause="no exigido en DMO (verificar texto NSR-10)",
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
        capacity="none", capacity_clause="C.11 (solo cortante del análisis)",
        vc_zero_in_lo=False, phi_060="no",
        splice_zone="any", splice_confined=False, splice_clause="C.12.15.1, C.12.17",
        scwb_factor=None, scwb_clause="—",
    ),
}


def rules(level: Dissipation) -> LevelRules:
    return RULES[Dissipation(level)]


_HOOK_RANK = {HookKind.TIE_90: 0, HookKind.TIE_135: 1, HookKind.SEISMIC: 2}


def hook_satisfies(provided: HookKind, required: HookKind) -> bool:
    return _HOOK_RANK.get(provided, -1) >= _HOOK_RANK[required]
