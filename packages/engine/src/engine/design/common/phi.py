"""Factores de reducción de resistencia φ — NSR-10 C.9.3."""

from __future__ import annotations

PHI_TENSION_CONTROLLED = 0.90  # C.9.3.2.1
PHI_COMPRESSION_TIED = 0.65  # C.9.3.2.2(b)
PHI_COMPRESSION_SPIRAL = 0.75  # C.9.3.2.2(a)
PHI_SHEAR = 0.75  # C.9.3.2.3
PHI_SHEAR_SEISMIC = 0.60  # C.9.3.4(a)
PHI_JOINT_SHEAR = 0.85  # C.9.3.4(c)
PHI_BEARING = 0.65  # C.9.3.2.4
PHI_STRUT_TIE = 0.75  # C.9.3.2.6
PHI_PLAIN_CONCRETE = 0.60  # C.9.3.5

EPS_T_TENSION_CONTROLLED = 0.005  # C.10.3.4


def phi_flexure_axial(eps_t: float, eps_y: float, *, spiral: bool = False) -> float:
    """C.9.3.2.2: φ en función de la deformación neta de tracción εt (tracción positiva).

    εt ≤ εy → compresión controlada; εt ≥ 0.005 → tracción controlada; lineal entre ambos.
    """
    phi_c = PHI_COMPRESSION_SPIRAL if spiral else PHI_COMPRESSION_TIED
    if eps_t <= eps_y:
        return phi_c
    if eps_t >= EPS_T_TENSION_CONTROLLED:
        return PHI_TENSION_CONTROLLED
    return phi_c + (PHI_TENSION_CONTROLLED - phi_c) * (eps_t - eps_y) / (
        EPS_T_TENSION_CONTROLLED - eps_y
    )


def phi_shear(*, seismic_shear_controlled: bool = False) -> float:
    """C.9.3.4(a): 0.60 cuando la resistencia nominal a cortante es menor que el
    cortante correspondiente al desarrollo de la resistencia nominal a flexión
    (muros, columnas y diafragmas en estructuras con capacidad sísmica)."""
    return PHI_SHEAR_SEISMIC if seismic_shear_controlled else PHI_SHEAR
