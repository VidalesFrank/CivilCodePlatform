"""Pilas — design() y check() de extremo a extremo para DES, DMO y DMI."""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.pier import (
    MODULE,
    GeotechParams,
    PierGeometry,
    PierInput,
    PierReinforcement,
    TransverseKind,
)

M21 = Materials(21, 420)
DS = DemandSet((
    Demand("S1", P=1500, M2=50),
    Demand("S2", P=1800, seismic=True),
    Demand("U1", P=2500, M2=300, M3=300, V2=150, V3=100),
    Demand("U2", P=800, M2=900, V3=300, seismic=True),
))


def _inp(kind=TransverseKind.SPIRAL, **g):
    return PierInput(PierGeometry(1.0, 15.0, **g), M21, ("S1", "S2"), ("U1", "U2"),
                     geotech=GeotechParams(600, 40), transverse_kind=kind)


def test_registrado():
    assert get("pier") is MODULE


@pytest.mark.parametrize("lv", ["DES", "DMO", "DMI"])
@pytest.mark.parametrize("kind", [TransverseKind.SPIRAL, TransverseKind.HOOPS])
def test_design_cumple_en_los_tres_niveles(lv, kind):
    r = MODULE.design(_inp(kind), DS, DesignOptions(dissipation=Dissipation(lv)))
    assert r.status in ("ok", "warn"), [c.id for c in r.checks if not c.passes]
    reinf = r.reinforcement
    assert reinf.n_bars >= (6 if kind == TransverseKind.SPIRAL else 4)  # C.10.9.2 / Tabla C.15.11-1
    ids = {c.id for c in r.checks}
    assert {"pier.pm.horizontal", "pier.pm.radial", "pier.shear", "pier.geotech.static", "pier.long.length",
            "pier.conf.zone_length", "pier.conf.pitch_zone", "pier.fc_min"} <= ids
    # zona superior: DES max(5D = 5.0, 1.8) (C.21.12.4.4); DMO 1.20 m y DMI 0.60 m (Tabla C.15.11-1)
    assert reinf.conf_length_m == pytest.approx({"DES": 5.0, "DMO": 1.2, "DMI": 0.6}[lv])
    # s en la zona ≤ 75 mm (DES, DMO) / 100 mm (DMI); resto ≤ 16db
    assert reinf.pitch_conf_mm <= (100.0 if lv == "DMI" else 75.0)
    assert reinf.pitch_mm <= 16 * reinf.main.db_mm
    # longitud armada sin tracción ni z(M=0): Tabla, L = 15 ⇒ max(7.5, 6) = 7.5 (DES, DMO); max(5, 4) = 5 (DMI)
    assert reinf.long_length_m == pytest.approx(5.0 if lv == "DMI" else 7.5)
    # check() con lo propuesto reproduce el resultado
    again = MODULE.check(_inp(kind), reinf, DS, DesignOptions(dissipation=Dissipation(lv)))
    assert again.status == r.status


def test_des_con_aros_confina_mas_que_dmi():
    des = MODULE.design(_inp(TransverseKind.HOOPS), DS, DesignOptions(dissipation=Dissipation.DES)).reinforcement
    dmi = MODULE.design(_inp(TransverseKind.HOOPS), DS, DesignOptions(dissipation=Dissipation.DMI)).reinforcement
    rho = lambda r: r.pitch_conf_mm and (r.tie.area_mm2 / r.pitch_conf_mm)  # noqa: E731
    assert rho(des) > rho(dmi)


def test_mas_momento_mas_acero():
    small = MODULE.design(_inp(), DS, DesignOptions()).reinforcement
    big = DemandSet((*DS.demands[:2], Demand("U1", P=2500, M2=1500, M3=1500), Demand("U2", P=800, M2=2000)))
    large = MODULE.design(_inp(), big, DesignOptions()).reinforcement
    assert large.Ast_mm2 > small.Ast_mm2


def test_geotecnia_insuficiente_advierte_campana():
    ds = DemandSet((Demand("S1", P=4000), Demand("S2", P=100, seismic=True), *DS.demands[2:]))
    r = MODULE.design(_inp(), ds, DesignOptions())
    assert r.status == "fail"
    assert any("campana requerida" in w for w in r.warnings)


def test_check_detecta_refuerzo_insuficiente():
    r = MODULE.check(_inp(), PierReinforcement(6, "#5", "#3", 200, 300), DS, DesignOptions())
    bad = {c.id for c in r.checks if not c.passes}
    assert "pier.long.rho_min" in bad  # 6·199/785 398 = 0.15 % < 0.5 %
    assert "pier.conf.rho_s_zone" in bad
    assert r.status == "fail"


def test_traccion_mayorada_exige_longitud_total():
    g = dict(fixity_depth_m=3.0)
    ds = DemandSet((*DS.demands, Demand("U3", P=-400, M2=100)))
    inp = PierInput(PierGeometry(1.0, 15.0, **g), M21, ("S1", "S2"), ("U1", "U2", "U3"), geotech=GeotechParams(600, 40))
    r = MODULE.design(inp, ds, DesignOptions())
    assert r.reinforcement.long_length_m == pytest.approx(15.0)
    no_t = MODULE.design(PierInput(PierGeometry(1.0, 15.0, **g), M21, ("S1", "S2"), ("U1", "U2"),
                                   geotech=GeotechParams(600, 40)), DS, DesignOptions())
    assert no_t.reinforcement.long_length_m < 15.0


@pytest.mark.parametrize(("lv", "hinge", "zone"), [
    # DES sin rótula: la zona C.21.12.4.4 se mantiene (5.0 m) pero sin so/ρs del C.21.6.4
    ("DES", False, 5.0),
    # DMO con rótula (Nota de la Tabla C.15.11-1): zona max(5D, 1.8) = 5.0 m, so y ρs de C.21.3.5
    ("DMO", True, 5.0),
])
def test_design_con_rotula_declarada(lv, hinge, zone):
    inp = PierInput(PierGeometry(1.0, 15.0), M21, ("S1", "S2"), ("U1", "U2"), geotech=GeotechParams(600, 40),
                    transverse_kind=TransverseKind.HOOPS, head_plastic_hinge=hinge)
    r = MODULE.design(inp, DS, DesignOptions(dissipation=Dissipation(lv)))
    assert r.status in ("ok", "warn"), [c.id for c in r.checks if not c.passes]
    assert r.reinforcement.conf_length_m == pytest.approx(zone)
    ids = {c.id for c in r.checks}
    assert ("pier.conf.rho_s_zone" in ids) is hinge


def test_esfuerzos_axiales_citan_c15113():
    """C.15.11.3: S1 = 1500 kN ≤ 0.25·21·785 398/1000 = 4123.3 kN (C.15-2) ⇒ C/D = 2.749."""
    r = MODULE.check(_inp(), PierReinforcement(16, "#6", "#4", 75, 150), DS, DesignOptions())
    c = {c.id: c for c in r.checks}["pier.axial.service_gravity"]
    assert "C.15.11.3" in c.clause
    assert c.value == pytest.approx(0.25 * 21 * 785398.2 / 1000 / 1500, rel=1e-4)


@pytest.mark.parametrize(("lv", "zone", "trace_exencion", "aviso"), [
    # DES exento (C.21.12.4.6): sin zona max(5D, 1.8) = 5.0 m ni rótula por defecto ⇒ Tabla 1.20 m
    ("DES", 1.2, True, False),
    # DMO/DMI: C.21.12 no rige ⇒ misma zona de la Tabla y un aviso de que la exención no cambia nada
    ("DMO", 1.2, False, True),
    ("DMI", 0.6, False, True),
])
def test_design_con_exencion_c211246(lv, zone, trace_exencion, aviso):
    inp = PierInput(PierGeometry(1.0, 15.0), M21, ("S1", "S2"), ("U1", "U2"), geotech=GeotechParams(600, 40),
                    transverse_kind=TransverseKind.HOOPS, light_building_exemption=True)
    r = MODULE.design(inp, DS, DesignOptions(dissipation=Dissipation(lv)))
    assert r.status in ("ok", "warn"), [c.id for c in r.checks if not c.passes]
    assert r.reinforcement.conf_length_m == pytest.approx(zone)
    assert any(t.clause == "C.21.12.4.6" for t in r.trace) is trace_exencion
    assert any("C.21.12.4.6" in w for w in r.warnings) is aviso
    assert "pier.conf.rho_s_zone" not in {c.id for c in r.checks}
