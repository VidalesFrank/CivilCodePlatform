"""Requisitos del dado que dependen del nivel de disipación — matriz §12 de 04_pilas_pilotes.md.

Una rama explícita por nivel (DES / DMO / DMI) en cada fila que varía. Las filas que NO varían
(puntal-tensor, punzonamiento, cortante, flexión, ρmin, altura mínima) se implementan una sola
vez en structural.py. El confinamiento de los pilotes (P3–P6) sale de `engine.design.pier.levels`.

K1 anclaje de las barras de la columna en el dado
K2 refuerzo superior con levantamiento
K3 anclaje de las barras del pilote en el dado (tracción)
K4 vigas de amarre entre dados (otro módulo: solo se reporta)
"""

from __future__ import annotations

from ..common.checks import min_check
from ..common.development import ld_simplified, ldc, ldh
from ..common.flexure import rho_temperature
from ..common.materials import Materials
from ..common.rebar import Bar
from ..types import Check, Dissipation


def _lv(level: Dissipation | str) -> Dissipation:
    return Dissipation(level)


# --------------------------------------------------------------------------- K1


def column_anchorage(level: Dissipation | str, col_bar: Bar | None, mat: Materials, avail_mm: float,
                     column_tension: bool) -> tuple[list[Check], list[str]]:
    lv = _lv(level)
    if col_bar is None:
        if lv in (Dissipation.DES, Dissipation.DMO):
            return [], [f"{lv}: barra de la columna no informada; no se verificó su anclaje en el dado (C.21.12.2.1)"]
        return [], []
    if lv == Dissipation.DES:
        c = ldh(col_bar, mat, side_cover_ok=True)
        clause, desc = "C.21.12.2.1, C.12.5", "DES: barras de columna desarrolladas a tracción en el dado (gancho 90°)"
    elif lv == Dissipation.DMO:
        c = ldh(col_bar, mat, side_cover_ok=True)
        clause = "[EMPRESA] criterio de C.21.12.2.1 (rige solo DES, C.21.12.1.1), C.12.5"
        desc = "DMO: barras de columna desarrolladas a tracción en el dado (criterio conservador)"
    else:
        if column_tension:
            c = ldh(col_bar, mat, side_cover_ok=True)
            clause, desc = "C.15.8.1.2(b), C.12.5", "DMI: barras de columna a tracción por levantamiento"
        else:
            c = ldc(col_bar, mat)
            clause, desc = "C.15.8.2, C.12.3.2", "DMI: barras de columna desarrolladas a compresión en el dado"
    return [min_check("cap.column_anchorage", clause, desc, avail_mm, c.value, unit="mm",
                      equation=f"Disponible = h − rec. inf − db,x − db,y = {avail_mm:.0f} mm ≥ {c.equation} = "
                               f"{c.value:.0f} mm")], []


# --------------------------------------------------------------------------- K2


def top_steel_min(level: Dissipation | str, uplift: bool, b_mm: float, h_mm: float, As_top: float, fy: float,
                  direction: str) -> list[Check]:
    lv = _lv(level)
    if not uplift:
        return []
    if lv == Dissipation.DES:
        req = rho_temperature(fy) * b_mm * h_mm
        return [min_check(f"cap.top_min_{direction}", "C.21.12.2.4, C.10.5.4",
                          f"DES: refuerzo superior mínimo con levantamiento ({direction})", As_top, req, unit="mm²",
                          equation=f"As,sup ≥ ρt·b·h = {rho_temperature(fy):.4f}·{b_mm:.0f}·{h_mm:.0f} = {req:.0f} mm²")]
    if lv == Dissipation.DMO:
        return []  # solo la flexión calculada (C.15.4.1); C.21.12.2.4 rige solo DES (C.21.12.1.1)
    return []  # DMI: solo la flexión calculada


# --------------------------------------------------------------------------- K3


def pile_anchorage(level: Dissipation | str, pile_bar: Bar, mat: Materials, avail_mm: float, tension: bool,
                   hooked: bool, type_name: str) -> Check:
    lv = _lv(level)
    if tension:
        c = ldh(pile_bar, mat) if hooked else ld_simplified(pile_bar, mat)
        if lv == Dissipation.DES:
            clause = "C.21.12.4.2, C.12.5/C.12.2"
        elif lv == Dissipation.DMO:
            clause = "[EMPRESA] criterio de C.21.12.4.2 (rige solo DES, C.21.12.1.1), C.12.5/C.12.2"
        else:
            clause = "C.12.5/C.12.2 (tracción calculada)"
        desc = f"Anclaje a tracción del refuerzo del pilote {type_name} en el dado ({lv})"
    else:
        c = ldc(pile_bar, mat)
        clause = "C.12.3.2"
        desc = f"Anclaje a compresión del refuerzo del pilote {type_name} en el dado"
    return min_check(f"cap.pile_anchorage[{type_name}]", clause, desc, avail_mm, c.value, unit="mm",
                     equation=f"Disponible = h − rec. sup = {avail_mm:.0f} mm ≥ {c.equation} = {c.value:.0f} mm")


# --------------------------------------------------------------------------- K4


def tie_beam_note(level: Dissipation | str) -> str:
    lv = _lv(level)
    if lv == Dissipation.DES:
        return "DES: los dados deben amarrarse con vigas de cimentación en dos direcciones (C.21.12.3) — módulo grade_beam"
    if lv == Dissipation.DMO:
        return ("DMO: vigas de amarre entre dados según C.15.13 (C.21.12.3 rige solo DES; fuerza por A.3.6.4.2, "
                "pendiente: Título A) — módulo grade_beam")
    return ("DMI: vigas de amarre según C.15.13 (C.15.13.3.1 contempla DMI; exigencia según A.3.6.4.2, "
            "pendiente: Título A) — módulo grade_beam")
