"""Matriz requisito × nivel de disipación — muro de sótano (07_no_estructurales.md §12.2).

El muro de sótano que solo contiene el terreno (fuera del plano) NO hace parte del sistema de
resistencia sísmica: sus requisitos (C.10, C.11, C.12, C.14.3, H.6) son los mismos en DES, DMO y DMI,
y aquí se declaran explícitamente para cada nivel. Cuando el ingeniero marca `sfrs_member=True`
(el muro también resiste fuerzas sísmicas en su plano) el refuerzo distribuido y los empalmes
siguen la matriz del módulo de muros (`engine.design.wall.levels`): C.21.9.2.1 en DES y DMO
(DMO vía C.21.4), C.14.3 / C.11.9.9 en DMI. El diseño en el plano se hace con `engine.design.wall`.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import DesignOptions, Dissipation
from ..wall.levels import level_rules as wall_level_rules


@dataclass(frozen=True)
class BasementLevelRules:
    level: Dissipation
    rho_v_min: float | None  # None ⇒ C.14.3.2 según barra
    rho_h_min: float | None  # None ⇒ C.14.3.3 según barra
    s_max_mm: float | None  # None ⇒ min(3t, 450) (C.14.3.5)
    rho_clause: str
    ld_factor: float  # multiplicador de ld para empalmes (C.21.9.2.3 en zonas de fluencia)
    splice_clause: str
    seismic_required: bool  # H.6.8: el empuje sísmico se incluye en todas las zonas


def level_rules(opts: DesignOptions, sfrs_member: bool) -> BasementLevelRules:
    lvl = opts.dissipation
    if not sfrs_member:
        match lvl:
            case Dissipation.DES:
                return BasementLevelRules(lvl, None, None, None, "C.14.3.2, C.14.3.3, C.14.3.5", 1.0,
                                          "C.12.15.1 (clase B)", True)
            case Dissipation.DMO:
                return BasementLevelRules(lvl, None, None, None, "C.14.3.2, C.14.3.3, C.14.3.5", 1.0,
                                          "C.12.15.1 (clase B)", True)
            case Dissipation.DMI:
                return BasementLevelRules(lvl, None, None, None, "C.14.3.2, C.14.3.3, C.14.3.5", 1.0,
                                          "C.12.15.1 (clase B)", True)
        raise ValueError(f"Nivel desconocido: {lvl}")
    wr = wall_level_rules(opts)
    if wr.rho_min_model == "C.21.9.2.1":  # DES y DMO
        return BasementLevelRules(lvl, 0.0025, 0.0025, 450.0, wr.rho_min_clause, wr.ld_yield_factor,
                                  wr.splice_clause, True)
    return BasementLevelRules(lvl, None, None, None, wr.rho_min_clause, wr.ld_yield_factor, wr.splice_clause, True)
