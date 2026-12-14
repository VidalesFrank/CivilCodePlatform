"""Requisitos de nervios / losas nervadas que dependen del nivel de disipación (regla 6).

Matriz (ver 05_nervios_losas_escaleras.md, "Matriz de requisitos por nivel de disipación"):

| fila | requisito                                   | DES                         | DMO            | DMI            |
|------|---------------------------------------------|-----------------------------|----------------|----------------|
| JN1  | espesor de loseta como diafragma            | ≥ 50 mm (C.21.11.6)         | solo C.8.13    | solo C.8.13    |
| JN2  | refuerzo de loseta como diafragma           | ρ ≥ C.7.12 c/dir., s ≤ 450 (C.21.11.7.1) | solo C.8.13.6.2 | solo C.8.13.6.2 |
| JN3  | nervio que llega a columnas (fuera del SRFS)| C.21.13: demanda sísmica obligatoria; ≥ 2 barras continuas arriba y abajo (C.21.13.3 → C.21.5.2.1); estribos s ≤ d/2 en toda la luz | aviso: si hace parte del pórtico usar módulo `beam` (C.21.3) | sin requisito adicional |
| —    | flexión, cortante (1.1Vc), h_min, deflexión, C.8.13 geométrico | no varían (C.8.13, C.9.5, C.10, C.11) | igual | igual |

Una rama explícita por nivel; prohibido el atajo "DES o no-DES".
"""

from __future__ import annotations

from ..common.checks import min_check, ratio_check
from ..common.flexure import rho_temperature
from ..slab.strips import BarSpacing
from ..types import Check, Dissipation
from .inputs import RibBars, RibSection

DIAPHRAGM_MIN_MM = 50.0  # C.21.11.6
DIAPHRAGM_S_MAX_MM = 450.0  # C.21.11.7.1


def diaphragm_checks(level: Dissipation, sec: RibSection, fy: float, topping: BarSpacing | None) -> tuple[list[Check], list[str]]:
    """JN1 + JN2."""
    lv = Dissipation(level)
    if lv == Dissipation.DES:
        tf = sec.tf_m * 1e3
        out = [min_check("joist.des.diaphragm.thickness", "C.21.11.6",
                         "Loseta como diafragma estructural (DES)", tf, DIAPHRAGM_MIN_MM, unit="mm",
                         equation=f"tf = {tf:.0f} ≥ 50 mm")]
        req = rho_temperature(fy) * 1000.0 * tf
        prov = topping.area_per_m if topping else 0.0
        out.append(min_check("joist.des.diaphragm.reinf", "C.21.11.7.1",
                             "Cuantía mínima del diafragma (C.7.12) en cada dirección (DES)", prov, req,
                             unit="mm²/m", equation=f"{prov:.0f} ≥ {req:.0f} mm²/m"))
        if topping:
            out.append(ratio_check("joist.des.diaphragm.s_max", "C.21.11.7.1",
                                   "Separación del refuerzo del diafragma ≤ 450 mm (DES)",
                                   topping.s_mm / DIAPHRAGM_S_MAX_MM, 1.0,
                                   equation=f"s = {topping.s_mm:.0f} ≤ 450 mm"))
        return out, []
    if lv == Dissipation.DMO:
        return [], []  # C.21.11 no aplica a DMO: rigen C.8.13.6 y C.7.12 (ya verificados)
    if lv == Dissipation.DMI:
        return [], []  # C.21.11 no aplica a DMI: rigen C.8.13.6 y C.7.12 (ya verificados)
    raise ValueError(f"Nivel de disipación desconocido: {level}")  # pragma: no cover


def columns_rule(level: Dissipation, frames_into_columns: bool, has_seismic_demand: bool) -> list[str]:
    """JN3 (parte de datos): DES exige demanda sísmica de compatibilidad (C.21.13.1)."""
    lv = Dissipation(level)
    if not frames_into_columns:
        return []
    if lv == Dissipation.DES:
        if not has_seismic_demand:
            raise ValueError(
                "C.21.13 (DES): el nervio llega a columnas; se requieren demandas sísmicas "
                "(Demand.seismic=True) que incluyan los efectos del desplazamiento de diseño δu")
        return []
    if lv == Dissipation.DMO:
        return ["DMO: el nervio llega a columnas; si hace parte del sistema de resistencia sísmica "
                "debe diseñarse como viga de pórtico C.21.3 (módulo beam)"]
    if lv == Dissipation.DMI:
        return []
    raise ValueError(f"Nivel de disipación desconocido: {level}")  # pragma: no cover


def min_bars_continuous(level: Dissipation, frames_into_columns: bool) -> int:
    """JN3: barras continuas mínimas arriba y abajo (C.21.13.3 → C.21.5.2.1 en DES)."""
    lv = Dissipation(level)
    if lv == Dissipation.DES and frames_into_columns:
        return 2
    if lv in (Dissipation.DES, Dissipation.DMO, Dissipation.DMI):
        return 0
    raise ValueError(f"Nivel de disipación desconocido: {level}")  # pragma: no cover


def columns_checks(level: Dissipation, frames_into_columns: bool, rib: RibBars, d_mm: float) -> list[Check]:
    """JN3 (verificación con refuerzo): solo DES con nervio que llega a columnas."""
    lv = Dissipation(level)
    if not (lv == Dissipation.DES and frames_into_columns):
        return []
    out = [
        min_check("joist.des.c21_13.top", "C.21.13.3.1, C.21.5.2.1",
                  "Barras superiores continuas (DES, nervio a columnas)", rib.top_continuous, 2,
                  equation=f"{rib.top_continuous} ≥ 2"),
        min_check("joist.des.c21_13.bottom", "C.21.13.3.1, C.21.5.2.1",
                  "Barras inferiores continuas (DES, nervio a columnas)", rib.n_bottom_continuous, 2,
                  equation=f"{rib.n_bottom_continuous} ≥ 2"),
    ]
    for tag, st in (("i", rib.stirrups_i), ("j", rib.stirrups_j)):
        s = st.s_m * 1e3 if st else float("inf")
        out.append(ratio_check(f"joist.des.c21_13.stirrups.{tag}", "C.21.13.3.1",
                               "Estribos a s ≤ d/2 en toda la luz (DES, nervio a columnas)",
                               s / (d_mm / 2.0), 1.0, equation=f"s = {s:.0f} ≤ d/2 = {d_mm / 2:.0f} mm"))
    return out
