"""Matriz requisito × nivel de disipación para pilas y pilotes (contrato, regla 6).

Traducción literal de "Matriz de requisitos por nivel de disipación" (§12 de
docs/engineering/methodology/04_pilas_pilotes.md). El resto del módulo lee de aquí: no hay
ramas "DES o no-DES". Filas marcadas (verificar) pendientes de contrastar con el texto NSR-10.

R1 cuantía longitudinal mínima          R5 separación en la zona confinada
R2 número mínimo de barras              R6 separación fuera de la zona (no varía)
R3 longitud de la zona confinada        R7 continuidad del refuerzo longitudinal
R4 ρs en la zona confinada              R8 gancho de los aros
R9 φ de cortante (no varía: 0.75)       R10 esfuerzos axiales [EMPRESA] (no varía)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..common.hooks import HookKind
from ..types import Dissipation

PitchRule = Literal["des", "dmo", "none"]


@dataclass(frozen=True)
class PierLevelRules:
    level: Dissipation
    # R1, R2
    rho_min: float
    rho_min_clause: str
    min_bars: int
    min_bars_clause: str
    # R3: zona confinada superior = max(k·D, abs) + tramo sin soporte lateral; None = no hay zona
    conf_zone_k_D: float | None
    conf_zone_abs_m: float | None
    conf_zone_clause: str
    # R4: ρs en la zona — coeficiente de ρs ≥ coef·f'c/fyt y si C.10-5 aplica también a aros
    rho_s_coef: float | None
    c10_5_for_hoops: bool
    rho_s_clause: str
    # R5
    pitch_rule: PitchRule
    pitch_clause: str
    # R7: tracción ⇒ refuerzo continuo en toda la longitud
    tension_full_length_clause: str
    conf_zone_reinforced: bool  # el refuerzo longitudinal debe cubrir al menos la zona confinada
    # R8
    hook_required: HookKind
    hook_clause: str


RULES: dict[Dissipation, PierLevelRules] = {
    Dissipation.DES: PierLevelRules(
        level=Dissipation.DES,
        rho_min=0.005, rho_min_clause="C.10.9.1 con Ag reducida C.10.8.4 (0.01·Ag/2) (verificar C.21.12.4)",
        min_bars=6, min_bars_clause="C.10.9.2",
        conf_zone_k_D=5.0, conf_zone_abs_m=1.8, conf_zone_clause="C.21.12.4.4(a)(b)",
        rho_s_coef=0.12, c10_5_for_hoops=True, rho_s_clause="C.21.12.4.4 → C.21.6.4.4(a), C.21-3, C.10-5",
        pitch_rule="des", pitch_clause="C.21.12.4.4 → C.21.6.4.3",
        tension_full_length_clause="C.21.12.4.2",
        conf_zone_reinforced=True,
        hook_required=HookKind.SEISMIC, hook_clause="C.21.12.4.4 → C.21.6.4.2, C.21.1 (gancho sísmico)",
    ),
    Dissipation.DMO: PierLevelRules(
        level=Dissipation.DMO,
        rho_min=0.005, rho_min_clause="C.10.9.1 con Ag reducida C.10.8.4 (0.01·Ag/2) (verificar C.21.12.4)",
        min_bars=6, min_bars_clause="C.10.9.2",
        conf_zone_k_D=5.0, conf_zone_abs_m=1.8,
        conf_zone_clause="C.21.12.4.4(a)(b) (verificar alcance de C.21.12 en DMO)",
        rho_s_coef=0.08, c10_5_for_hoops=False,
        rho_s_clause="C.21.3.5.7 por analogía con columnas DMO, C.10-5 si espiral (verificar texto NSR-10)",
        pitch_rule="dmo", pitch_clause="C.21.3.5.6 por analogía con columnas DMO (verificar texto NSR-10)",
        tension_full_length_clause="C.21.12.4.2 (verificar alcance en DMO)",
        conf_zone_reinforced=True,
        hook_required=HookKind.SEISMIC, hook_clause="C.21.1, C.21.3.5 (verificar texto NSR-10)",
    ),
    Dissipation.DMI: PierLevelRules(
        level=Dissipation.DMI,
        rho_min=0.005, rho_min_clause="C.10.9.1 con Ag reducida C.10.8.4 (0.01·Ag/2)",
        min_bars=6, min_bars_clause="C.10.9.2",
        conf_zone_k_D=None, conf_zone_abs_m=None, conf_zone_clause="— (sin zona confinada)",
        rho_s_coef=None, c10_5_for_hoops=False, rho_s_clause="C.10.9.3 (solo espiral)",
        pitch_rule="none", pitch_clause="C.7.10.4.3 / C.7.10.5.2",
        tension_full_length_clause="C.12.1 (la tracción debe transferirse al suelo: criterio CivilCode)",
        conf_zone_reinforced=False,
        hook_required=HookKind.TIE_90, hook_clause="C.7.1.3",
    ),
}


def rules(level: Dissipation | str) -> PierLevelRules:
    return RULES[Dissipation(level)]


_HOOK_RANK = {HookKind.TIE_90: 0, HookKind.TIE_135: 1, HookKind.SEISMIC: 2}


def hook_satisfies(provided: HookKind, required: HookKind) -> bool:
    return _HOOK_RANK.get(provided, -1) >= _HOOK_RANK.get(required, 0)
