"""Dados — verificaciones de los pilotes: geotecnia por pilote, carga lateral y sección (caso G4 de §7)."""

import pytest

from engine.design import Demand, DesignOptions
from engine.design.common import Materials
from engine.design.pile_cap import CapGeometry, PileCapInput, PileSlot, PileType, distribute
from engine.design.pile_cap.piles import geotech_checks, structural_checks

M21 = Materials(21, 420)
U = 0.895


def _inp(types, slots):
    return PileCapInput(CapGeometry.rectangle(2.8, 2.8, 0.8, 0.4), M21, slots, types, ("S",), ("U",),
                        include_weight=False)


def _sq(names=("B", "B", "B", "B")):
    xy = [(x, y) for x in (-0.9, 0.9) for y in (-0.9, 0.9)]
    return tuple(PileSlot(x, y, n) for (x, y), n in zip(xy, names, strict=True))


def test_regresion_arco_tipos_mezclados_cada_pilote_con_su_tipo():
    # ARCO evaluaba el agregado del dado con el tipo del PRIMER pilote. 1000 kN por pilote:
    # P1 tipo A (Qc = 800) ⇒ 0.80 (no cumple); los demás tipo B (Qc = 1500) ⇒ 1.50
    inp = _inp((PileType("A", 0.6, 800), PileType("B", 0.6, 1500)), _sq(("A", "B", "B", "B")))
    cs, _ = geotech_checks(inp, [distribute(inp, Demand("S", P=4000), 1.0)], U)
    vals = sorted(c.value for c in cs)
    assert vals[0] == pytest.approx(0.80) and not min(cs, key=lambda c: c.value).passes
    assert vals[1:] == pytest.approx([1.5, 1.5, 1.5])


def test_traccion_sin_capacidad_declarada_no_cumple():
    # Mx = +3000 ⇒ +y: 250 − 833.3 = −583.3 (tracción); Qt = 0 ⇒ C/D = 0 (ARCO: sentinela 0.01)
    inp = _inp((PileType("B", 0.6, 1500, 0.0),), _sq())
    cs, _ = geotech_checks(inp, [distribute(inp, Demand("S", P=1000, M2=3000), 1.0)], U)
    t = [c for c in cs if c.id.startswith("pile.geotech.tension")]
    assert len(t) == 2 and all(c.value == 0.0 and not c.passes for c in t)


def test_carga_lateral_ya_no_se_ignora():
    # NO EN ARCO (VX/VY ignorados). V = √(90² + 120²)/4 = 37.5 kN por pilote; Qlat = 60 ⇒ 1.60
    inp = _inp((PileType("B", 0.6, 1500, Qlat_allow_kN=60),), _sq())
    cs, w = geotech_checks(inp, [distribute(inp, Demand("S", P=2000, V2=90, V3=120), 1.0)], U)
    (lat,) = [c for c in cs if c.id.startswith("pile.geotech.lateral")]
    assert lat.demand == pytest.approx(37.5)
    assert lat.value == pytest.approx(1.6)
    # sin Qlat: se reporta como advertencia
    inp2 = _inp((PileType("B", 0.6, 1500),), _sq())
    cs2, w2 = geotech_checks(inp2, [distribute(inp2, Demand("S", P=2000, V2=90, V3=120), 1.0)], U)
    assert not [c for c in cs2 if "lateral" in c.id]
    assert any("37.5 kN/pilote" in x for x in w2)


def test_g4_seccion_del_pilote():
    # Ø0.60, f'c 21, 6#5: Ag = 282 743, Ast = 1194; φPn,max = 0.52·(0.85·21·281 549 + 420·1194)/1000 = 2874.1
    # Pu = 2000 ⇒ 1.437 ; φTn = 0.9·420·1194 = 451.3 ⇒ Tu = 200 ⇒ 2.257
    pt = PileType("G4", 0.6, 3000, 300, n_bars=6, bar="#5", transverse_kind="hoops")
    inp = _inp((pt,), _sq(("G4",) * 4))
    comp = [distribute(inp, Demand("U", P=8000), 0.0)]
    tens = [distribute(inp, Demand("U", P=-800), 0.0)]
    out = structural_checks(inp, comp, tens, DesignOptions())
    cs = {c.id: c for c in out.checks}
    ax = cs["pile[G4].pm.axial_max"]
    assert ax.capacity == pytest.approx(2874.1, rel=0.01)
    assert ax.value == pytest.approx(1.437, rel=0.01)
    assert cs["pile[G4].axial.tension"].value == pytest.approx(451.3 / 200, rel=1e-3)
    # ρ = 0.42 %: ARCO solo advertía contra el 1 % de columnas; aquí ρmin = 0.5 % (Tabla C.15.11-1, DES) no cumple
    assert not cs["pile[G4].long.rho_min"].passes
    assert any("sin refuerzo transversal" in w for w in out.warnings)


def test_momento_en_la_cabeza_por_carga_lateral():
    # Vu = 200/4 = 50 kN por pilote; Lf = 4 m ⇒ Mu = 50·4/2 = 100 kN·m (cabeza empotrada)
    base = dict(n_bars=8, bar="#6", transverse_bar="#4", pitch_mm=50, pitch_conf_mm=50)
    with_lf = PileType("L", 0.6, 3000, **base, fixity_depth_m=4.0)
    no_lf = PileType("L", 0.6, 3000, **base)
    res = {}
    for pt in (with_lf, no_lf):
        inp = _inp((pt,), _sq(("L",) * 4))
        rr = [distribute(inp, Demand("U", P=2000, V2=200), 0.0)]
        res[pt.fixity_depth_m] = structural_checks(inp, rr, rr, DesignOptions())
    c = {c.id: c for c in res[4.0].checks}["pile[L].pm.horizontal"]
    assert c.demand == pytest.approx(100.0)
    assert any("fixity_depth_m" in w for w in res[None].warnings)


def test_pilote_sin_refuerzo_no_cumple():
    inp = _inp((PileType("N", 0.6, 3000),), _sq(("N",) * 4))
    rr = [distribute(inp, Demand("U", P=2000), 0.0)]
    cs = structural_checks(inp, rr, rr, DesignOptions()).checks
    assert any(c.id == "pile[N].long.rho_min" and not c.passes for c in cs)
