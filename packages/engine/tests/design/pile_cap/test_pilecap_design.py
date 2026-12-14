"""Dados — design() y check() de extremo a extremo para DES, DMO y DMI."""

from dataclasses import replace

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.pile_cap import (
    MODULE,
    BarLayer,
    CapGeometry,
    CapReinforcement,
    PileCapInput,
    PileSlot,
    PileType,
)

M28 = Materials(28, 420)
# espiral #4 @ 45 mm: ρs = 4·129/(450·45) = 0.0255 ≥ C.10-5 = 0.45·(600²/450² − 1)·28/420 = 0.0233
PT = PileType("P60", 0.6, 1500, 400, Qlat_allow_kN=80, n_bars=8, bar="#6", transverse_bar="#4",
              pitch_conf_mm=45, pitch_mm=45, fixity_depth_m=4.0)
SQ4 = tuple(PileSlot(x, y, "P60") for x in (-0.9, 0.9) for y in (-0.9, 0.9))
DS = DemandSet((
    Demand("S1", P=3000, M2=100),
    Demand("S2", P=2500, M3=400, V2=80, seismic=True),
    Demand("U1", P=4200, M2=150),
    Demand("U2", P=3200, M3=900, V2=150, seismic=True),
    Demand("U3", P=1500, M2=-900, V3=150, seismic=True),
))


def _inp(piles=SQ4, B=2.8, col=0.6, **kw):
    return PileCapInput(CapGeometry.rectangle(B, B, 0.8, col), M28, piles, (PT,), ("S1", "S2"), ("U1", "U2", "U3"),
                        column_bar="#7", Df_m=1.5, **kw)


def test_registrado():
    assert get("pile_cap") is MODULE


@pytest.mark.parametrize("lv", ["DES", "DMO", "DMI"])
def test_design_cumple_en_los_tres_niveles(lv):
    opts = DesignOptions(dissipation=Dissipation(lv))
    r = MODULE.design(_inp(), DS, opts)
    assert r.status in ("ok", "warn"), [(c.id, round(c.value, 3)) for c in r.checks if not c.passes]
    d = r.reinforcement
    assert 0.4 <= d.thickness_m <= 1.5
    assert d.d_x_mm >= 300  # C.15.7
    ids = {c.id for c in r.checks}
    for need in ("cap.punching.column", "cap.punching.pile", "cap.shear.one_way_x", "cap.stm.strut",
                 "cap.stm.node_column", "cap.stm.anchorage_x", "cap.rho_min_x", "cap.column_anchorage",
                 "pile[P60].pm.horizontal", "pile.geotech.lateral[P60]"):
        assert need in ids, need
    assert sum(1 for i in ids if i.startswith("cap.stm.tie[")) == 4
    # el check() del refuerzo propuesto da el mismo veredicto
    inp_h = replace(_inp(), geometry=_inp().geometry.with_thickness(d.thickness_m))
    again = MODULE.check(inp_h, d.reinforcement, DS, opts)
    assert again.status == r.status
    # Tabla C.15.11-1: zona superior en los tres niveles; esfuerzos axiales C.15.11.3 por tipo de pilote
    assert {"pile[P60].conf.zone_length", "pile[P60].axial.service_gravity", "pile[P60].fc_min"} <= ids


def test_mas_carga_mas_espesor():
    light = MODULE.design(_inp(), DS, DesignOptions()).reinforcement.thickness_m
    heavy_ds = DemandSet((*DS.demands[:2], Demand("U1", P=5600), *DS.demands[3:]))
    heavy = MODULE.design(_inp(), heavy_ds, DesignOptions()).reinforcement.thickness_m
    assert heavy >= light


def test_levantamiento_en_des_pone_parrilla_superior():
    ds = DemandSet((*DS.demands, Demand("U4", P=-300, M2=200, seismic=True)))
    inp = PileCapInput(CapGeometry.rectangle(2.8, 2.8, 0.8, 0.6), M28, SQ4, (PT,), ("S1", "S2"),
                       ("U1", "U2", "U3", "U4"), column_bar="#7", Df_m=1.5)
    # P = −300 ⇒ todos los pilotes a tracción ⇒ flexión negativa en todos los niveles; DES además exige
    # As,sup ≥ 0.0018·b·h (C.21.12.2.4) ⇒ más acero superior que DMI
    rd = MODULE.design(inp, ds, DesignOptions(dissipation=Dissipation.DES))
    rm = MODULE.design(inp, ds, DesignOptions(dissipation=Dissipation.DMI))
    des, dmi = rd.reinforcement.reinforcement, rm.reinforcement.reinforcement
    assert des.top_x is not None and dmi.top_x is not None
    assert des.top_x.area_mm2 > dmi.top_x.area_mm2
    assert any(c.id == "cap.top_min_x" for c in rd.checks)
    assert not any(c.id == "cap.top_min_x" for c in rm.checks)


def test_tres_pilotes_disposicion_no_reticular():
    piles = (PileSlot(-0.9, -0.52, "P60"), PileSlot(0.9, -0.52, "P60"), PileSlot(0.0, 1.04, "P60"))
    poly = ((-1.6, -1.1), (1.6, -1.1), (0.0, 1.9))
    inp = PileCapInput(CapGeometry(poly, 0.8, 0.5, 0.5), M28, piles, (PT,), ("S1",), ("U1",), column_bar="#7")
    ds = DemandSet((Demand("S1", P=2400), Demand("U1", P=3300)))
    r = MODULE.design(inp, ds, DesignOptions())
    assert any("no reticular" in w for w in r.warnings)
    assert any(c.id == "cap.stm.strut" for c in r.checks)


def test_check_detecta_tensor_insuficiente():
    inp = _inp()
    r = MODULE.check(inp, CapReinforcement(BarLayer("#5", 10), BarLayer("#5", 10)), DS, DesignOptions())
    assert any(c.id.startswith("cap.stm.tie[") and not c.passes for c in r.checks)
    assert r.status == "fail"


def test_errores_por_demandas_faltantes():
    with pytest.raises(ValueError, match="SERVICIO"):
        MODULE.design(_inp(), DemandSet((Demand("U1", P=100),)), DesignOptions())
    with pytest.raises(ValueError, match="MAYORADAS"):
        MODULE.design(_inp(), DemandSet((Demand("S1", P=100),)), DesignOptions())


@pytest.mark.parametrize("lv", ["DES", "DMO", "DMI"])
def test_fuerza_de_amarre_reportada_con_aa(lv):
    """A.3.6.4.2: F = 0.25·Aa·Pu,máx = 0.25·0.20·4200 = 210.0 kN (Pu,máx de U1)."""
    r = MODULE.design(_inp(Aa=0.20), DS, DesignOptions(dissipation=Dissipation(lv)))
    step = next(t for t in r.trace if t.title == "Vigas de amarre")
    assert "A.3.6.4.2" in step.clause and "210.0 kN" in step.result
