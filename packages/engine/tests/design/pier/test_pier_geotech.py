"""Pilas — capacidad geotécnica con cargas de servicio (Título H; caso P5 de §7)."""

import math

import pytest

from engine.design import Demand, DemandSet, DesignOptions
from engine.design.common import Materials
from engine.design.pier import MODULE, GeotechParams, PierGeometry, PierInput, PierReinforcement
from engine.design.pier.geotech import bell_diameter_required_m, geotech_checks

GP = GeotechParams(q_tip_static_kPa=600, f_shaft_kPa=40)


def test_p5_con_campana():
    # A = π·1.2²/4 = 1.130973 m²; Qp = 678.58; Qf = 40·π·0.8·15 = 1507.96; Q = 2186.54 ⇒ C/D = 2186.54/2500 = 0.8746
    g = PierGeometry(0.8, 15.0, bell_D_m=1.2)
    (c,), _ = geotech_checks(g, GP, [Demand("S", P=2500)], 0.895)
    assert c.id == "pier.geotech.static"
    assert c.capacity == pytest.approx(2186.54, rel=1e-5)
    assert c.value == pytest.approx(0.8746, rel=1e-4)
    assert not c.passes


def test_regresion_arco_sin_campana_usa_area_del_fuste():
    # ARCO: Dc = 0 ⇒ Q_punta = 0 ⇒ C/D = 0.6032. Norma/criterio: A = π·0.8²/4 = 0.502655 ⇒
    # Qp = 301.59; Q = 1809.56 ⇒ C/D = 0.7238
    g = PierGeometry(0.8, 15.0)
    (c,), _ = geotech_checks(g, GP, [Demand("S", P=2500)], 0.895)
    assert c.value == pytest.approx(0.7238, rel=1e-4)


def test_sismica_usa_capacidad_sismica_y_solo_combos_sismicos():
    # q_din = 900 ⇒ Qp = 900·0.502655 = 452.39; Q = 1960.35; Ps,din = 2000 ⇒ 0.9802
    gp = GeotechParams(600, 40, q_tip_seismic_kPa=900)
    g = PierGeometry(0.8, 15.0)
    cs, _ = geotech_checks(g, gp, [Demand("S", P=1000), Demand("E", P=2000, seismic=True)], 0.895)
    d = {c.id: c for c in cs}
    assert d["pier.geotech.seismic"].value == pytest.approx(1960.35 / 2000, rel=1e-4)
    assert d["pier.geotech.static"].value == pytest.approx(1809.56 / 1000, rel=1e-4)


def test_traccion_sin_friccion_declarada_no_cumple():
    g = PierGeometry(0.8, 15.0)
    cs, _ = geotech_checks(g, GP, [Demand("S", P=-300)], 0.895)
    (c,) = [c for c in cs if c.id == "pier.geotech.uplift"]
    assert c.value == 0.0 and not c.passes


def test_traccion_con_friccion_y_peso_propio():
    # Q_arr = 30·π·0.8·15 = 1130.97; W = 24·0.502655·15 = 180.96 ⇒ T = 1300 − 180.96 = 1119.04 ⇒ 1.0107
    gp = GeotechParams(600, 40, f_shaft_uplift_kPa=30, include_self_weight=True)
    g = PierGeometry(0.8, 15.0)
    cs, _ = geotech_checks(g, gp, [Demand("S", P=-1300)], 0.895)
    (c,) = [c for c in cs if c.id == "pier.geotech.uplift"]
    assert c.value == pytest.approx(1130.97 / 1119.04, rel=1e-4)


def test_campana_requerida():
    # 0.895·2500 − 1507.96 = 729.54 ⇒ Dc = √(4·729.54/(π·600)) = 1.2443 m
    g = PierGeometry(0.8, 15.0)
    assert bell_diameter_required_m(g, GP, 2500, False, 0.895) == pytest.approx(1.2443, rel=1e-3)


def test_faltan_combos_de_servicio_es_error():
    inp = PierInput(PierGeometry(0.8, 15.0), Materials(21), ("S",), ("U",), geotech=GP)
    with pytest.raises(ValueError, match="SERVICIO"):
        MODULE.check(inp, PierReinforcement(8, "#6", "#3", 75, 75), DemandSet((Demand("U", P=100),)), DesignOptions())


def test_faltan_combos_mayorados_es_error():
    inp = PierInput(PierGeometry(0.8, 15.0), Materials(21), ("S",), ("U",), geotech=GP)
    with pytest.raises(ValueError, match="MAYORADAS"):
        MODULE.check(inp, PierReinforcement(8, "#6", "#3", 75, 75), DemandSet((Demand("S", P=100),)), DesignOptions())


def test_combo_sin_clasificar_es_error():
    inp = PierInput(PierGeometry(0.8, 15.0), Materials(21), ("S",), ("U",), geotech=GP)
    ds = DemandSet((Demand("S", P=100), Demand("U", P=100), Demand("X", P=1)))
    with pytest.raises(ValueError, match="sin clasificar"):
        MODULE.check(inp, PierReinforcement(8, "#6", "#3", 75, 75), ds, DesignOptions())


def test_area_de_punta_campana():
    assert PierGeometry(0.8, 15, bell_D_m=1.2).tip_area_m2 == pytest.approx(math.pi * 1.44 / 4)
