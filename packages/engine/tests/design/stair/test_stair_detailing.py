"""Escaleras — despiece (C.12.10–C.12.12): marcas, extensiones, anclaje y esquina entrante."""

import math
from dataclasses import replace

import pytest

from engine.design import DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.slab.cutoffs import BarMark
from engine.design.stair import BarSpacing, StairGeometry, StairInput, StairLoads, StairReinforcement

M21 = Materials(21, 420)
DMI = DesignOptions(dissipation=Dissipation.DMI)
LD4 = 420 / (2.1 * math.sqrt(21)) * 12.7  # C.12.2.2, #4, favorable: 554.3 mm


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


# Solo tramo inclinado (carga uniforme) de 3.0 m horizontales, h = 0.15.
FLIGHT = StairGeometry(0.30, 0.17, flight_m=3.0, h_m=0.15)
R = StairReinforcement(BarSpacing("#4", 200), BarSpacing("#3", 250), BarSpacing("#4", 200), BarSpacing("#4", 200))


def _top(ext_start, ext_end, L=3.0):
    return (BarMark("I1", "#4", "bottom", "@ 200 mm", -0.15, L + 0.15, "C.12.11.1"),
            BarMark("S1", "#4", "top", "@ 200 mm", -0.6, ext_start, "C.12.12"),
            BarMark("S2", "#4", "top", "@ 200 mm", L - ext_end, L + 0.6, "C.12.12"))


def test_empotrada_extension_superior_por_punto_de_inflexion():
    # Empotrada-empotrada con carga uniforme: M(x) = w(6Lx − 6x² − L²)/12 ⇒ inflexión x = L(1/2 − √3/6)
    # = 0.21132·3 = 0.6340 m. C.12.12.3: + max(d = 123.65, 12db = 152.4, ln/16 = 187.5) mm ⇒ 0.8215 m
    # C.12.12.2: ≥ ld = 554 mm ⇒ requerido 0.8215 m
    inp = StairInput(M21, FLIGHT, StairLoads(1.5, 3.0), start="fixed", end="fixed")
    ok = get("stair").check(inp, replace(R, marks=_top(0.85, 0.85)), None, DMI)
    c = by_id(ok, "stair.cutoff.top.start")
    req = 3.0 * (0.5 - math.sqrt(3) / 6) + 0.1875
    assert c.demand == pytest.approx(req, rel=2e-3)
    assert c.passes and by_id(ok, "stair.cutoff.top.end").passes
    # Barra superior corta (0.70 m) ⇒ no cumple
    bad = get("stair").check(inp, replace(R, marks=_top(0.70, 0.85)), None, DMI)
    assert not by_id(bad, "stair.cutoff.top.start").passes
    assert bad.status == "fail"
    # Empotrada: sin verificación C.12.11.3 (no es apoyo simple)
    assert not any(x.id.startswith("stair.anchorage") for x in ok.checks)


def test_anclaje_c12113_apoyo_simple():
    # wu: cosθ = 0.30/√(0.30² + 0.17²) = 0.87002; muro 24·0.15/cosθ = 4.1378; peldaños 24·0.17/2 = 2.04;
    # acabado 1.5·0.47/0.30 = 2.35 ⇒ D = 8.5278; wu = 1.2·8.5278 + 1.6·3 = 15.033 kN/m ⇒ Vu = R = 22.550 kN
    # #4 @ 200: As = 645, d = 123.65, a = 15.18 ⇒ Mn = 645·420·(123.65 − 7.59)/1e6 = 31.441 kN·m
    # 1.3·Mn/Vu = 1.3·31.441/22.550 = 1.8126 m ≥ ld = 554 mm
    inp = StairInput(M21, FLIGHT, StairLoads(1.5, 3.0))
    res = get("stair").check(inp, StairReinforcement(BarSpacing("#4", 200), BarSpacing("#3", 250)), None, DMI)
    c = by_id(res, "stair.anchorage.start")
    assert c.capacity == pytest.approx(1812.6, rel=2e-3)
    assert c.demand == pytest.approx(LD4, rel=1e-3)
    assert any("Despiece no verificado" in w for w in res.warnings)  # sin marcas


def test_design_genera_marcas_y_cruza_esquina_entrante():
    # E-1: tramo 2.8 m + descanso superior 1.2 m; quiebre entrante del intradós en x = 2.8 m.
    inp = StairInput(M21, StairGeometry(0.28, 0.175, flight_m=2.8, landing_top_m=1.2), StairLoads(1.5, 3.0))
    res = get("stair").design(inp, None, DMI)
    r = res.reinforcement.reinforcement
    marks = {m.mark: m for m in r.marks}
    assert set(marks) == {"I1", "I2", "T1"}
    ld = math.ceil(LD4 / 50 - 1e-9) * 0.05  # 0.60 m (#4)
    assert r.bottom.bar == "#4"
    assert marks["I1"].x_from_m == pytest.approx(-0.15)
    assert marks["I1"].x_to_m == pytest.approx(2.8 + ld)  # recta más allá del quiebre
    assert marks["I2"].x_from_m == pytest.approx(2.8 - ld)
    assert marks["I2"].x_to_m == pytest.approx(4.0 + 0.15)
    assert by_id(res, "stair.cutoff.kink").passes
    assert all(c.passes for c in res.checks)
    # Una sola barra doblada siguiendo la cara interior ⇒ no cumple
    bent = (BarMark("I1", "#4", "bottom", "@ 280 mm", -0.15, 4.15, "C.12.11.1"), marks["T1"])
    chk = get("stair").check(replace(inp, geometry=replace(inp.geometry, h_m=res.reinforcement.h_m)),
                             replace(r, marks=bent), None, DMI)
    assert not by_id(chk, "stair.cutoff.kink").passes


def test_design_extremo_integral_gancho_y_empresa_ln4():
    inp = StairInput(M21, FLIGHT, StairLoads(1.5, 3.0), start="integral")
    res = get("stair").design(inp, None, DMI)
    s1 = next(m for m in res.reinforcement.reinforcement.marks if m.mark == "S1")
    assert s1.hook_start and s1.x_to_m >= 0.25 * 3.0  # ≥ ln/4 [EMPRESA]
    assert by_id(res, "stair.cutoff.top.start").passes
    assert "stair.anchorage.start" in {c.id for c in res.checks}  # analizado articulado
