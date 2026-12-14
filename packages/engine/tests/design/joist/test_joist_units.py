"""Nervios — funciones puras (cálculo a mano NSR-10). ARCO solo como referencia cruzada."""

import math

import pytest

from engine.design import DesignOptions
from engine.design.common import Materials
from engine.design.joist.flexure import as_max_mm2, as_min_mm2, as_required_mm2, phi_mn
from engine.design.joist.geometry import dimension_checks, effective_flange_m, vc_bonus_applies
from engine.design.joist.inputs import RibSection
from engine.design.joist.shear import shear_checks, vc_joist
from engine.design.joist.inputs import Stirrups

M21 = Materials(21, 420)
REL = 1e-3


def test_phi_mn_rectangular_J1_negativo():
    # a = 258·420/(0.85·21·120) = 50.588 mm; c = 59.52; εt = 0.003(410−59.52)/59.52 = 0.01767 ⇒ φ = 0.90
    # φMn = 0.9·108360·(410 − 25.294)/1e6 = 37.52 kN·m (coincide con ARCO §7.1)
    r = phi_mn(258, 410, M21, bw=120)
    assert r.a == pytest.approx(50.588, rel=REL)
    assert r.phi == 0.9
    assert r.phiMn == pytest.approx(37.52, rel=REL)


def test_phi_mn_T_ala_y_alma_J1_J2():
    # J-1: a = 398·420/(0.85·21·700) = 13.378 ≤ 50 ⇒ φMn = 0.9·167160·(410 − 6.689) = 60.68 kN·m
    assert phi_mn(398, 410, M21, bw=120, bf=700, hf=50).phiMn == pytest.approx(60.68, rel=REL)
    # J-2: a_ala = 66.8 > 50 ⇒ Cf = 0.85·21·180·50 = 160650 N; Asw = 469.5; a = 92.06
    # c = 108.3, εt = 0.00836 ⇒ φ = 0.9; φMn = 0.9(197190·363.97 + 160650·385) = 120.26 kN·m
    r = phi_mn(852, 410, M21, bw=120, bf=300, hf=50)
    assert r.a == pytest.approx(92.06, rel=REL)
    assert r.phiMn == pytest.approx(120.26, rel=REL)


def test_phi_por_eps_t_no_fijo():
    # Corrección ARCO (φ = 0.9 fijo): 3#6 en bw = 120, d = 300: a = 852·420/2142 = 167.06,
    # c = 196.5, εt = 0.003(300−196.5)/196.5 = 0.00158 < εy ⇒ φ = 0.65
    r = phi_mn(852, 300, M21, bw=120)
    assert r.eps_t == pytest.approx(0.003 * (300 - 167.06 / 0.85) / (167.06 / 0.85), rel=REL)
    assert r.phi == pytest.approx(0.65)


def test_as_required_es_inverso_de_phi_mn_y_as_max():
    As = as_required_mm2(30.0, 410, M21, bw=120)
    assert phi_mn(As, 410, M21, bw=120).phiMn == pytest.approx(30.0, rel=1e-6)
    # As,max (εt = 0.004): c = 3/7·410 = 175.71; a = 0.85c = 149.36; C = 0.85·21·120·149.36 = 319,931 N ⇒ 761.7 mm²
    assert as_max_mm2(410, M21, bw=120) == pytest.approx(761.7, rel=REL)
    assert as_required_mm2(200.0, 410, M21, bw=120) == math.inf


def test_as_min_y_regla_4_3():
    # As,min = max(0.25√21/420, 1.4/420)·120·410 = 0.003333·49200 = 164.0 mm²
    need, clause = as_min_mm2(100.0, 120, 410, M21)
    assert need == pytest.approx(4 / 3 * 100.0)  # 4/3·As,req = 133.3 < 164 (C.10.5.3)
    need, _ = as_min_mm2(150.0, 120, 410, M21)
    assert need == pytest.approx(164.0, rel=REL)
    # C.10.5.2: T determinada con ala en tracción ⇒ b = min(2bw, bf) = 240
    need, clause = as_min_mm2(300.0, 120, 410, M21, flange_in_tension_determinate=True, bf=700)
    assert need == pytest.approx(0.0033333 * 240 * 410, rel=REL) and "C.10.5.2" in clause


SEC = RibSection(0.12, 0.45, 0.05, 0.70)


def test_ancho_efectivo_regla_nsr_no_ln8_de_arco():
    # J-1: L = 6 ⇒ min(L/4 = 1.5, bw + 16hf = 0.92, s = 0.70) = 0.70 m
    assert effective_flange_m(SEC, 6.0).value == pytest.approx(0.70)
    # L = 2.4: NSR-10 C.8.12.2 ⇒ L/4 = 0.60 m. ARCO (ln/8, ln = 2.1): be = 0.12 + 2·0.2625 = 0.645 m
    assert effective_flange_m(SEC, 2.4).value == pytest.approx(0.60)


def test_limites_C_8_13_y_bono_1_1():
    checks, warns = dimension_checks(SEC, "one_way", DesignOptions())
    ids = {c.id: c for c in checks}
    assert all(c.passes for c in checks)
    assert ids["joist.dims.depth"].value == pytest.approx(400 / 120)
    # loseta removible: max(580/12 = 48.3, 50) = 50 mm
    assert ids["joist.topping.thickness"].value == pytest.approx(1.0)
    assert warns  # riostras no informadas
    assert vc_bonus_applies(SEC, checks)
    # bw = 90 < 100 ⇒ no cumple C.8.13 ⇒ sin 1.1Vc
    bad = RibSection(0.09, 0.45, 0.05, 0.70)
    chk, _ = dimension_checks(bad, "one_way", DesignOptions())
    assert not next(c for c in chk if c.id == "joist.dims.bw").passes
    assert not vc_bonus_applies(bad, chk)
    # separación libre 0.88 > 0.75 (cumple NSR 2.5h = 1.125) ⇒ sin bono (criterio conservador)
    wide = RibSection(0.12, 0.45, 0.08, 1.00)
    chk, _ = dimension_checks(wide, "one_way", DesignOptions())
    assert next(c for c in chk if c.id == "joist.dims.spacing").passes
    assert not vc_bonus_applies(wide, chk)
    # Factor de altura configurable (ACI 3.5): (450−50)/120 = 3.33 ≤ 3.5 cumple; h = 0.50 no
    deep = RibSection(0.12, 0.50, 0.05, 0.70)
    chk, _ = dimension_checks(deep, "one_way", DesignOptions(company={"joist_depth_factor": 3.5}))
    assert not next(c for c in chk if c.id == "joist.dims.depth").passes


def test_cortante_J1_con_1_1_Vc():
    # Vc = 1.1·0.17·√21·120·410 = 42.16 kN; Vs (#2 1 rama @150) = 32·420·410/150 = 36.74 kN
    # φVn = 0.75(42.16 + 36.74) = 59.17 kN; C/D = 59.17/35 = 1.691 (coincide con ARCO §7.1)
    assert vc_joist(120, 410, M21, True) == pytest.approx(42.16, rel=REL)
    ch = shear_checks("i", 35.0, "U", 120, 410, M21, Stirrups("#2", 0.15), True, 0.895)
    c = {x.id: x for x in ch}
    assert c["joist.shear.i"].value == pytest.approx(1.691, rel=REL)
    # s ≤ d/2 = 205 mm (C.11.4.5.1) ⇒ 150/205
    assert c["joist.s_max.i"].value == pytest.approx(150 / 205, rel=REL)
