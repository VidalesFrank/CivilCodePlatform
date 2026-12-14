"""Esbeltez C.10.10: magnificación de momentos sin y con desplazamiento lateral."""

import pytest

import engine.design.column  # noqa: F401
from engine.design import Demand, DemandSet
from engine.design.column import ColumnGeometry, SlendernessInput
from engine.design.column.slenderness import evaluate
from engine.design.common import Materials

M28 = Materials(fc_MPa=28.0)
GEOM = ColumnGeometry.rect(300, 300, 4500)

# Cálculo a mano (300×300, lu = 4500, k = 1, βdns = 0.6):
#   r = 0.3·300 = 90 ⇒ k·lu/r = 50
#   Ec = 4700√28 = 24 870 MPa; Ig = 300⁴/12 = 6.75e8 mm⁴
#   EI = 0.4·Ec·Ig/1.6 = 4.1968e12 N·mm²; Pc = π²·EI/4500² = 2 045.5 kN; 0.75Pc = 1 534.1 kN
PC = 2045.4806


def _mc_point(res):
    return next(p for p in res.points if p.station.startswith("Mc"))


def test_curvatura_simple_magnifica():
    """M3 = 40 en ambos extremos con igual signo (curvatura simple): M1/M2 = +1 ⇒
    límite 34 − 12 = 22 < 50 ⇒ esbelta. Cm = 0.6 + 0.4 = 1.0;
    δns = 1/(1 − 600/1534.1) = 1.6423 ⇒ Mc3 = 65.69 kN·m.
    Eje 2 sin momento ⇒ M2,min = 600·(15 + 0.03·300) = 14.4 kN·m, Cm = 1 ⇒ Mc2 = 23.65 kN·m."""
    ds = DemandSet((Demand("G", 0.0, 600, M3=40), Demand("G", 4.5, 600, M3=40)))
    res = evaluate(GEOM, M28, ds, SlendernessInput())
    p = _mc_point(res)
    assert p.Mx == pytest.approx(65.6929, rel=1e-4)
    assert p.My == pytest.approx(23.6494, rel=1e-4)
    a3 = next(a for a in res.axes if a.axis == "3")
    assert a3.klu_r == pytest.approx(50.0)
    assert a3.Pc == pytest.approx(PC, rel=1e-5)
    stab = next(c for c in res.checks if c.id == "col.slenderness.stability_3")
    assert stab.value == pytest.approx(0.75 * PC / 600, rel=1e-5)


def test_doble_curvatura_no_magnifica():
    """M3 = +40 abajo, −40 arriba (doble curvatura): M1/M2 = −1 ⇒ límite min(46, 40) = 40 < 50,
    esbelta, pero Cm = 0.6 − 0.4 = 0.2 ⇒ δns = max(0.2/0.609, 1) = 1 ⇒ Mc3 = 40."""
    ds = DemandSet((Demand("G", 0.0, 600, M3=40), Demand("G", 4.5, 600, M3=-40)))
    res = evaluate(GEOM, M28, ds, SlendernessInput())
    assert _mc_point(res).Mx == pytest.approx(40.0)


def test_columna_corta_no_genera_punto_mc():
    """lu = 1 800: k·lu/r = 1800/90 = 20 ≤ 22 aun con curvatura simple (o momento nulo, que se
    toma conservadoramente como M1/M2 = 1) ⇒ se desprecia la esbeltez en ambos ejes."""
    ds = DemandSet((Demand("G", 0.0, 600, M3=40), Demand("G", 1.8, 600, M3=40)))
    res = evaluate(ColumnGeometry.rect(300, 300, 1800), M28, ds, SlendernessInput())
    assert not any(p.station.startswith("Mc") for p in res.points)
    assert not res.checks


def test_momento_nulo_se_trata_como_curvatura_simple():
    """lu = 2 000 ⇒ k·lu/r = 22.2. Eje 2 sin momento: M1/M2 := 1 ⇒ límite 22 < 22.2 ⇒ se
    magnifica M2,min = 600·(15 + 9)/1000 = 14.4 kN·m (C.10-17)."""
    ds = DemandSet((Demand("G", 0.0, 600, M3=40), Demand("G", 2.0, 600, M3=-20)))
    res = evaluate(ColumnGeometry.rect(300, 300, 2000), M28, ds, SlendernessInput())
    a2 = next(a for a in res.axes if a.axis == "2")
    assert a2.slender
    assert a2.M2min == pytest.approx(14.4)
    a3 = next(a for a in res.axes if a.axis == "3")
    assert not a3.slender  # doble curvatura: límite 34 + 6 = 40


def test_con_desplazamiento_lateral_Q():
    """Pórtico con desplazamiento, Q3 = 0.2 ⇒ δs = 1/(1 − 0.2) = 1.25 sobre la combinación sísmica:
    extremos 40·1.25 = 50 (curvatura simple) ⇒ Mc3 = 1.6423·50 = 82.12 kN·m.
    La combinación gravitacional no recibe δs."""
    ds = DemandSet((
        Demand("E", 0.0, 600, M3=40, seismic=True), Demand("E", 4.5, 600, M3=40, seismic=True),
        Demand("G", 0.0, 600, M3=40), Demand("G", 4.5, 600, M3=40),
    ))
    res = evaluate(GEOM, M28, ds, SlendernessInput(sway=True, Q3=0.2, Q2=0.0))
    mc = {p.combo: p for p in res.points if p.station.startswith("Mc")}
    assert mc["E"].Mx == pytest.approx(82.1161, rel=1e-4)
    assert mc["G"].Mx == pytest.approx(65.6929, rel=1e-4)
    ends_e = [p for p in res.points if p.combo == "E" and not p.station.startswith("Mc")]
    assert all(p.Mx == pytest.approx(50.0) for p in ends_e)


def test_sway_sin_q_ni_delta_es_error():
    with pytest.raises(ValueError):
        evaluate(GEOM, M28, DemandSet((Demand("E", 0, 100, seismic=True),)), SlendernessInput(sway=True))


def test_inestabilidad_falla():
    """Pu = 1 600 kN > 0.75·Pc = 1 534.1 kN ⇒ C/D = 1534.1/1600 = 0.959 < 1: falla."""
    ds = DemandSet((Demand("G", 0.0, 1600, M3=40), Demand("G", 4.5, 1600, M3=40)))
    res = evaluate(GEOM, M28, ds, SlendernessInput())
    stab = next(c for c in res.checks if c.id == "col.slenderness.stability_3")
    assert stab.value == pytest.approx(0.75 * PC / 1600, rel=1e-5)
    assert not stab.passes
