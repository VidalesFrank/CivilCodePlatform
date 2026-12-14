"""Núcleo P-M: valores normativos a mano + validación cruzada con flexión rectangular."""

import math

import pytest

from engine.design.common import Materials, bar
from engine.design.common.flexure import phi_mn_rect
from engine.design.common.interaction import (
    RebarPoint,
    Section,
    check_biaxial,
    check_radial,
    check_uniaxial,
    circle,
    circular_bars,
    pm_curve,
    rect_perimeter_bars,
    rectangle,
)

M28 = Materials(fc_MPa=28.0, fy_MPa=420.0)
A6 = bar("#6").area_mm2  # 284


@pytest.fixture
def col400():
    """Columna 400×400, 8#6 (3 por cara), 60 mm al centroide."""
    return Section(rectangle(400, 400), rect_perimeter_bars(400, 400, 60, 3, 3, A6))


def test_geometria(col400):
    assert len(col400.bars) == 8
    assert col400.Ag_mm2 == pytest.approx(160_000)
    assert col400.Ast_mm2 == pytest.approx(8 * 284)
    assert col400.centroid == pytest.approx((0.0, 0.0), abs=1e-9)


def test_limites_axiales(col400):
    c = pm_curve(col400, M28)
    Ast = 8 * 284
    P0 = (0.85 * 28 * (160_000 - Ast) + 420 * Ast) / 1e3
    assert c.P0_kN == pytest.approx(P0)
    assert c.phiPn_max_kN == pytest.approx(0.65 * 0.80 * P0)  # C.10.3.6.2
    assert c.phiPnt_kN == pytest.approx(-0.9 * 420 * Ast / 1e3)


def test_flexion_pura_coincide_con_seccion_rectangular():
    """Solo acero inferior: el diagrama en P = 0 debe dar el mismo φMn que flexure.phi_mn_rect."""
    b, h, d = 300, 500, 440
    As = 2 * bar("#8").area_mm2
    sec = Section(rectangle(b, h), (RebarPoint(-80, d - h / 2 - 2 * (d - h / 2), As / 2),
                                    RebarPoint(80, d - h / 2 - 2 * (d - h / 2), As / 2)))
    # barras a y = −(d − h/2) = −190 ⇒ profundidad d = 440 desde la fibra superior
    assert sec.bars[0].y_mm == pytest.approx(-190)
    m = pm_curve(sec, M28, 90.0, n=200).moment_at(0.0)
    assert m is not None
    assert m[0] == pytest.approx(phi_mn_rect(As, b, d, M28).value, rel=0.005)


def test_simetria_biaxial(col400):
    up = pm_curve(col400, M28, 90).moment_at(500)
    right = pm_curve(col400, M28, 0).moment_at(500)
    assert up[0] == pytest.approx(right[1], rel=1e-6)  # Mx a 90° = My a 0°
    assert abs(up[1]) < 1e-6


def test_bug_A1_fuera_del_diagrama_no_es_seguro(col400):
    """ARCO devolvía D/C = 0 con Pu > φPn,max: la columna parecía sin demanda."""
    c = pm_curve(col400, M28)
    r = check_uniaxial(c, 3000.0, 50.0)
    assert r.status == "outside_compression"
    assert r.cd == pytest.approx(c.phiPn_max_kN / 3000.0)
    assert r.cd < 0.895
    t = check_uniaxial(c, -1500.0, 10.0)
    assert t.status == "outside_tension" and t.cd < 0.895


def test_cd_horizontal_y_radial_coinciden_en_flexion_pura(col400):
    c = pm_curve(col400, M28)
    phiMn0 = math.hypot(*c.moment_at(0.0))
    h = check_uniaxial(c, 0.0, phiMn0 / 2)
    r = check_radial(c, 0.0, phiMn0 / 2)
    assert h.cd == pytest.approx(2.0, rel=1e-3)
    assert r.cd == pytest.approx(2.0, rel=1e-3)


def test_radial_compresion_pura(col400):
    c = pm_curve(col400, M28)
    r = check_radial(c, c.phiPn_max_kN / 2, 0.0)
    assert r.cd == pytest.approx(2.0, rel=1e-3)


def test_biaxial_reduce_a_uniaxial(col400):
    Pu = 800.0
    uni = math.hypot(*pm_curve(col400, M28, 90).moment_at(Pu))
    r = check_biaxial(col400, M28, Pu, uni / 2, 0.0)
    assert r.cd == pytest.approx(2.0, rel=0.02)
    # A 45° la capacidad de una sección cuadrada es menor o igual a la uniaxial
    d45 = check_biaxial(col400, M28, Pu, uni / 2 / math.sqrt(2), uni / 2 / math.sqrt(2))
    assert d45.cd <= 2.0 + 1e-6


def test_biaxial_fuera_de_rango(col400):
    r = check_biaxial(col400, M28, 5000.0, 10.0, 10.0)
    assert r.status == "outside_compression" and r.cd < 0.895


def test_seccion_circular_y_hueca():
    sec = Section(circle(600), circular_bars(600, 75, 8, bar("#8").area_mm2), spiral=True)
    assert sec.Ag_mm2 == pytest.approx(math.pi * 300**2, rel=0.001)
    c = pm_curve(sec, M28)
    assert c.phiPn_max_kN == pytest.approx(0.75 * 0.85 * c.P0_kN)  # espiral C.10.3.6.1
    hollow = Section(circle(600), circular_bars(600, 75, 8, bar("#8").area_mm2), holes=(circle(300),))
    assert hollow.Ag_mm2 == pytest.approx(math.pi * (300**2 - 150**2), rel=0.002)
    assert pm_curve(hollow, M28).P0_kN < c.P0_kN
    # Simetría polar: misma capacidad en cualquier dirección (± discretización)
    m0 = math.hypot(*pm_curve(sec, M28, 0).moment_at(1000))
    m30 = math.hypot(*pm_curve(sec, M28, 30).moment_at(1000))
    assert m0 == pytest.approx(m30, rel=0.02)
