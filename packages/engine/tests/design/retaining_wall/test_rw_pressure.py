"""Coeficientes de empuje (cálculo a mano) y regresiones B-M4 / M-O sin solución de ARCO."""

import math

import pytest

from engine.design.retaining_wall import ka_coulomb, ka_rankine, kae_mononobe_okabe, kp_rankine
from engine.design.retaining_wall.pressure import integrate, k0, lateral

REL = 1e-3


def test_rankine_horizontal():
    assert ka_rankine(30.0) == pytest.approx(1.0 / 3.0, rel=1e-9)
    assert kp_rankine(30.0) == pytest.approx(3.0, rel=1e-9)
    assert k0(30.0) == pytest.approx(0.5, rel=1e-9)


def test_rankine_inclinado():
    # β = 10°, φ = 30°: cos10 = 0.98481; √(cos²10 − cos²30) = √(0.96985 − 0.75) = 0.46888
    # Ka = 0.98481·(0.98481 − 0.46888)/(0.98481 + 0.46888) = 0.34952
    assert ka_rankine(30.0, 10.0) == pytest.approx(0.34952, rel=REL)


def test_coulomb():
    # φ = 30°, δ = 20°, α = β = 0 (methodology RW-2): Ka = 0.2973
    assert ka_coulomb(30.0, 20.0) == pytest.approx(0.2973, rel=REL)
    # Coulomb con δ = β sobre plano vertical = Rankine inclinado
    assert ka_coulomb(30.0, 10.0, 10.0) == pytest.approx(ka_rankine(30.0, 10.0), rel=1e-6)


def test_mononobe_okabe_kh_cero_es_coulomb():
    assert kae_mononobe_okabe(30.0, 20.0, 0.0, 0.0) == pytest.approx(ka_coulomb(30.0, 20.0), rel=1e-9)
    assert kae_mononobe_okabe(30.0, 0.0, 0.0, 0.0) == pytest.approx(1.0 / 3.0, rel=1e-9)


def test_regresion_b_m4_kae_coherente_con_rankine():
    # ψ = atan(0.15) = 8.531°; δ = 0 (Rankine):
    # KAE = cos²(21.469°)/(cos²ψ·[1 + √(sin30·sin21.469/cosψ)]²) = 0.86607/(0.97798·2.04541) = 0.4330
    # ARCO usaba δ = 20° con Pa de Rankine ⇒ 0.4070 (incoherente)
    kae = kae_mononobe_okabe(30.0, 0.0, 0.0, 0.15)
    assert kae == pytest.approx(0.4330, rel=REL)
    assert kae_mononobe_okabe(30.0, 20.0, 0.0, 0.15) == pytest.approx(0.4070, rel=2e-3)


def test_mononobe_okabe_sin_solucion_es_error():
    # φ − β − ψ < 0: ARCO devolvía Kae = 1.0 ("licuación teórica") en silencio
    with pytest.raises(ValueError, match="sin solución"):
        kae_mononobe_okabe(20.0, 0.0, 15.0, 0.15)


def test_integracion_de_presiones():
    # Triángulo γKz sobre H = 4: F = ½·18·16/3 = 48 kN/m a H/3
    r = integrate([(0.0, 0.0), (4.0, 24.0)], 4.0)
    assert r.F == pytest.approx(48.0) and r.arm == pytest.approx(4.0 / 3.0)
    # Con nivel freático a 2 m de profundidad (γsat = 20, γw = 9.81), K = 1/3:
    # suelo: 0→12 (z=2) → 12 + (20−9.81)·2/3 = 18.793 (z=4); agua: 0 → 19.62
    lp = lateral(4.0, 1.0 / 3.0, 18.0, 20.0, 2.0, 0.0, 9.81)
    assert lp.soil.F == pytest.approx(0.5 * 12 * 2 + (12 + 18.7933) / 2 * 2, rel=REL)
    assert lp.water.F == pytest.approx(0.5 * 9.81 * 4, rel=REL) and lp.water.arm == pytest.approx(2 / 3, rel=REL)
    assert math.isclose(lateral(4.0, 1 / 3, 18.0, None, None, 10.0, 9.81).surcharge.F, 10 / 3 * 4)
