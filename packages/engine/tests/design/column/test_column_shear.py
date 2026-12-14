"""Cortante de columnas: Vc con carga axial y cortante por capacidad (Mpr) DES."""

import math

import pytest

import engine.design.column  # noqa: F401
from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.column import (
    ColumnGeometry,
    ColumnInput,
    ColumnReinforcement,
    JointBeamMoments,
    LongitudinalBars,
    TransverseBars,
)
from engine.design.common import Materials

M28 = Materials(fc_MPa=28.0)


def _by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def test_vc_con_carga_axial_C11_2_1_2():
    """400(t2)×600(t3), 10#6, estribo #3 con 3 ramas paralelas a y, s = 100 mm, rec. libre 40.
    Eje 2 (V2 en y): bw = 400, d = 600 − 40 − 9.5 − 19.1/2 = 540.95 mm, Ag = 240 000 mm².
    Nu = 1 500 kN: Vc = 0.17·(1 + 1.5e6/(14·240 000))·√28·400·540.95 = 281.54 kN (con Ag, no b·d: A2b).
    Vs = 3·71·420·540.95/100 = 483.93 kN; φVn = 0.75·765.48 = 574.11 kN; Vu = 250 ⇒ C/D = 2.296.
    (Combinación no sísmica ⇒ φ = 0.75.)"""
    geom = ColumnGeometry.rect(400, 600, 2600)
    reinf = ColumnReinforcement(LongitudinalBars("#6", n_x=3, n_y=4), TransverseBars("#3", 100, 100, 2, 3))
    ds = DemandSet((Demand("G", 0, 1500, V2=250, V3=10),))
    res = get("column").check(ColumnInput(geom, M28), reinf, ds, DesignOptions(dissipation=Dissipation.DES))
    c = _by_id(res, "col.shear.2")
    assert c.capacity == pytest.approx(574.106, rel=1e-4)
    assert c.value == pytest.approx(2.2964, rel=1e-4)


def _cap_case(beams=None):
    """400(t2)×600(t3), 3#8 arriba + 3#8 abajo (n_x = 3, n_y = 2) a 60 mm del borde
    (rec. libre 37.8 + #3 9.5 + #8/2 12.7), ln = 3.0 m, combinaciones sísmicas con Pu = 0."""
    geom = ColumnGeometry.rect(400, 600, 3000)
    reinf = ColumnReinforcement(LongitudinalBars("#8", n_x=3, n_y=2), TransverseBars("#3", 100, 150, 2, 3))
    ds = DemandSet((
        Demand("E", 0.0, 0.0, V2=100, M3=150, seismic=True),
        Demand("E", 3.0, 0.0, V2=100, M3=-150, seismic=True),
    ))
    inp = ColumnInput(geom, M28, beams_m3=beams)
    opts = DesignOptions(dissipation=Dissipation.DES, clear_cover_mm=37.8)
    return get("column").check(inp, reinf, ds, opts)


def test_cortante_por_capacidad_gobierna_mpr_a_mano():
    """Mpr a P = 0 con fs = 1.25·420 = 525 MPa, φ = 1 (cálculo a mano por equilibrio):
    T = 1530·525 = 803 250 N; c = 77.80 mm, a = 0.85c = 66.13 mm;
    f's = 600·(c − 60)/c − 0.85·28 = 137.3 − 23.8 = 113.5 MPa (barra dentro del bloque);
    Cc = 0.85·28·400·66.13 = 629 600 N; Cs = 1530·113.5 = 173 650 N (ΣF = 0 ✓).
    Mpr = Cc·(300 − a/2) + Cs·240 + T·240 = 168.06 + 41.68 + 192.78 = 402.5 kN·m.
    Ve = (402.5 + 402.5)/3.0 = 268.3 kN > Vu = 100 kN ⇒ gobierna la capacidad.
    Pu,min = 0 < Ag·f'c/20 = 336 kN y Ve sísmico = 100 % ⇒ Vc = 0 en lo (C.21.6.5.2).
    d = 600 − 37.8 − 9.5 − 12.7 = 540 mm; Vs(lo) = 3·71·420·540/100 = 483.08 kN;
    Vn = 483.08 > V@Mn ⇒ φ = 0.75; φVn = 362.3 kN ⇒ C/D = 362.3/268.3 = 1.350."""
    res = _cap_case()
    lo = _by_id(res, "col.shear.capacity_lo.2")
    assert lo.demand == pytest.approx(268.34, rel=0.01)
    assert "Vc = 0.0 kN" in lo.equation
    assert lo.capacity == pytest.approx(0.75 * 483.084, rel=1e-4)
    assert lo.value == pytest.approx(362.31 / 268.34, rel=0.01)
    # El cortante del análisis (100 kN) es mucho menor que Ve: la capacidad es la que gobierna
    assert _by_id(res, "col.shear.2").value > lo.value


def test_ve_limitado_por_mpr_de_vigas():
    """Con vigas que solo pueden entregar 150 (arriba) y 120 kN·m (abajo) a la columna:
    Ve = (150 + 120)/3.0 = 90 kN < Vu = 100 kN ⇒ Ve = max(90, 100) = 100 kN (C.21.6.5.1)."""
    res = _cap_case(JointBeamMoments(top_kNm=150, bottom_kNm=120))
    lo = _by_id(res, "col.shear.capacity_lo.2")
    assert lo.demand == pytest.approx(100.0)
    assert "Ve = (150.0 + 120.0)/3.000 = 90.0 kN" in lo.equation


def test_phi_060_cuando_vn_menor_que_v_mn():
    """C.9.3.4(a): con estribos escasos (#3, 2 ramas @ 150) Vn < V@Mn ⇒ φ = 0.60 en la
    combinación sísmica. Vs = 2·71·420·540/150 = 214.7 kN; Vc = 0 en lo ⇒ Vn = 214.7 kN,
    V@Mn = 2·Mn(fy)/ln > 214.7 (Mn ≈ 330 kN·m) ⇒ φVn = 0.60·214.7 = 128.8 kN."""
    geom = ColumnGeometry.rect(400, 600, 3000)
    reinf = ColumnReinforcement(LongitudinalBars("#8", n_x=3, n_y=2), TransverseBars("#3", 150, 150, 2, 2))
    ds = DemandSet((Demand("E", 0.0, 0.0, V2=100, M3=150, seismic=True),))
    res = get("column").check(ColumnInput(geom, M28), reinf, ds,
                              DesignOptions(dissipation=Dissipation.DES, clear_cover_mm=37.8))
    lo = _by_id(res, "col.shear.capacity_lo.2")
    assert "φ = 0.60" in lo.equation
    assert lo.capacity == pytest.approx(0.60 * 2 * 71 * 420 * 540 / 150 / 1e3, rel=1e-4)
    assert math.isfinite(lo.value)
