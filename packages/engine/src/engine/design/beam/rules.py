"""Matriz de requisitos por nivel de disipación — vigas de pórtico (contrato, regla 6).

Una entrada explícita por nivel (DES / DMO / DMI). Es la versión ejecutable de la tabla
"Matriz de requisitos por nivel de disipación" de methodology/01_vigas.md §12: el código
decide SOLO con estos campos (nada de "DES o no-DES"). `None` = el requisito no aplica en
ese nivel. "(verificar texto NSR-10)" marca numeración/alcance dudoso.

Vigas que no hacen parte del sistema de resistencia sísmica (`lateral_system=False`) usan la
entrada DMI (C.1–C.20); C.21.13 (DES, elementos no designados) no está implementado.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..types import Dissipation


@dataclass(frozen=True)
class S0Rule:
    """s₀ ≤ min(d/4, k_db·db,long,mín, k_dbe·db,estribo, s_abs)."""

    k_db: float
    k_dbe: float | None
    s_abs_mm: float
    clause: str


@dataclass(frozen=True)
class LevelRules:
    level: Dissipation
    # geometría
    pu_limit_clause: str | None  # Pu ≤ Ag·f'c/10
    ln_4d_clause: str | None
    bw_min_clause: str | None  # bw ≥ max(0.3h, 250)
    bw_support_clause: str | None  # bw ≤ c2 + 2·min(c2, 0.75c1)
    # cuantías
    min_steel_clause: str
    rho_025_clause: str | None
    continuous_clause: str | None  # ≥ 2 barras continuas arriba y abajo
    # relaciones de resistencia a flexión
    k_face: float | None  # Mn⁺cara ≥ k·Mn⁻cara
    k_any: float | None  # Mn(cualquier sección) ≥ k·Mn,máx cara
    ratio_clause: str | None
    # cortante
    capacity: Literal["mpr", "mn_or_2E"] | None
    alpha_fy: float  # 1.25 (Mpr) o 1.0 (Mn)
    capacity_clause: str | None
    vc_zero_clause: str | None
    phi060_clause: str | None
    av_min_everywhere: bool  # estribos mínimos en toda la luz (sísmico) vs solo si Vu > ½φVc
    # confinamiento y estribos
    lo_clause: str | None  # Lo = 2h
    first_hoop_clause: str | None  # primer estribo ≤ 50 mm
    s0: S0Rule | None
    s_out_clause: str  # d/2 fuera de la zona confinada (+ C.11.4.5.3)
    bracing_clause: str | None  # C.7.10.5.3 (esquinas + alternas)
    stirrup_hook: str  # descripción del gancho de estribos
    # anclaje, nudos, traslapos
    hook: Literal["seismic", "standard"]
    hook_clause: str
    joint_20db_clause: str | None
    lap_location_clause: str | None  # fuera de nudos y de 2h
    lap_stirrups_clause: str | None  # s ≤ min(d/4, 100) en el traslapo
    lap_clause: str  # clase del traslapo


DES = LevelRules(
    level=Dissipation.DES,
    pu_limit_clause="C.21.5.1.1", ln_4d_clause="C.21.5.1.2", bw_min_clause="C.21.5.1.3",
    bw_support_clause="C.21.5.1.4",
    min_steel_clause="C.10.5.1, C.10.5.3, C.21.5.2.1", rho_025_clause="C.21.5.2.1",
    continuous_clause="C.21.5.2.1",
    k_face=0.5, k_any=0.25, ratio_clause="C.21.5.2.2",
    capacity="mpr", alpha_fy=1.25, capacity_clause="C.21.5.4.1", vc_zero_clause="C.21.5.4.2",
    phi060_clause="C.9.3.4(a)", av_min_everywhere=True,
    lo_clause="C.21.5.3.1", first_hoop_clause="C.21.5.3.2",
    s0=S0Rule(6.0, None, 150.0, "C.21.5.3.2"),
    s_out_clause="C.21.5.3.4, C.11.4.5.1", bracing_clause="C.21.5.3.3, C.7.10.5.3",
    stirrup_hook="estribo cerrado de confinamiento con gancho sísmico 135° + 6db ≥ 75 mm (C.21.1, C.21.5.3.6)",
    hook="seismic", hook_clause="C.21.7.5.1", joint_20db_clause="C.21.7.2.3",
    lap_location_clause="C.21.5.2.3", lap_stirrups_clause="C.21.5.2.3", lap_clause="C.12.15.1 (clase B)",
)

DMO = LevelRules(
    level=Dissipation.DMO,
    pu_limit_clause="C.21.3.2 (verificar texto NSR-10)", ln_4d_clause=None, bw_min_clause=None,
    bw_support_clause=None,
    min_steel_clause="C.10.5.1, C.10.5.3", rho_025_clause=None,
    continuous_clause="C.21.3.4 (verificar texto NSR-10)",
    k_face=1.0 / 3.0, k_any=0.2, ratio_clause="C.21.3.4.1",
    capacity="mn_or_2E", alpha_fy=1.0, capacity_clause="C.21.3.3", vc_zero_clause=None,
    phi060_clause="C.9.3.4(a) (verificar texto NSR-10)", av_min_everywhere=True,
    lo_clause="C.21.3.4.2", first_hoop_clause="C.21.3.4.2",
    s0=S0Rule(8.0, 24.0, 300.0, "C.21.3.4.2"),
    s_out_clause="C.21.3.4.3, C.11.4.5.1", bracing_clause=None,
    stirrup_hook="estribo cerrado de confinamiento con gancho sísmico 135° en 2h (C.21.3.4.2, verificar texto NSR-10)",
    hook="standard", hook_clause="C.12.5", joint_20db_clause=None,
    lap_location_clause=None, lap_stirrups_clause=None, lap_clause="C.12.15.1 (clase B)",
)

DMI = LevelRules(
    level=Dissipation.DMI,
    pu_limit_clause=None, ln_4d_clause=None, bw_min_clause=None, bw_support_clause=None,
    min_steel_clause="C.10.5.1, C.10.5.3", rho_025_clause=None, continuous_clause=None,
    k_face=None, k_any=None, ratio_clause=None,
    capacity=None, alpha_fy=1.0, capacity_clause=None, vc_zero_clause=None, phi060_clause=None,
    av_min_everywhere=False,
    lo_clause=None, first_hoop_clause=None, s0=None,
    s_out_clause="C.11.4.5.1", bracing_clause=None,
    stirrup_hook="estribo con gancho estándar 90°/135° (C.7.1.3)",
    hook="standard", hook_clause="C.12.5", joint_20db_clause=None,
    lap_location_clause=None, lap_stirrups_clause=None, lap_clause="C.12.15.1 (clase B)",
)

RULES: dict[Dissipation, LevelRules] = {Dissipation.DES: DES, Dissipation.DMO: DMO, Dissipation.DMI: DMI}


def rules_for(dissipation: Dissipation, *, lateral_system: bool = True) -> LevelRules:
    return RULES[Dissipation(dissipation)] if lateral_system else DMI
