"""Dados — reparto rígido biaxial a los pilotes (casos G1–G3 de 04_pilas_pilotes.md §7).

Convención: acciones de la columna sobre el dado, mano derecha (Mx > 0 comprime −y, My > 0
comprime +x). ARCO recibía reacciones de ETABS: su MX = +2000 (que comprimía +y) es aquí
Mx = −2000; su MY > 0 (que comprimía +x) es My > 0.
"""

import pytest

from engine.design import Demand
from engine.design.common import Materials
from engine.design.pile_cap import CapGeometry, PileCapInput, PileSlot, PileType, distribute, group_props

M21 = Materials(21, 420)
PT = PileType("P", 0.6, 2000, 500)
SQ4 = tuple(PileSlot(x, y, "P") for x in (-0.9, 0.9) for y in (-0.9, 0.9))  # (−,−), (−,+), (+,−), (+,+)


def _inp(piles=SQ4, col=(0.0, 0.0), h=0.8, weight=False, Df=None, B=2.6):
    g = CapGeometry.rectangle(B, B, h, 0.4, col_x_m=col[0], col_y_m=col[1])
    return PileCapInput(g, M21, piles, (PT,), ("S",), ("U",), include_weight=weight, Df_m=Df)


def test_g1_momento_uniaxial():
    # Svv = 4·0.81 = 3.24; b = 2000/3.24 = 617.28 ⇒ +y: 25 + 555.56 = 580.56 ; −y: −530.56
    r = distribute(_inp(), Demand("U", P=100, M2=-2000), 0.0).R
    assert r[1] == pytest.approx(580.556, rel=1e-5) and r[3] == pytest.approx(580.556, rel=1e-5)
    assert r[0] == pytest.approx(-530.556, rel=1e-5)


def test_g2_biaxial():
    # a = 150/3.24 = 46.296, b = 200/3.24 = 61.728
    r = distribute(_inp(), Demand("U", P=4000, M2=-200, M3=150), 0.0).R
    assert r[3] == pytest.approx(1097.22, rel=1e-5)  # (+0.9, +0.9)
    assert r[1] == pytest.approx(1013.89, rel=1e-5)  # (−0.9, +0.9)
    assert r[2] == pytest.approx(986.11, rel=1e-5)  # (+0.9, −0.9)
    assert r[0] == pytest.approx(902.78, rel=1e-5)  # (−0.9, −0.9)


def test_g3_grupo_asimetrico_tensor_completo():
    # centroide (0.5, 0.5); Suu = Svv = 1.5, Suv = −0.75, det = 1.6875; a = 266.67, b = 133.33 ⇒ [100, 500, 300]
    piles = (PileSlot(0, 0, "P"), PileSlot(1.5, 0, "P"), PileSlot(0, 1.5, "P"))
    inp = _inp(piles, col=(0.5, 0.5), B=4.0)
    gp = group_props(inp)
    assert gp.Suv == pytest.approx(-0.75)
    r = distribute(inp, Demand("U", P=900, M3=300), 0.0).R
    assert r == pytest.approx((100.0, 500.0, 300.0), rel=1e-6)
    assert sum(r) == pytest.approx(900)


def test_excentricidad_columna_grupo():
    # NO EN ARCO. P = 1000 en x = 0.30 ⇒ Su = 300 ⇒ a = 300/3.24 = 92.59 ⇒ 250 ± 83.33
    r = distribute(_inp(col=(0.3, 0.0)), Demand("U", P=1000), 0.0).R
    assert r[3] == pytest.approx(333.333, rel=1e-5) and r[0] == pytest.approx(166.667, rel=1e-5)


def test_cortante_en_la_cara_superior_genera_momento_en_la_cabeza():
    # NO EN ARCO (VX, VY ignorados). Vx = 100 a h = 0.8 ⇒ ΔMy = 80 ⇒ a = 24.69 ⇒ ±22.22 en x
    r = distribute(_inp(), Demand("U", P=1000, V2=100), 0.0).R
    assert r[3] - 250 == pytest.approx(22.222, rel=1e-4)
    # Vy = 100 ⇒ ΔMx = −80 ⇒ comprime +y
    r = distribute(_inp(), Demand("U", P=1000, V3=100), 0.0).R
    assert r[1] - 250 == pytest.approx(22.222, rel=1e-4)


def test_peso_del_dado_y_relleno():
    # W = 24·6.76·0.8 + 18·6.76·(1.5 − 0.8) = 129.79 + 85.18 = 214.97 ⇒ +53.74 por pilote (×1.0)
    r = distribute(_inp(weight=True, Df=1.5), Demand("S", P=1000), 1.0).R
    assert r[0] == pytest.approx(250 + 214.968 / 4, rel=1e-5)
    r9 = distribute(_inp(weight=True, Df=1.5), Demand("U", P=1000), 0.9).R
    assert r9[0] == pytest.approx(250 + 0.9 * 214.968 / 4, rel=1e-5)


def test_pilotes_alineados_reportan_momento_no_resistido():
    piles = (PileSlot(-0.9, 0, "P"), PileSlot(0.9, 0, "P"))
    res = distribute(_inp(piles), Demand("U", P=1000, M2=300, M3=200), 0.0)
    assert res.R[1] == pytest.approx(500 + 200 / 1.62 * 0.9, rel=1e-6)
    assert res.unresisted_kNm == pytest.approx(300.0, rel=1e-6)
