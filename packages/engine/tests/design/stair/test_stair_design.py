"""Escaleras — check()/design() y requisitos por nivel de disipación."""

import math

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, ElementType, get
from engine.design.common import Materials
from engine.design.slab.serviceability import GrossSection, icr_mm4, ie_branson, mcr_kNm
from engine.design.stair import BarSpacing, StairGeometry, StairInput, StairLoads, StairReinforcement
from engine.design.stair.designer import analyze, deflections, mu_pos

M21 = Materials(21, 420)
REL = 1e-3
DMO = DesignOptions(dissipation=Dissipation.DMO)
DMI = DesignOptions(dissipation=Dissipation.DMI)
DES = DesignOptions(dissipation=Dissipation.DES)

E1 = StairInput(M21, StairGeometry(0.28, 0.175, flight_m=2.8, landing_top_m=1.2, h_m=0.15),
                StairLoads(1.5, 3.0))
R_E1 = StairReinforcement(bottom=BarSpacing("#4", 190), transverse=BarSpacing("#3", 250))


def module():
    m = get("stair")
    assert m.element_type == ElementType.STAIR and m.code == "NSR-10"
    return m


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def test_check_e1_flexion_cortante_temperatura():
    res = module().check(E1, R_E1, None, DMO)
    # #4 @ 190: As = 129·1000/190 = 678.9 mm²; d = 150 − 20 − 12.7/2 = 123.65 mm
    # a = 678.9·420/(0.85·21·1000) = 15.98 mm; φMn = 0.9·678.9·420·(123.65 − 7.99)/1e6 = 29.68
    # Mu = 29.108 ⇒ C/D = 1.020
    assert by_id(res, "stair.flex.pos").value == pytest.approx(29.684 / 29.108, rel=REL)
    # As,min = ρ_ret·b·h = 0.0018·1000·150 = 270 mm² (C.10.5.4)
    assert by_id(res, "stair.as_min").value == pytest.approx(678.95 / 270, rel=REL)
    # φVc = 0.75·0.17·√21·1000·123.65 = 72.24 kN; Vu(d) = 27.986 kN ⇒ C/D = 2.581
    assert by_id(res, "stair.shear").value == pytest.approx(72.24 / 27.986, rel=REL)
    # Transversal #3 @ 250: 284 mm²/m ≥ 270 ; s ≤ min(5·150, 450) = 450 ; principal s ≤ min(3h, 450) = 450
    assert by_id(res, "stair.temp").value == pytest.approx(284 / 270, rel=REL)
    assert by_id(res, "stair.s_max.temp").limit == 450
    assert by_id(res, "stair.s_max.flex").limit == 450
    # h_min (longitud desarrollada 2.8/0.848 + 1.2 = 4.502 m)/20 = 225 mm > 150: informativo
    h = by_id(res, "stair.h_min")
    assert h.value == pytest.approx(225.1, rel=REL) and h.passes
    assert not any(c.id.startswith("stair.flex.neg") for c in res.checks)


def test_deflexion_usa_momento_de_servicio_no_mayorado():
    # Regresión bug ARCO §3.3.7: Ie con Ma = Mu mayorado (fisuración subestimada).
    an = analyze(E1, 0.15)
    df = deflections(E1, an, R_E1, 20.0)
    # Servicio D+L: ws1 = 8.7828 + 3 = 11.7828, ws2 = 8.1 kN/m
    # R1 = (11.7828·2.8·2.6 + 8.1·0.72)/4 = 22.903 ; Ma = R1²/(2·11.7828) = 22.258 kN·m
    assert df.Ma_DL == pytest.approx(22.258, rel=REL)
    Mu = mu_pos(an)[0]
    assert Mu > df.Ma_DL
    # Mcr = 0.62√21·1000·150²/6 = 10.654 kN·m
    assert df.Mcr == pytest.approx(10.654, rel=REL)
    sec = GrossSection(1000, 150)
    Icr, _ = icr_mm4(1000, 150 - 20 - 12.7 / 2, 129 * 1000 / 190, 200000 / (4700 * math.sqrt(21)))
    ie_service = ie_branson(df.Mcr, df.Ma_DL, sec.Ig, Icr).value
    ie_arco = ie_branson(df.Mcr, Mu, sec.Ig, Icr).value
    assert df.Ie_DL == pytest.approx(ie_service, rel=1e-9)
    assert ie_service > ie_arco  # con Mu la inercia sale menor; aquí se usa la de servicio
    # λΔ = 2/(1 + 50·0) = 2 aplicado solo a la sostenida (ψ = 0 ⇒ solo D)
    assert df.lam == pytest.approx(2.0)
    assert df.delta_after == pytest.approx(2 * df.delta_D + df.delta_L, rel=1e-9)
    assert df.delta_L == pytest.approx(df.delta_DL - df.delta_D, rel=1e-9)


def test_deflexion_viga_uniforme_simple_coincide_con_formula():
    # Tramo sin descansos, Ma < Mcr ⇒ Ie = Ig ⇒ δ = 5wL⁴/(384 Ec Ig)
    g = StairGeometry(0.28, 0.175, flight_m=1.4, h_m=0.15)
    inp = StairInput(M21, g, StairLoads(0.5, 1.0))
    df = deflections(inp, analyze(inp, 0.15), R_E1, 20.0)
    wD = 24 * 0.15 / (0.28 / math.hypot(0.28, 0.175)) + 2.1 + 0.5 * 0.455 / 0.28
    Ec, Ig = 4700 * math.sqrt(21), 1000 * 150**3 / 12
    expected = 5 * wD * 1400**4 / (384 * Ec * Ig)  # N/mm, mm
    assert df.Ie_D == pytest.approx(Ig)
    assert df.delta_D == pytest.approx(expected, rel=1e-4)


def test_ancho_distinto_de_1m_misma_separacion():
    # Regresión ARCO: s = A_b/As solo valía con b = 1 m. Con b = 1.2 m las cargas escalan con b
    # y la barra @ s por metro debe ser la misma.
    base = StairGeometry(0.28, 0.175, flight_m=2.8, landing_top_m=1.2)
    wide = StairGeometry(0.28, 0.175, flight_m=2.8, landing_top_m=1.2, b_m=1.2)
    r1 = module().design(StairInput(M21, base, StairLoads(1.5, 3.0)), None, DMO).reinforcement.reinforcement
    r2 = module().design(StairInput(M21, wide, StairLoads(1.5, 3.0)), None, DMO).reinforcement.reinforcement
    # las marcas difieren solo en el largo de la repartición T1 (ancho de escalera)
    from dataclasses import replace
    assert replace(r1, marks=None) == replace(r2, marks=None)
    # y check() con b = 1.2 usa As = A_b·b/s: #3 @ 250 ⇒ 71·1200/250 = 340.8 mm² vs 0.0018·1200·180 = 388.8
    wide18 = StairGeometry(0.28, 0.175, flight_m=2.8, landing_top_m=1.2, h_m=0.18, b_m=1.2)
    res = module().check(StairInput(M21, wide18, StairLoads(1.5, 3.0)),
                         StairReinforcement(BarSpacing("#5", 200), BarSpacing("#3", 250)), None, DMO)
    assert by_id(res, "stair.temp").value == pytest.approx(340.8 / 388.8, rel=REL)
    assert not by_id(res, "stair.temp").passes


def test_design_escoge_h_y_barras():
    inp = StairInput(M21, StairGeometry(0.28, 0.175, flight_m=2.8, landing_top_m=1.2), StairLoads(1.5, 3.0))
    res = module().design(inp, None, DMO)
    d = res.reinforcement
    # h_min = 4502/20 = 225.1 ⇒ arranca en 230 mm; con h = 230 todo cumple
    assert d.h_m == 0.23
    # Mu(h = 0.23): D tramo = 24·0.23/0.848 + 2.1 + 2.4375 = 11.047; wu1 = 18.056; wu2 = 1.2·7.02 + 4.8 = 13.224
    # R1 = (18.056·2.8·2.6 + 13.224·0.72)/4 = 35.243; Mu = R1²/(2·18.056) = 34.395 kN·m
    assert mu_pos(analyze(inp, 0.23))[0] == pytest.approx(34.395, rel=REL)
    # #4: d = 203.65; As,req = 456 mm²/m > As,min = 414 ⇒ #4 @ 280 (461) — menor área que #3 @ 150 (473)
    assert d.reinforcement.bottom == BarSpacing("#4", 280)
    # Transversal: 414 mm²/m ⇒ #4 @ 310 (416) vs #3 @ 170 (418): menor área = #4 @ 310
    assert d.reinforcement.transverse == BarSpacing("#4", 310)
    assert d.reinforcement.top_start is None and d.reinforcement.top_end is None
    assert res.status in ("ok", "warn")
    assert all(c.passes for c in res.checks)


def test_design_extremo_empotrado_pone_acero_superior():
    inp = StairInput(M21, StairGeometry(0.28, 0.175, flight_m=2.8, landing_top_m=1.2), StairLoads(1.5, 3.0),
                     start="fixed")
    res = module().design(inp, None, DMO)
    r = res.reinforcement.reinforcement
    assert r.top_start is not None and r.top_end is None
    assert by_id(res, "stair.flex.neg.start").passes
    # h_min con un extremo continuo: L/24 ⇒ 4502/24 = 187.6 ⇒ arranca en 190 mm
    assert res.reinforcement.h_m >= 0.19


def test_check_extremo_empotrado_sin_acero_superior_falla():
    inp = StairInput(M21, E1.geometry, E1.loads, end="fixed")
    res = module().check(inp, R_E1, None, DMO)
    c = by_id(res, "stair.flex.neg.end")
    assert not c.passes and c.value == 0.0
    assert res.status == "fail"


def test_dmo_y_dmi_solo_avisan():
    for opts, tag in ((DMO, "DMO"), (DMI, "DMI")):
        res = module().check(E1, R_E1, None, opts)
        assert not any(c.id == "stair.seismic.axial" for c in res.checks)
        assert any(w.startswith(tag) for w in res.warnings)


def test_des_exige_demanda_sismica_de_compatibilidad():
    with pytest.raises(ValueError, match="C.21.13"):
        module().check(E1, R_E1, None, DES)
    with pytest.raises(ValueError, match="C.21.13"):
        module().design(StairInput(M21, StairGeometry(0.28, 0.175, flight_m=2.8), StairLoads(1.5, 3.0)), None, DES)


def test_des_verifica_axial_inducido():
    # Tracción −100 kN: φTn = 0.9·(678.9)·420/1e3 = 256.6 kN ⇒ C/D = 2.566
    ds = DemandSet((Demand("SX", P=-100.0, seismic=True), Demand("SX-", P=300.0, seismic=True)))
    res = module().check(E1, R_E1, ds, DES)
    ax = [c for c in res.checks if c.id == "stair.seismic.axial"]
    assert len(ax) == 2
    assert ax[0].value == pytest.approx(0.9 * 678.947 * 420 / 1e3 / 100, rel=REL)
    # Compresión 300 kN: φPn,max = 0.8·0.65·[0.85·21·(150000 − 678.9) + 420·678.9]/1e3 = 1534.9 kN
    assert ax[1].value == pytest.approx(0.52 * (0.85 * 21 * (150000 - 678.947) + 420 * 678.947) / 1e3 / 300, rel=REL)
    assert any("junta deslizante" in w for w in res.warnings)


def test_des_con_junta_deslizante_no_requiere_demanda():
    inp = StairInput(M21, E1.geometry, E1.loads, slides_at_one_end=True)
    res = module().check(inp, R_E1, None, DES)
    assert not any(c.id == "stair.seismic.axial" for c in res.checks)


def test_demandas_de_gravedad_en_demandset_son_error():
    with pytest.raises(ValueError, match="StairLoads"):
        module().check(E1, R_E1, DemandSet((Demand("1.2D+1.6L", M3=30.0),)), DMO)


def test_fy_mayor_420_temperatura():
    # C.7.12.2.1: ρ = 0.0018·420/520 = 0.001454 ≥ 0.0014
    inp = StairInput(Materials(21, 520), E1.geometry, E1.loads)
    res = module().check(inp, R_E1, None, DMO)
    assert by_id(res, "stair.temp").value == pytest.approx(284 / (0.0018 * 420 / 520 * 150000), rel=REL)
