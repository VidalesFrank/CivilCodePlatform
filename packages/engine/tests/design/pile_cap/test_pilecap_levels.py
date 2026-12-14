"""Dados — requisitos por nivel de disipación (matriz §12 de 04_pilas_pilotes.md, filas K1–K4)."""

import pytest

from engine.design import Dissipation
from engine.design.common import Materials, bar
from engine.design.pile_cap import levels as lv

DES, DMO, DMI = Dissipation.DES, Dissipation.DMO, Dissipation.DMI
M21 = Materials(21, 420)
AVAIL = 800 - 75 - 19.1 - 19.1  # h − rec − db,x − db,y = 686.8 mm


@pytest.mark.parametrize(("level", "need", "clause"), [
    # ldh(#7) = 0.24·420/√21·22.2·0.7 = 341.8 mm (gancho, C.21.12.2.1)
    (DES, 341.8, "C.21.12.2.1"),
    (DMO, 341.8, "[EMPRESA]"),  # C.21.12 rige solo DES (C.21.12.1.1): criterio conservador rotulado
    # DMI sin tracción: ldc = max(0.24·420/√21, 0.043·420)·22.2 = 21.996·22.2 = 488.3 mm
    (DMI, 488.3, "C.15.8.2"),
])
def test_k1_anclaje_de_la_columna(level, need, clause):
    (c,), _ = lv.column_anchorage(level, bar("#7"), M21, AVAIL, column_tension=False)
    assert c.demand == pytest.approx(need, rel=1e-3)
    assert clause in c.clause


def test_k1_sin_barra_de_columna_advierte_en_des_y_dmo():
    for level, warns in ((DES, True), (DMO, True), (DMI, False)):
        cs, w = lv.column_anchorage(level, None, M21, AVAIL, False)
        assert cs == [] and bool(w) is warns


def test_k2_refuerzo_superior_con_levantamiento():
    # DES: As,sup ≥ 0.0018·2600·800 = 3744 mm² (C.21.12.2.4); DMO y DMI: solo la flexión calculada
    (c,) = lv.top_steel_min(DES, True, 2600, 800, 0.0, 420, "x")
    assert c.demand == pytest.approx(3744.0) and not c.passes
    assert lv.top_steel_min(DMO, True, 2600, 800, 0.0, 420, "x") == []
    assert lv.top_steel_min(DMI, True, 2600, 800, 0.0, 420, "x") == []
    assert lv.top_steel_min(DES, False, 2600, 800, 0.0, 420, "x") == []


@pytest.mark.parametrize(("level", "tag"), [(DES, "C.21.12.4.2"), (DMO, "C.15.11.3(c)"), (DMI, "C.15.11.3(c)")])
def test_k3_anclaje_del_pilote_con_traccion(level, tag):
    """ldh(#6) = 0.24·420/√21·19.1 = 420.1 mm; disponible h − rec. sup = 800 − 50 = 750 ⇒ 1.785.
    C.15.11.2 en los tres niveles; con tracción DES agrega C.21.12.4.2 y DMO/DMI C.15.11.3(c)
    (antes DMO se rotulaba [EMPRESA])."""
    c = lv.pile_anchorage(level, bar("#6"), M21, 750.0, tension=True, hooked=True, type_name="P")
    assert c.demand == pytest.approx(420.1, rel=1e-3)
    assert c.value == pytest.approx(750 / 420.1, rel=1e-3)
    assert "C.15.11.2" in c.clause and tag in c.clause


@pytest.mark.parametrize("level", [DES, DMO, DMI])
def test_k3_sin_traccion_tambien_exige_ld_a_traccion(level):
    """C.15.11.2: ld a TRACCIÓN aunque no haya tracción calculada (antes ldc, C.12.3.2).
    Recta #6, f'c 21 (C.12.2.2): ld = fy·ψt·ψe/(2.1·λ·√f'c)·db = 420/(2.1·4.583)·19.1 = 833.6 mm
    (ldc = 21.996·19.1 = 420.1 mm) ⇒ con 750 mm disponibles no cumple."""
    c = lv.pile_anchorage(level, bar("#6"), M21, 750.0, tension=False, hooked=False, type_name="P")
    assert c.demand == pytest.approx(833.6, rel=1e-3)
    assert not c.passes
    assert c.clause == "C.15.11.2, C.12.2"


@pytest.mark.parametrize("level", [DES, DMO, DMI])
def test_k4_fuerza_de_vigas_de_amarre_a3642(level):
    """C.15.13.1(a) → A.3.6.4.2 en los tres niveles: F = 0.25·Aa·Pu = 0.25·0.25·4200 = 262.5 kN."""
    assert lv.tie_force_kN(0.25, 4200.0) == pytest.approx(262.5)
    assert lv.tie_force_kN(None, 4200.0) is None
    note = lv.tie_beam_note(level, 0.25, 4200.0)
    assert "A.3.6.4.2" in note and "262.5 kN" in note and "C.15.13" in note
    assert ("C.21.12.3" in note) is (level != DMI)  # DES la exige; DMO la descarta (rige solo DES)
    assert ("solo DES" in note) is (level == DMO)
