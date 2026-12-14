"""Matriz requisito × nivel de disipación para muros (03_muros.md §12).

Cada nivel (DES, DMO, DMI) se define EXPLÍCITAMENTE aquí; ningún otro archivo del módulo
decide "DMI vs el resto". Los valores marcados `verify` no se han confirmado contra el texto
oficial de NSR-10 y se reportan en las notas de los chequeos.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..types import DesignOptions, Dissipation

DMO_REF = "C.21.4 (verificar texto NSR-10)"


@dataclass(frozen=True)
class LevelRules:
    level: Dissipation
    flexure_clause: str
    # cortante en el plano
    shear_model: Literal["C.21.9.4", "C.11.9"]
    shear_clause: str
    phi_060: bool  # C.9.3.4(a): φ = 0.60 si Vn < V(Mn)
    phi_clause: str
    pier_group_cap: bool  # C.21.9.4.4: 0.66√f'c·ΣAcv
    # refuerzo distribuido
    rho_min_model: Literal["C.21.9.2.1", "C.11.9.9"]
    rho_min_clause: str
    rho_l_ge_rho_t: bool  # C.21.9.4.3 (hw/lw ≤ 2)
    curtains_by_shear: bool  # C.21.9.2.2 (Vu > 0.17λ√f'c·Acv)
    curtains_clause: str
    spacing_model: Literal["C.21.9.2.1", "C.11.9.9"]
    spacing_clause: str
    # elementos de borde
    special_eb: bool
    eb_clause: str
    drift_min: float  # δu/hw mínimo (método de deformaciones)
    sigma_require: float  # ×f'c (método de esfuerzos)
    sigma_discontinue: float  # ×f'c
    ash_coef: float  # ec. C.21-5
    eb_spacing_model: Literal["C.21.6.4.3", "C.21.3.5.6"]
    hx_max_mm: float | None
    nonspecial_edge: Literal["C.21.9.6.5", "C.14.3.6"]
    hook_rule: bool  # C.21.9.6.5(b)
    anchorage_rule: bool  # C.21.9.6.4(e)
    support_ext_rule: bool  # C.21.9.6.4(d)
    # empalmes del refuerzo
    splice_clause: str = ""
    ld_yield_factor: float = 1.0  # C.21.9.2.3(c): ld × 1.25 donde la fluencia es probable
    mech_t1_in_yield_zone: bool = True  # False: tipo 1 y soldados prohibidos en zona de fluencia
    note: str = ""


def _des(tol: float) -> LevelRules:
    return LevelRules(
        level=Dissipation.DES, flexure_clause="C.10.2, C.10.3.6, C.9.3.2.2, C.21.9.5",
        shear_model="C.21.9.4", shear_clause="C.21.9.4.1, C.21.9.4.4",
        phi_060=True, phi_clause="C.9.3.4(a)", pier_group_cap=True,
        rho_min_model="C.21.9.2.1", rho_min_clause="C.21.9.2.1",
        rho_l_ge_rho_t=True,
        curtains_by_shear=True, curtains_clause="C.21.9.2.2, C.14.3.4",
        spacing_model="C.21.9.2.1", spacing_clause="C.21.9.2.1, C.14.3.5",
        special_eb=True, eb_clause="C.21.9.6",
        drift_min=0.007, sigma_require=0.20, sigma_discontinue=0.15, ash_coef=0.09,
        eb_spacing_model="C.21.6.4.3", hx_max_mm=350.0,
        nonspecial_edge="C.21.9.6.5", hook_rule=True, anchorage_rule=True, support_ext_rule=True,
        splice_clause="C.21.9.2.3, C.12.15, C.21.1.6, C.21.1.7", ld_yield_factor=1.25, mech_t1_in_yield_zone=False,
    )


def _dmo(co: dict[str, object]) -> LevelRules:
    return LevelRules(
        level=Dissipation.DMO, flexure_clause=f"C.10.2, C.10.3.6, C.9.3.2.2, {DMO_REF} → C.21.9.5",
        shear_model="C.21.9.4", shear_clause=f"{DMO_REF} → C.21.9.4.1, C.21.9.4.4",
        phi_060=bool(co.get("wall_dmo_phi_060", True)), phi_clause="C.9.3.4(a) (verificar alcance DMO)",
        pier_group_cap=True,
        rho_min_model="C.21.9.2.1", rho_min_clause=f"{DMO_REF} → C.21.9.2.1",
        rho_l_ge_rho_t=True,
        curtains_by_shear=True, curtains_clause=f"{DMO_REF} → C.21.9.2.2, C.14.3.4",
        spacing_model="C.21.9.2.1", spacing_clause=f"{DMO_REF} → C.21.9.2.1, C.14.3.5",
        special_eb=True, eb_clause=f"{DMO_REF}",
        drift_min=float(co.get("wall_dmo_drift_min", 0.0035)),
        sigma_require=float(co.get("wall_dmo_sigma_require", 0.30)),
        sigma_discontinue=float(co.get("wall_dmo_sigma_discontinue", 0.22)),
        ash_coef=float(co.get("wall_dmo_ash_coef", 0.06)),
        eb_spacing_model="C.21.3.5.6", hx_max_mm=350.0,
        nonspecial_edge="C.21.9.6.5", hook_rule=True, anchorage_rule=True, support_ext_rule=True,
        splice_clause=f"{DMO_REF} → C.21.9.2.3, C.12.15, C.21.1.6",
        ld_yield_factor=float(co.get("wall_dmo_ld_factor", 1.25)),
        mech_t1_in_yield_zone=bool(co.get("wall_dmo_mech_t1_in_yield_zone", False)),
        note="DMO: δu/hw ≥ 0.0035, σ 0.30/0.22f'c, Ash 0.06 y s ≤ min(8db, 16dbe, b/2, 150) "
             "(verificar texto NSR-10)",
    )


def _dmi() -> LevelRules:
    return LevelRules(
        level=Dissipation.DMI, flexure_clause="C.14.4 → C.10.2, C.10.3.6, C.9.3.2.2",
        shear_model="C.11.9", shear_clause="C.11.9.3, C.11.9.5, C.11.9.9",
        phi_060=False, phi_clause="C.9.3.2.3", pier_group_cap=False,
        rho_min_model="C.11.9.9", rho_min_clause="C.11.9.8, C.11.9.9, C.14.3",
        rho_l_ge_rho_t=False,  # sustituido por la ec. de C.11.9.9.4
        curtains_by_shear=False, curtains_clause="C.14.3.4",
        spacing_model="C.11.9.9", spacing_clause="C.11.9.9.3, C.11.9.9.5, C.14.3.5",
        special_eb=False, eb_clause="no aplica (C.14)",
        drift_min=0.0, sigma_require=0.0, sigma_discontinue=0.0, ash_coef=0.0,
        eb_spacing_model="C.21.6.4.3", hx_max_mm=None,
        nonspecial_edge="C.14.3.6", hook_rule=False, anchorage_rule=False, support_ext_rule=False,
        splice_clause="C.14.3, C.12.15, C.12.14.3", ld_yield_factor=1.0, mech_t1_in_yield_zone=True,
    )


def level_rules(opts: DesignOptions | Dissipation) -> LevelRules:
    if isinstance(opts, Dissipation):
        opts = DesignOptions(dissipation=opts)
    co = opts.company
    match opts.dissipation:
        case Dissipation.DES:
            return _des(1.0)
        case Dissipation.DMO:
            return _dmo(co)
        case Dissipation.DMI:
            return _dmi()
    raise ValueError(f"Nivel de disipación desconocido: {opts.dissipation}")


def as_rules(x: LevelRules | Dissipation | DesignOptions) -> LevelRules:
    return x if isinstance(x, LevelRules) else level_rules(x)
