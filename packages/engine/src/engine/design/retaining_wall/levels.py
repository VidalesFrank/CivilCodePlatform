"""Matriz de requisitos por nivel de disipación — muro de contención en voladizo.

Versión ejecutable de la tabla §3.3.10 de docs/engineering/methodology/06_cimentaciones.md.
Un muro de contención en voladizo NO hace parte del sistema de resistencia sísmica de la
edificación (A.3, C.21.1.1): la acción sísmica entra por kh/kv (H.6, pseudo-estático, sin
dividir por R) y no por la capacidad de disipación. Por eso cada fila declara explícitamente el
requisito en cada nivel aunque coincida (regla 6: nada de atajos implícitos). Un muro que soporta
la edificación (sótano) queda fuera de alcance y es error en la entrada.

R1 caso sísmico obligatorio       R2 FS de estabilidad          R3 combinaciones de diseño
R4 φ de cortante                  R5 refuerzo mínimo            R6 anclaje del vástago en la base
R7 traslapo de las barras del vástago                           R8 alcance (muro de sótano)
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import Dissipation


@dataclass(frozen=True)
class WallRules:
    level: Dissipation
    seismic_case: str  # R1
    stability: str  # R2
    combos: str  # R3
    phi_shear: float  # R4
    phi_shear_clause: str
    min_steel: str  # R5
    stem_anchorage: str  # R6
    stem_lap: str  # R7
    scope: str  # R8


_COMMON = dict(
    stability="Tabla H.6.9-1 (H.6.9): FS volcamiento 3.0/2.0, deslizamiento 1.6/1.05, e ≤ B/6 / B/4 "
              "— comparación exacta",
    combos=("B.2.4.2: B.2.4-2 (1.6H), B.2.4-5 (+1.6H por defecto [EMPRESA] rw_b245_gamma_H; NSR-10 literal sin H) y B.2.4-7 (1.6H, B.2.4.2.5); "
            "E = ΔPae + inercias con kh (no se divide por R)"),
    phi_shear=0.75,
    phi_shear_clause="C.9.3.2.3 (C.9.3.4(a) aplica a muros del sistema sísmico, no a este muro)",
    min_steel="Vástago C.14.3 (0.0012/0.0015 vertical, 0.0020/0.0025 horizontal); base C.10.5.4 / C.7.12.2.1",
    stem_anchorage="Gancho estándar 90° (C.12.5) apoyado sobre la parrilla inferior, orientado hacia el talón",
    stem_lap="Traslapo a tracción clase B (C.12.15.1) si las barras se empalman con dovelas en la base",
    scope="Muro en voladizo independiente; muros de sótano / que soportan la edificación ⇒ otro módulo",
)

DES = WallRules(level=Dissipation.DES,
                seismic_case="Obligatorio (H.6; kh del estudio, amenaza alta)", **_COMMON)  # type: ignore[arg-type]
DMO = WallRules(level=Dissipation.DMO,
                seismic_case="Obligatorio (H.6; kh del estudio, amenaza intermedia)", **_COMMON)  # type: ignore[arg-type]
DMI = WallRules(level=Dissipation.DMI,
                seismic_case="Obligatorio (H.6.8: empujes sísmicos en todas las zonas de amenaza, kh según H.5.2.5); kh = 0 solo como "
                             "decisión explícita del ingeniero", **_COMMON)  # type: ignore[arg-type]

RULES: dict[Dissipation, WallRules] = {Dissipation.DES: DES, Dissipation.DMO: DMO, Dissipation.DMI: DMI}


def rules_for(level: Dissipation | str) -> WallRules:
    return RULES[Dissipation(level)]
