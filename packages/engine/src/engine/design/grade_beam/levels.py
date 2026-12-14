"""Matriz de requisitos por nivel de disipación — vigas de fundación / amarre.

Versión ejecutable de la tabla §3.2.1 de docs/engineering/methodology/06_cimentaciones.md.
Una entrada explícita por nivel (regla 6 del contrato; prohibido el atajo "DES o no-DES").
`None` = el requisito no aplica en ese nivel. "(verificar texto NSR-10)" marca numeración o
alcance que el ingeniero debe confirmar.

G1 fuerza de amarre             G2 dimensión mayor ≥ ln/k        G3 dimensión menor (DES)
G4 estribos cerrados            G5 continuidad y anclaje          G6 cuantía mínima por cara
G7 flexión desde columnas del sistema sísmico (C.21.12.3.3)      G8 φ de cortante
G9 traslapos                    G10 T simultánea con momentos de combinaciones sísmicas
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import Dissipation


@dataclass(frozen=True)
class GradeBeamRules:
    level: Dissipation
    # G1
    tie_clause: str
    # G2: dimensión mayor ≥ ln / k_dim
    k_dim: float
    dim_clause: str
    # G3: dimensión menor ≥ min(ln/20, 450 mm)
    min_dim_clause: str | None
    # G4: estribos cerrados en toda la longitud
    stirrup_half_bmin_300: str | None  # s ≤ min(bmin/2, 300 mm)
    stirrup_compression_clause: str  # C.7.10.5.2: s ≤ min(16db, 48dbt, bmin)
    stirrup_hook: str
    # G5
    anchorage_clause: str
    # G7
    frame_flexure: str
    # G9
    lap_clause: str


DES = GradeBeamRules(
    level=Dissipation.DES,
    tie_clause="C.15.13, C.21.12.3 (verificar texto NSR-10)",
    k_dim=20.0, dim_clause="C.15.13 (verificar texto NSR-10): dimensión mayor ≥ ln/20 (DES)",
    min_dim_clause="C.21.12.3.2: dimensión menor ≥ ln/20, sin exceder 450 mm",
    stirrup_half_bmin_300="C.21.12.3.2",
    stirrup_compression_clause="C.7.10.5.2",
    stirrup_hook="estribo cerrado con gancho sísmico 135° + 6db ≥ 75 mm (C.21.1, C.21.12.3.2)",
    anchorage_clause="C.21.12.3.1: refuerzo continuo, desarrollado a tracción dentro o más allá de la "
                     "columna o anclado en la zapata/dado",
    frame_flexure="C.21.12.3.3: si recibe flexión de columnas del sistema sísmico se diseña como viga DES "
                  "(C.21.5) — usar el módulo `beam`",
    lap_clause="C.12.15.1 clase B",
)

DMO = GradeBeamRules(
    level=Dissipation.DMO,
    tie_clause="C.15.13 (verificar texto NSR-10)",
    k_dim=30.0, dim_clause="C.15.13 (verificar texto NSR-10): dimensión mayor ≥ ln/30 (DMO)",
    min_dim_clause=None,
    stirrup_half_bmin_300="C.15.13 (verificar texto NSR-10)",
    stirrup_compression_clause="C.7.10.5.2",
    stirrup_hook="estribo cerrado con gancho 135° (C.7.1.3c; gancho sísmico recomendado, verificar texto NSR-10)",
    anchorage_clause="C.15.13 (verificar texto NSR-10): refuerzo continuo desarrollado a tracción en los apoyos",
    frame_flexure="C.21.3 (verificar texto NSR-10): si recibe flexión de columnas del sistema sísmico se "
                  "diseña como viga DMO — usar el módulo `beam`",
    lap_clause="C.12.15.1 clase B",
)

DMI = GradeBeamRules(
    level=Dissipation.DMI,
    tie_clause="C.15.13 (verificar si aplica en amenaza sísmica baja)",
    k_dim=40.0, dim_clause="C.15.13 (verificar texto NSR-10): dimensión mayor ≥ ln/40 (DMI)",
    min_dim_clause=None,
    stirrup_half_bmin_300=None,
    stirrup_compression_clause="C.7.10.5.2",
    stirrup_hook="estribo cerrado con gancho estándar 135° (C.7.1.3c)",
    anchorage_clause="C.15.13 (verificar texto NSR-10): refuerzo continuo desarrollado a tracción en los apoyos",
    frame_flexure="C.9/C.10: la flexión de columnas se verifica aquí (P-M y cortante)",
    lap_clause="C.12.15.1 clase B",
)

RULES: dict[Dissipation, GradeBeamRules] = {Dissipation.DES: DES, Dissipation.DMO: DMO, Dissipation.DMI: DMI}


def rules_for(level: Dissipation | str) -> GradeBeamRules:
    return RULES[Dissipation(level)]
