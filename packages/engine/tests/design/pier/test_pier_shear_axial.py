"""Pilas — cortante (C.11.2.3, C.11.2.1.2, C.11.2.2.3, C.11.4.7.3) y esfuerzos axiales (P1, P4 de §7)."""

import math

import pytest

from engine.design import Demand
from engine.design.common import Materials, bar
from engine.design.pier import PierGeometry
from engine.design.pier.axial import stress_checks, tension_check
from engine.design.pier.shear import capacity, shear_checks, shear_section

M21 = Materials(21, 420)
AG1 = math.pi * 1000**2 / 4  # 785 398 mm²
SS = shear_section(1000, None, AG1, bar("#4"))  # bw = 1000, d = 800, Av = 2·129 = 258


def test_p4_sin_axial():
    # φVc = 0.75·0.17·√21·1000·800 = 467.4 kN; φVs = 0.75·258·420·800/150 = 433.4 kN; φVn = 900.9
    c = capacity(SS, M21, 0.0, 150)
    assert 0.75 * c.Vc == pytest.approx(467.4, rel=1e-3)
    assert 0.75 * c.Vs == pytest.approx(433.4, rel=1e-3)
    assert c.phiVn == pytest.approx(900.9, rel=1e-3)


def test_regresion_arco_signo_de_nu_en_compresion():
    # Nu = +2000 (compresión): 1 + 2e6/(14·785 398) = 1.1819 ⇒ φVc = 467.4·1.1819 = 552.4 (ARCO: 382.4)
    c = capacity(SS, M21, 2000.0, 150)
    assert 0.75 * c.Vc == pytest.approx(552.4, rel=1e-3)


def test_regresion_arco_traccion_usa_c11_8():
    # Nu = −1000: 1 − 0.29·1e6/785 398 = 0.6308 ⇒ φVc = 467.4·0.6308 = 294.8 (ARCO: 458.9, no conservador)
    c = capacity(SS, M21, -1000.0, 150)
    assert 0.75 * c.Vc == pytest.approx(294.8, rel=1e-3)


def test_regresion_arco_cortante_resultante():
    # V2 = V3 = 424.26 ⇒ Vu = 600 ⇒ C/D = 900.9/600 = 1.501 (ARCO: max componente ⇒ 2.12)
    d = Demand("U", P=0.0, V2=424.264, V3=424.264)
    (c, *_rest) = shear_checks(SS, M21, [d], lambda z: 150.0, 0.895)
    assert c.id == "pier.shear"
    assert c.demand == pytest.approx(600.0, rel=1e-4)
    assert c.value == pytest.approx(1.5015, rel=1e-3)


def test_regresion_arco_pila_hueca_area_y_bw():
    # ARCO: Ag hueca = π·(D ^ 2 ^ −D2 ^ 2)/4 (precedencia errada). D = 1.0, t = 0.2:
    # Ag = π/4·(1 − 0.36) = 0.502 655 m²; bw = 2t = 400 mm
    g = PierGeometry(1.0, 10.0, hollow_wall_m=0.2)
    assert g.Ag_mm2 == pytest.approx(502655, rel=1e-5)
    ss = shear_section(g.D_mm, g.hole_D_mm, g.Ag_mm2, bar("#4"))
    assert ss.bw_mm == pytest.approx(400.0)
    # φVc(Nu = 0) = 0.75·0.17·√21·400·800 = 187.0 kN
    assert 0.75 * capacity(ss, M21, 0.0, 150).Vc == pytest.approx(186.97, rel=1e-3)


def test_p1_esfuerzos_axiales_empresa():
    # coef·f'c·Ag/P: 0.25·21·785 398/1000/2000 = 2.0617; 0.33 ⇒ 2.7215; 0.35 ⇒ 2.8864
    svc = [Demand("S", P=2000), Demand("SE", P=2000, seismic=True)]
    fac = [Demand("U", P=2000), Demand("UE", P=2000, seismic=True)]
    cs = {c.id: c.value for c in stress_checks(AG1, M21, svc, fac, (0.25, 0.33, 0.35, 0.35), 0.895)}
    assert cs["pier.axial.service_gravity"] == pytest.approx(2.0617, rel=1e-4)
    assert cs["pier.axial.service_seismic"] == pytest.approx(2.7215, rel=1e-4)
    assert cs["pier.axial.ultimate_gravity"] == pytest.approx(2.8864, rel=1e-4)
    assert cs["pier.axial.ultimate_seismic"] == pytest.approx(2.8864, rel=1e-4)


@pytest.mark.parametrize(("Pt", "cd", "ok"), [(-800, 1.9278, True), (-2000, 0.7711, False)])
def test_p1_traccion_c9321(Pt, cd, ok):
    # φTn = 0.9·420·8·510 = 1542.2 kN (ARCO con Ab 509.7: 1541.3)
    (c,) = tension_check(8 * 510, M21, [Demand("U", P=Pt)], 0.895)
    assert c.clause.startswith("C.9.3.2.1")
    assert c.value == pytest.approx(cd, rel=1e-3)
    assert c.passes is ok


def test_p1_sin_traccion_no_hay_check_ni_sentinela():
    assert tension_check(4080, M21, [Demand("U", P=500), Demand("V", P=0)], 0.895) == []
