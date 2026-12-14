"""Escaleras — cargas y análisis (valores a mano NSR-10; ARCO no es la referencia)."""

import math

import pytest

from engine.design.common import Materials
from engine.design.stair import StairGeometry, StairInput, StairLoads
from engine.design.stair.analysis import solve
from engine.design.stair.designer import analyze, mu_neg, mu_pos, vu_at_d
from engine.design.stair.loads import flight_dead_kN_m2, segments

M21 = Materials(21, 420)
REL = 1e-3

# Fixture E-1 (metodología §7.6): T = 0.28, R = 0.175, tramo 2.8 m + descanso superior 1.2 m,
# b = 1.0, h = 0.15, acabados 1.5 kN/m², L = 3.0 kN/m², γ = 24 kN/m³.
E1 = StairInput(M21, StairGeometry(0.28, 0.175, flight_m=2.8, landing_top_m=1.2, h_m=0.15),
                StairLoads(1.5, 3.0))
COS = 0.28 / math.hypot(0.28, 0.175)  # = 0.847998


def test_cargas_tramo_inclinado_incluyen_peldanos():
    # Regresión bug ARCO §3.3.2: el peso de los peldaños (γ·R/2) faltaba.
    fl = flight_dead_kN_m2(E1, 0.15)
    assert fl.waist == pytest.approx(24 * 0.15 / COS, rel=1e-9)  # 4.2453 kN/m²
    assert fl.steps == pytest.approx(24 * 0.175 / 2)  # 2.100 kN/m²  ← ARCO: 0
    assert fl.finish == pytest.approx(1.5 * (0.28 + 0.175) / 0.28)  # 2.4375 [EMPRESA E8]
    assert fl.D == pytest.approx(8.78280, rel=1e-5)
    segs, _ = segments(E1, 0.15)
    assert [s.name for s in segs] == ["tramo inclinado", "descanso superior"]
    assert segs[1].D == pytest.approx(24 * 0.15 + 1.5)  # 5.10
    # ARCO: D_tramo = 4.2453 + 2.4375 = 6.683 ⇒ 24 % menos carga muerta en el tramo
    assert fl.D - fl.steps == pytest.approx(6.6828, rel=1e-4)


def test_cargas_faltantes_son_error():
    with pytest.raises(ValueError, match="nunca se inventan"):
        StairLoads(None, 3.0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        StairLoads(1.5)  # type: ignore[call-arg]


def test_momento_y_reacciones_e1():
    # wu1 = 1.2·8.7828 + 1.6·3 = 15.3394 ; wu2 = 1.2·5.1 + 4.8 = 10.92 kN/m (gobierna 1.2D+1.6L)
    # R1 = [15.3394·2.8·(1.2 + 1.4) + 10.92·1.2²/2]/4 = (111.6705 + 7.8624)/4 = 29.883 kN
    # x0 = R1/wu1 = 1.948 m (< 2.8) ⇒ Mu = R1²/(2wu1) = 29.108 kN·m  (ARCO, sin peldaños: 24.96)
    an = analyze(E1, 0.15)
    r = an.factored["1.2D+1.6L"]
    assert r.R_A == pytest.approx(29.883, rel=REL)
    assert r.R_B == pytest.approx(15.3394 * 2.8 + 10.92 * 1.2 - 29.883, rel=REL)
    Mu, combo = mu_pos(an)
    assert combo == "1.2D+1.6L"
    assert Mu == pytest.approx(29.108, rel=REL)
    assert r.x_pos_max == pytest.approx(29.883 / 15.3394, rel=REL)
    # Cortante a d = 123.65 mm (#4, rec. 20): V = 29.883 − 15.3394·0.12365 = 27.986 kN
    Vu, _ = vu_at_d(an, 0.12365)
    assert Vu == pytest.approx(27.986, rel=REL)
    assert mu_neg(an, E1, "start")[0] == 0.0


def test_empotramiento_por_compatibilidad():
    # Tramo sin descansos, carga uniforme: ambos empotrados ⇒ M = −wL²/12, M+ = wL²/24;
    # un extremo empotrado ⇒ MA = −wL²/8.
    g = StairGeometry(0.28, 0.175, flight_m=2.8, h_m=0.15)
    segs, _ = segments(StairInput(M21, g, StairLoads(1.5, 3.0)), 0.15)
    w = {segs[0].name: 15.0}
    both = solve(segs, w, True, True)
    assert both.MA == pytest.approx(-15 * 2.8**2 / 12, rel=1e-6)
    assert both.MB == pytest.approx(-15 * 2.8**2 / 12, rel=1e-6)
    assert both.M_pos_max == pytest.approx(15 * 2.8**2 / 24, rel=1e-6)
    one = solve(segs, w, True, False)
    assert one.MA == pytest.approx(-15 * 2.8**2 / 8, rel=1e-6)
    assert one.MB == 0.0
    assert one.M_pos_max == pytest.approx(9 / 128 * 15 * 2.8**2, rel=1e-6)


def test_apoyo_integral_usa_wl2_24():
    inp = StairInput(M21, E1.geometry, E1.loads, start="integral")
    an = analyze(inp, 0.15)
    # w_eq = (15.3394·2.8 + 10.92·1.2)/4 = 14.0136 kN/m ⇒ wu·L²/24 = 14.0136·16/24 = 9.342 kN·m
    Mn, combo, clause = mu_neg(an, inp, "start")
    assert Mn == pytest.approx(9.342, rel=REL)
    assert "C.8.3.3" in clause
    # El análisis sigue siendo articulado (el positivo no se reduce)
    assert mu_pos(an)[0] == pytest.approx(29.108, rel=REL)
