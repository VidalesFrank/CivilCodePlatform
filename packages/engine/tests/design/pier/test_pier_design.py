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
    assert reinf.n_bars >= 6
    ids = {c.id for c in r.checks}
    assert {"pier.pm.horizontal", "pier.pm.radial", "pier.shear", "pier.geotech.static", "pier.long.length"} <= ids
    if lv == "DMI":
        assert reinf.conf_length_m is None
        assert "pier.conf.zone_length" not in ids
    else:
        assert reinf.conf_length_m == pytest.approx(5.0)  # max(5D, 1.8 m)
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
