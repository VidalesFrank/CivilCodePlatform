"""Matriz requisito × nivel de disipación para muros (03_muros.md §12).

Cada nivel (DES, DMO, DMI) se define EXPLÍCITAMENTE aquí; ningún otro archivo del módulo
decide "DMI vs el resto". Artículos y valores contrastados con el texto oficial NSR-10, Título C
(2026-12-14). DMO: C.21.4.4 remite a C.21.9 con las excepciones de C.21.4.4.1 a C.21.4.4.4. Los
valores normativos de DMO que la empresa puede sustituir (opts.company) se reportan en una nota
si difieren del valor NSR-10.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..types import DesignOptions, Dissipation

DMO_REF = "C.21.4.4"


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
    c14_rho_exception: bool  # C.21.9.2.2: Grupo de Uso I, ≤ 3 pisos, solo vivienda ⇒ cuantías C.14.3
    c14_rho_exception_clause: str
    rho_l_ge_rho_t: bool  # C.21.9.4.3 (hw/lw ≤ 2)
    curtains_by_shear: bool  # C.21.9.2.3 (Vu > 0.17λ√f'c·Acv)
    curtains_clause: str
    spacing_model: Literal["C.21.9.2.1", "C.11.9.9"]
    spacing_clause: str
    # elementos de borde
    special_eb: bool
    eb_clause: str
    drift_min: float  # δu/hw mínimo (método de deformaciones)
    sigma_require: float  # ×f'c (método de esfuerzos)
    sigma_discontinue: float  # ×f'c
    ash_coef: float  # DES ec. C.21-8 (0.09); DMO ec. C.21-3 (0.06)
    eb_spacing_model: Literal["C.21.6.4.3", "C.21.3.5.6"]
    hx_max_mm: float | None
    eb_s_clause: str  # separación de estribos del EB especial
    eb_hx_clause: str  # hx entre ramas
    eb_ash_clause: str  # Ash del EB especial
    nonspecial_edge: Literal["C.21.9.6.5", "C.14.3.6"]
    hook_rule: bool  # C.21.9.6.5(b)
    anchorage_rule: bool  # C.21.9.6.4(e)
    support_ext_rule: bool  # C.21.9.6.4(d)
    # empalmes del refuerzo
    splice_clause: str = ""
    ld_yield_factor: float = 1.0  # C.21.9.2.4(c): ld × 1.25 donde la fluencia es probable
    mech_t1_in_yield_zone: bool = True  # False: tipo 1 y soldados prohibidos en zona de fluencia
    note: str = ""


def _des(tol: float) -> LevelRules:
    return LevelRules(
        level=Dissipation.DES, flexure_clause="C.10.2, C.10.3.6, C.9.3.2.2, C.21.9.5",
        shear_model="C.21.9.4", shear_clause="C.21.9.4.1, C.21.9.4.4",
        phi_060=True, phi_clause="C.9.3.4(a)", pier_group_cap=True,
        rho_min_model="C.21.9.2.1", rho_min_clause="C.21.9.2.1",
        c14_rho_exception=True, c14_rho_exception_clause="C.21.9.2.2 (A.2.5.1)",
        rho_l_ge_rho_t=True,
        curtains_by_shear=True, curtains_clause="C.21.9.2.3, C.14.3.4",
        spacing_model="C.21.9.2.1", spacing_clause="C.21.9.2.1, C.14.3.5",
        special_eb=True, eb_clause="C.21.9.6",
        drift_min=0.007, sigma_require=0.20, sigma_discontinue=0.15, ash_coef=0.09,
        eb_spacing_model="C.21.6.4.3", hx_max_mm=350.0,
        eb_s_clause="C.21.9.6.4(c), C.21.6.4.3", eb_hx_clause="C.21.9.6.4(c), C.21.6.4.2",
        eb_ash_clause="C.21.9.6.4(c), C.21.6.4.4(b), C.21-8",
        nonspecial_edge="C.21.9.6.5", hook_rule=True, anchorage_rule=True, support_ext_rule=True,
        splice_clause="C.21.9.2.4, C.12.15, C.21.1.6, C.21.1.7", ld_yield_factor=1.25, mech_t1_in_yield_zone=False,
    )


# Valores normativos DMO (C.21.4.4) que la empresa puede sustituir: clave → (valor NSR-10, artículo)
_DMO_NSR = {
    "wall_dmo_drift_min": (0.0035, "C.21.4.4.1"),
    "wall_dmo_sigma_require": (0.30, "C.21.4.4.2"),
    "wall_dmo_sigma_discontinue": (0.22, "C.21.4.4.2"),
    "wall_dmo_ash_coef": (0.06, "C.21.4.4.3 → C.21-3"),
    "wall_dmo_ld_factor": (1.25, "C.21.4.4 → C.21.9.2.4(c)"),
    "wall_dmo_mech_t1_in_yield_zone": (False, "C.21.4.4 → C.21.9.2.4(d), C.21.1.6.2"),
}


def _dmo(co: dict[str, object]) -> LevelRules:
    def val(key: str) -> object:
        return co.get(key, _DMO_NSR[key][0])

    overrides = [f"{k} = {co[k]} (NSR-10 {_DMO_NSR[k][1]}: {_DMO_NSR[k][0]})"
                 for k in _DMO_NSR if k in co and co[k] != _DMO_NSR[k][0]]
    return LevelRules(
        level=Dissipation.DMO, flexure_clause=f"C.10.2, C.10.3.6, C.9.3.2.2, {DMO_REF} → C.21.9.5",
        shear_model="C.21.9.4", shear_clause=f"{DMO_REF} → C.21.9.4.1, C.21.9.4.4",
        phi_060=True, phi_clause="C.9.3.4(a)",  # C.9.3.4 rige estructuras DMO y DES
        pier_group_cap=True,
        rho_min_model="C.21.9.2.1", rho_min_clause=f"{DMO_REF} → C.21.9.2.1",
        c14_rho_exception=True, c14_rho_exception_clause=f"{DMO_REF} → C.21.9.2.2 (A.2.5.1)",
        rho_l_ge_rho_t=True,
        curtains_by_shear=True, curtains_clause=f"{DMO_REF} → C.21.9.2.3, C.14.3.4",
        spacing_model="C.21.9.2.1", spacing_clause=f"{DMO_REF} → C.21.9.2.1, C.14.3.5",
        special_eb=True, eb_clause=f"{DMO_REF}",
        drift_min=float(val("wall_dmo_drift_min")),  # type: ignore[arg-type]
        sigma_require=float(val("wall_dmo_sigma_require")),  # type: ignore[arg-type]
        sigma_discontinue=float(val("wall_dmo_sigma_discontinue")),  # type: ignore[arg-type]
        ash_coef=float(val("wall_dmo_ash_coef")),  # type: ignore[arg-type]
        eb_spacing_model="C.21.3.5.6", hx_max_mm=350.0,
        eb_s_clause="C.21.4.4.3 → C.21.3.5.6(a)-(d)", eb_hx_clause="C.21.4.4.3 → C.21.3.5.8",
        eb_ash_clause="C.21.4.4.3 → C.21.3.5.7, C.21-3",
        nonspecial_edge="C.21.9.6.5", hook_rule=True, anchorage_rule=True, support_ext_rule=True,
        splice_clause=f"{DMO_REF} → C.21.9.2.4, C.12.15, C.21.1.6, C.21.1.7",
        ld_yield_factor=float(val("wall_dmo_ld_factor")),  # type: ignore[arg-type]
        mech_t1_in_yield_zone=bool(val("wall_dmo_mech_t1_in_yield_zone")),
        note=("DMO: valores normativos sustituidos por la empresa: " + "; ".join(overrides)) if overrides else "",
    )


def _dmi() -> LevelRules:
    return LevelRules(
        level=Dissipation.DMI, flexure_clause="C.14.4 → C.10.2, C.10.3.6, C.9.3.2.2",
        shear_model="C.11.9", shear_clause="C.11.9.3, C.11.9.5, C.11.9.9",
        phi_060=False, phi_clause="C.9.3.2.3", pier_group_cap=False,
        rho_min_model="C.11.9.9", rho_min_clause="C.11.9.8, C.11.9.9, C.14.3",
        # C.21.9.2.2 es excepción a C.21.9.2.1, que DMI no usa: sus mínimos ya son C.14.3 salvo
        # cuando C.11.9.9 exige refuerzo por cortante, que la excepción no releva.
        c14_rho_exception=False, c14_rho_exception_clause="no aplica (DMI: C.11.9.8-9, C.14.3)",
        rho_l_ge_rho_t=False,  # sustituido por la ec. de C.11.9.9.4
        curtains_by_shear=False, curtains_clause="C.14.3.4",
        spacing_model="C.11.9.9", spacing_clause="C.11.9.9.3, C.11.9.9.5, C.14.3.5",
        special_eb=False, eb_clause="no aplica (C.14)",
        drift_min=0.0, sigma_require=0.0, sigma_discontinue=0.0, ash_coef=0.0,
        eb_spacing_model="C.21.6.4.3", hx_max_mm=None,
        eb_s_clause="—", eb_hx_clause="—", eb_ash_clause="—",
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
