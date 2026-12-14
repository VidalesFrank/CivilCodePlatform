"""Pilas — P-M circular con momento resultante (NSR-10 C.10.2, C.10.3.6, C.9.3.2.2).

Casos P2/P3 de 04_pilas_pilotes.md §7: el método (bloque de Whitney, φ variable, meseta) es
el normativo, así que la réplica de ARCO coincide con la norma; tolerancia 1 %.
rc = 75 mm al centroide ⇒ recubrimiento libre = 75 − 9.5 (#3) − 12.7 (db/2 de #8) = 52.8 mm.
"""

import math

import pytest

from engine.design.common import Materials, bar
from engine.design.common.interaction import check_biaxial
from engine.design.pier.flexure import CircularEvaluator, PMPoint, build_section, pm_checks

M28 = Materials(28, 420)
M21 = Materials(21, 420)
COV = 75 - 9.5 - 12.7


def _ev(n, mat, spiral=False, hole=None):
    sec = build_section(1000, hole, n, bar("#8"), bar("#3"), COV, spiral)
    return CircularEvaluator(sec, mat, n)


def test_p2_limites_axiales_estribos_y_espiral():
    # P0 = 0.85·28·(785 398 − 16·510) + 420·8160 = 21 925.5 kN (polígono de 96 lados: −0.06 %)
    # φPn,max = 0.65·0.80·P0 = 11 401.3 (aros) ; 0.75·0.85·P0 = 13 977.5 (espiral); φPnt = −0.9·420·8160 = −3084.5
    t, s = _ev(16, M28), _ev(16, M28, spiral=True)
    assert t.P0 == pytest.approx(21925.5, rel=0.01)
    assert t.phiPn_max == pytest.approx(11401.3, rel=0.01)
    assert s.phiPn_max == pytest.approx(13977.5, rel=0.01)
    assert t.phiPnt == pytest.approx(-3084.48, rel=1e-6)


def test_p2_momentos_y_cd():
    # φMn(0) ≈ 1208, φMn(3000) ≈ 1988 kN·m; (3000, 800): C/D corte ≈ 2.49, radial ≈ 2.16 (aros) / 2.49 (espiral)
    t, s = _ev(16, M28), _ev(16, M28, spiral=True)
    assert t.check(0, 1, 0).phiMn_at_Pu_kNm == pytest.approx(1208, rel=0.01)
    assert t.check(3000, 1, 0).phiMn_at_Pu_kNm == pytest.approx(1988, rel=0.01)
    assert t.check(3000, 800, 0).cd == pytest.approx(2.49, rel=0.01)
    assert t.radial(3000, 800, 0).cd == pytest.approx(2.16, rel=0.01)
    assert s.radial(3000, 800, 0).cd == pytest.approx(2.49, rel=0.01)


def test_p3_ocho_barras_fc21():
    ev = _ev(8, M21)
    assert ev.P0 == pytest.approx(15660.1, rel=0.01)
    assert ev.phiPn_max == pytest.approx(8143.3, rel=0.01)
    assert ev.check(2000, 500, 0).cd == pytest.approx(2.45, rel=0.01)
    assert ev.radial(2000, 500, 0).cd == pytest.approx(2.38, rel=0.01)


def test_evaluador_por_simetria_igual_a_check_biaxial():
    sec = build_section(1000, None, 8, bar("#8"), bar("#3"), COV, False)
    ev = CircularEvaluator(sec, M21, 8)
    for P, mx, my in ((2000, 400, 400), (500, -300, 700), (6000, 100, -50)):
        assert ev.check(P, mx, my).cd == pytest.approx(check_biaxial(sec, M21, P, mx, my).cd, rel=1e-9)


def test_regresion_arco_momento_resultante():
    # ARCO: Mu = max(|MX|, |MY|) = 400 ⇒ C/D 3.05; norma: Mu = √(400² + 400²) = 565.7 ⇒ C/D = el de (565.7, 0)
    ev = _ev(8, M21)
    cd_res = ev.check(2000, 400, 400).cd
    assert cd_res == pytest.approx(ev.check(2000, 400 * math.sqrt(2), 0).cd, rel=0.005)
    assert ev.check(2000, 400, 0).cd / cd_res > 1.35  # lo que ARCO sobreestimaba


def test_pu_sobre_phipnmax_da_cd_menor_que_uno_no_sentinela():
    # ARCO ponía 0 ("no aplica") y la combinación desaparecía del veredicto
    ev = _ev(8, M21)
    pts = [PMPoint("U", 0.0, 10000.0, 50.0, 0.0)]
    cs = {c.id: c for c in pm_checks(ev, pts, 0.895)}
    assert cs["pier.pm.horizontal"].value == pytest.approx(ev.phiPn_max / 10000.0, rel=1e-9)
    assert not cs["pier.pm.horizontal"].passes
    assert cs["pier.pm.axial_max"].value == pytest.approx(ev.phiPn_max / 10000.0, rel=1e-9)


def test_regresion_arco_pila_hueca_descuenta_el_hueco():
    # ARCO calculaba el DI de una pila hueca como maciza. D = 1.0, t = 0.20 ⇒ Di = 0.60
    # P0 = 0.85·28·(π/4·(1000² − 600²) − 8160) + 420·8160 = 0.85·28·(502 655 − 8160) + 3 427 200 = 15 196.1 kN
    ev = _ev(16, M28, hole=600)
    assert ev.P0 == pytest.approx(15196.1, rel=0.01)
    assert ev.P0 < _ev(16, M28).P0 * 0.72
