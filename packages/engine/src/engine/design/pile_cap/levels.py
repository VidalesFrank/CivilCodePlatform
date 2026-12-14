"""Requisitos del dado que dependen del nivel de disipación — matriz §12 de 04_pilas_pilotes.md.

Una rama explícita por nivel (DES / DMO / DMI) en cada fila que varía. Las filas que NO varían
(puntal-tensor, punzonamiento, cortante, flexión, ρmin, altura mínima) se implementan una sola
vez en structural.py. El confinamiento de los pilotes (P3–P6) sale de `engine.design.pier.levels`.

K1 anclaje de las barras de la columna en el dado
K2 refuerzo superior con levantamiento
K3 anclaje de las barras del pilote en el dado (ld a tracción en los tres niveles, C.15.11.2)
K4 vigas de amarre entre dados (otro módulo: se reporta la fuerza de A.3.6.4.2)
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
    """C.15.11.2: en los TRES niveles el refuerzo del pilote se ancla en el dado con la longitud de
    desarrollo a TRACCIÓN de C.12 (ldh con gancho, ld recto), sin reducción por refuerzo en exceso,
    haya o no tracción calculada (antes: ldc a compresión, sin base en el texto). Con tracción el
    nivel agrega su cláusula: DES C.21.12.4.2 (transferir la tracción al elemento soportado);
    DMO y DMI C.15.11.3(c)."""
    lv = _lv(level)
    c = ldh(pile_bar, mat) if hooked else ld_simplified(pile_bar, mat)
    base = "C.15.11.2, C.12.5" if hooked else "C.15.11.2, C.12.2"
    if not tension:
        clause = base
    elif lv == Dissipation.DES:
        clause = f"{base}, C.21.12.4.2"
    elif lv == Dissipation.DMO:
        clause = f"{base}, C.15.11.3(c)"
    else:
        clause = f"{base}, C.15.11.3(c)"
    state = "con tracción" if tension else "sin tracción calculada"
    desc = f"Anclaje del refuerzo del pilote {type_name} en el dado: ld a tracción ({lv}, {state})"
    return min_check(f"cap.pile_anchorage[{type_name}]", clause, desc, avail_mm, c.value, unit="mm",
                     equation=f"Disponible = h − rec. sup = {avail_mm:.0f} mm ≥ {c.equation} = {c.value:.0f} mm "
                              "(sin reducción por refuerzo en exceso)")


# --------------------------------------------------------------------------- K4


def tie_force_kN(Aa: float | None, Pu_max_kN: float) -> float | None:
    """A.3.6.4.2 (vía C.15.13.1(a)), los tres niveles: F ≥ 0.25·Aa·P del elemento más cargado."""
    return None if Aa is None else 0.25 * Aa * Pu_max_kN


def tie_beam_note(level: Dissipation | str, Aa: float | None = None, Pu_max_kN: float | None = None) -> str:
    lv = _lv(level)
    F = tie_force_kN(Aa, Pu_max_kN) if Pu_max_kN is not None else None
    force = ("fuerza axial ≥ 0.25·Aa·Pu (A.3.6.4.2, tracción o compresión; Pu del elemento más cargado entre los "
             "que amarra)")
    if F is not None:
        force += f": con este dado 0.25·{Aa:.2f}·{Pu_max_kN:.0f} = {F:.1f} kN"
    if lv == Dissipation.DES:
        return (f"DES: dados amarrados con vigas de amarre (C.15.13, C.21.12.3: refuerzo continuo, b ≥ luz/20 ≤ "
                f"450 mm, estribos cerrados ≤ min(b/2, 300)); {force} — módulo grade_beam")
    if lv == Dissipation.DMO:
        return f"DMO: vigas de amarre según C.15.13 (C.21.12.3 rige solo DES); {force} — módulo grade_beam"
    return f"DMI: vigas de amarre según C.15.13; {force} — módulo grade_beam"
