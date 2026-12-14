"""Confinamiento: lo con la luz libre real, so(hx), Ash, separación fuera de lo, espiral."""

import pytest

import engine.design.column  # noqa: F401
from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.column import (
    ColumnGeometry,
    ColumnInput,
    ColumnReinforcement,
    LongitudinalBars,
    TransverseBars,
    TransverseType,
)
from engine.design.common import Materials

M28 = Materials(fc_MPa=28.0)
DS = DemandSet((Demand("G", 0, 1200, V2=50, V3=30, M3=60, M2=30),))


def _by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def _res(ln, dis, tb, lb=LongitudinalBars("#6", n_x=3, n_y=4), t2=400, t3=600):
    geom = ColumnGeometry.rect(t2, t3, ln)
    return get("column").check(ColumnInput(geom, M28), ColumnReinforcement(lb, tb), DS,
                               DesignOptions(dissipation=dis))


def test_des_lo_so_ash_a_mano():
    """400(t2)×600(t3), 10#6 (3 por cara x, 4 por cara y), #3, rec. libre 40, ln = 4.2 m.

    lo = max(600, 4200/6 = 700, 450) = 700 mm (C.21.6.4.1; ARCO usaba ln = 2.3 m fijo: A4).
    Eje de barras a 40 + 9.5 + 9.55 = 59.05 mm ⇒ paso cara x = 281.9/2 = 140.95 mm,
    paso cara y = 481.9/3 = 160.63 mm. Ramas: cara x 2 (3 barras, alternas), cara y 3.
    hx = max(2·140.95, 2·160.63) = 321.3 mm ⇒ so(hx) = 100 + (350 − 321.3)/3 = 109.6 mm;
    so = min(400/4 = 100, 6·19.1 = 114.6, 109.6) = 100 mm.
    Ash (s = 100): Ag/Ach − 1 = 240 000/(320·520) − 1 = 0.44231
      bc = 320: max(0.3·100·320·28/420·0.44231 = 283.08, 0.09·100·320·28/420 = 192) = 283.08 mm²
      bc = 520: max(0.3·100·520·28/420·0.44231 = 460.0, 312) = 460.0 mm²
    Provisto: legs_y = 2 ⇒ 142 mm² (C/D 0.502); legs_x = 3 ⇒ 213 mm² (C/D 0.463).
    Fuera de lo: s ≤ min(6·19.1, 150) = 114.6 mm ⇒ s = 150 no cumple."""
    res = _res(4200, Dissipation.DES, TransverseBars("#3", 100, 150, legs_x=3, legs_y=2))
    lo = _by_id(res, "col.conf.lo")
    assert lo.demand == pytest.approx(700.0)
    assert lo.passes
    assert _by_id(res, "col.conf.s_lo").value == pytest.approx(100 / 100.0)
    assert _by_id(res, "col.conf.hx").value == pytest.approx(321.27 / 350, rel=1e-4)
    ash_x, ash_y = _by_id(res, "col.conf.ash_x"), _by_id(res, "col.conf.ash_y")
    assert ash_x.demand == pytest.approx(283.077, rel=1e-4)
    assert ash_x.value == pytest.approx(142 / 283.077, rel=1e-4)
    assert ash_y.demand == pytest.approx(460.0, rel=1e-4)
    assert not ash_x.passes and not ash_y.passes
    s_mid = _by_id(res, "col.conf.s_mid")
    assert s_mid.value == pytest.approx(150 / 114.6, rel=1e-4)
    assert not s_mid.passes
    assert _by_id(res, "col.ties.support_x").passes and _by_id(res, "col.ties.support_y").passes


def test_soporte_lateral_insuficiente():
    """Cara y con 4 barras exige 3 ramas (barras alternas, C.7.10.5.3): con 2 falla."""
    res = _res(3000, Dissipation.DES, TransverseBars("#3", 100, 100, legs_x=2, legs_y=2))
    c = _by_id(res, "col.ties.support_y")
    assert c.value == pytest.approx(2 / 3)
    assert not c.passes


def test_dmo_lo_y_so():
    """DMO, ln = 2.4 m: lo = max(600, 400, 500) = 600 mm (C.21.3.5.6(e)-(g));
    so = min(8·19.1 = 152.8, 16·9.5 = 152, 400/3 = 133.3, 150) = 133.3 mm (C.21.3.5.6(a)-(d)).
    hx ≤ 350 mm también en DMO (C.21.3.5.8): hx = 321.3 mm (mismo armado que el caso DES)."""
    res = _res(2400, Dissipation.DMO, TransverseBars("#3", 125, 150, legs_x=3, legs_y=2))
    assert _by_id(res, "col.conf.lo").demand == pytest.approx(600.0)
    assert _by_id(res, "col.conf.s_lo").value == pytest.approx(125 / (400 / 3), rel=1e-6)
    hx = _by_id(res, "col.conf.hx")
    assert hx.clause == "C.21.3.5.8"
    assert hx.value == pytest.approx(321.27 / 350, rel=1e-4)


def test_dmo_s_fuera_de_lo_dos_veces_s_lo():
    """C.21.3.5.11: fuera de lo s ≤ 2·s(lo), además de C.7.10.5.2 = min(16·19.1 = 305.6, 48·9.5 = 456,
    400) = 305.6 mm. Con s(lo) = 100 ⇒ límite = min(200, 305.6) = 200 mm: s = 250 NO cumple
    (C/D 1.25; con solo C.7.10.5.2 habría pasado). Con s(lo) = 125, s = 250 ≤ 250 sí cumple."""
    res = _res(2400, Dissipation.DMO, TransverseBars("#3", 100, 250, legs_x=3, legs_y=2))
    c = _by_id(res, "col.conf.s_mid")
    assert c.clause == "C.21.3.5.11, C.7.10.5.2"
    assert c.value == pytest.approx(250 / 200)
    assert not c.passes
    c2 = _by_id(_res(2400, Dissipation.DMO, TransverseBars("#3", 125, 250, legs_x=3, legs_y=2)), "col.conf.s_mid")
    assert c2.value == pytest.approx(1.0) and c2.passes


def test_espiral_des_a_mano():
    """Circular D = 500, espiral #3 @ 60 mm, rec. libre 40 ⇒ Dc = 420 mm.
    Ag/Ach − 1 = (500/420)² − 1 = 0.41723.
    ρs,req = max(0.45·0.41723·28/420 = 0.012517, 0.12·28/420 = 0.008) = 0.012517 (C.10-5, C.21-6).
    ρs = 4·71/(420·60) = 0.011270 ⇒ C/D = 0.900 < 1. Paso libre = 60 − 9.5 = 50.5 mm (25–75 ✓)."""
    geom = ColumnGeometry.circ(500, 3000)
    inp = ColumnInput(geom, M28, transverse_type=TransverseType.SPIRAL)
    reinf = ColumnReinforcement(LongitudinalBars("#6", n_circ=8), TransverseBars("#3", 60, 60))
    res = get("column").check(inp, reinf, DS, DesignOptions(dissipation=Dissipation.DES))
    sp = _by_id(res, "col.conf.spiral")
    assert sp.demand == pytest.approx(0.012517, rel=1e-3)
    assert sp.value == pytest.approx(0.011270 / 0.012517, rel=1e-3)
    assert _by_id(res, "col.conf.spiral_pitch_lo").passes
