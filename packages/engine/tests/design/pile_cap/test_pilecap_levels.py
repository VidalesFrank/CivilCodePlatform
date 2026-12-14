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


@pytest.mark.parametrize(("level", "tag"), [(DES, "C.21.12.4.2"), (DMO, "[EMPRESA]"), (DMI, "tracción calculada")])
def test_k3_anclaje_del_pilote_a_traccion(level, tag):
    # ldh(#6) = 0.24·420/√21·19.1 = 420.1 mm; disponible h − rec. sup = 800 − 50 = 750 ⇒ 1.785
    c = lv.pile_anchorage(level, bar("#6"), M21, 750.0, tension=True, hooked=True, type_name="P")
    assert c.demand == pytest.approx(420.1, rel=1e-3)
    assert c.value == pytest.approx(750 / 420.1, rel=1e-3)
    assert tag in c.clause


def test_k3_compresion_usa_ldc():
    # ldc(#6) = 21.996·19.1 = 420.1 mm (C.12.3.2)
    c = lv.pile_anchorage(DES, bar("#6"), M21, 750.0, tension=False, hooked=True, type_name="P")
    assert c.clause == "C.12.3.2"


def test_k4_vigas_de_amarre_por_nivel():
    assert "C.21.12.3" in lv.tie_beam_note(DES)
    assert "C.15.13" in lv.tie_beam_note(DMO) and "solo DES" in lv.tie_beam_note(DMO)
    assert "C.15.13" in lv.tie_beam_note(DMI)
