"""Muros no estructurales — design()/check() de punta a punta, matriz por nivel y regresiones de ARCO."""

import pytest

from engine.design import DesignOptions, Dissipation, ElementType, get
from engine.design.nonstructural_wall import (
    AnchorSlab,
    Dowel,
    GroutFill,
    Installation,
    JointReinforcement,
    Masonry,
    NSWallInput,
    NSWallKind,
    NSWallReinforcement,
    NSWallSite,
    Panel,
    PanelReinforcement,
    PerformanceGrade,
    Separation,
    UseGroup,
)
from engine.design.nonstructural_wall.inputs import AnchorageType

REL = 1e-3
SITE_II = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=0.60, hn_m=10.0, use_group=UseGroup.II)
SITE_III = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=0.60, hn_m=10.0, use_group=UseGroup.III)
MAS = Masonry(t_m=0.12, fm_MPa=10.0, gamma_kN_m3=20.0, grout=GroutFill.NONE, t_eff_m=0.071)
SLAB = AnchorSlab(21.0, Installation.POST_INSTALLED, slab_thickness_mm=120.0)
PANELS = tuple(Panel(f"P{i + 1}", 2.5 * i, 2.5, 0.008) for i in range(4))


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def module():
    m = get("nonstructural_wall")
    assert m.element_type == ElementType.NONSTRUCTURAL_WALL and m.code == "NSR-10"
    return m


def partition(**kw):
    base = dict(site=SITE_II, masonry=MAS, kind=NSWallKind.PARTITION_FULL, panels=PANELS, anchor_slab=SLAB)
    base.update(kw)
    return NSWallInput(**base)


# ------------------------------------------------------------------ design() en los tres niveles


@pytest.mark.parametrize("lvl", list(Dissipation))
def test_partition_design_all_levels_pass(lvl):
    r = module().design(partition(), None, DesignOptions(dissipation=lvl))
    assert r.status in ("ok", "warn")
    assert all(c.passes for c in r.checks)
    sol = r.reinforcement
    assert sol.grade == PerformanceGrade.BUENO  # mínimo del grupo II (Tabla A.9.2-1)
    # La no reforzada no alcanza en esfuerzos admisibles (ft ≈ 0.36 > 0.17 MPa en el paño inferior):
    # design() propone refuerzo vertical en celdas inyectadas.
    for p in sol.panels:
        assert p.bar is not None and p.grout == GroutFill.REINFORCED_CELLS
        assert p.dowel is not None
    # Piso superior (Mu = 1.0): #3 @ 1.0 m (φReMn = 1.121 ≥ 1.0; @1.2 m da 0.934)
    top = sol.for_panel("P4")
    assert (top.bar, top.spacing_m) == ("#3", 1.0)
    # Estrategia A.9.4.1(a): holgura = ⌈0.008·2500/5⌉·5 = 20 mm
    assert sol.separation == Separation.SEPARATED and sol.gap_mm == 20.0


def test_flexure_check_matches_hand_calc():
    r = module().design(partition(), None, DesignOptions(dissipation=Dissipation.DMO))
    c = by_id(r, "ns.P4.flex[1.0E]")
    # Fp(P4) = 0.8·1/1.5·6 = 3.2 ⇒ Mu = 3.2·2.5/8 = 1.0 kN·m/m
    assert c.demand == pytest.approx(1.0, rel=REL)
    assert c.capacity == pytest.approx(1.12148, rel=REL)
    v = by_id(r, "ns.P4.shear[1.0E]")
    assert v.demand == pytest.approx(1.6, rel=REL)  # Vu = Fp/2


def test_level_axis_changes_anchor_rules_only_where_norm_says():
    opts = {lvl: DesignOptions(dissipation=lvl) for lvl in Dissipation}
    res = {lvl: module().design(partition(), None, o) for lvl, o in opts.items()}
    for lvl, r in res.items():
        eq = by_id(r, "ns.P1.anchor").equation
        assert ("×0.75" in eq) == (lvl in (Dissipation.DES, Dissipation.DMO))  # C-D.3.3 solo DMO/DES
    assert "C-D.3.3" in by_id(res[Dissipation.DES], "ns.P1.anchor").clause
    assert "C-D.3.3" not in by_id(res[Dissipation.DMI], "ns.P1.anchor").clause


def test_deterministic():
    a = module().design(partition(), None, DesignOptions())
    b = module().design(partition(), None, DesignOptions())
    assert a == b


# ------------------------------------------------------------------ grado de desempeño


def test_facade_superior_is_reinforced_with_ductile_anchor_and_3Fp():
    inp = NSWallInput(SITE_III, Masonry(0.15, 10.0, 20.0, GroutFill.NONE, t_eff_m=0.09), NSWallKind.FACADE,
                      (Panel("F1", 0.0, 2.5, 0.006),), SLAB)
    r = module().design(inp, None, DesignOptions(dissipation=Dissipation.DES))
    assert all(c.passes for c in r.checks)
    p = r.reinforcement.for_panel("F1")
    assert r.reinforcement.grade == PerformanceGrade.SUPERIOR
    assert p.bar is not None  # Tabla A.9.5-1: no reforzada no permitida en Superior
    assert p.joint is not None  # D.7.3: mampostería reforzada ⇒ refuerzo horizontal
    assert p.dowel.deep  # anclaje dúctil (hef/db > 8) exigido para Superior
    # Rp = 6: Fp = max(0.366667·1/6·Wp, 0.10·Wp), Wp = 20·0.15·2.5 = 7.5 ⇒ 0.75 kN/m (gobierna el mínimo)
    # Dovelas de fachada para 3.0·Fp (A.9.4.10): R = 3·0.75/2 = 1.125 kN/m
    assert by_id(r, "ns.F1.anchor").demand == pytest.approx(1.125, rel=REL)
    for cid in ("ns.F1.rho_v", "ns.F1.rho_h", "ns.F1.rho_sum"):
        assert by_id(r, cid).passes


def test_unreinforced_facade_not_permitted_superior():
    inp = NSWallInput(SITE_III, Masonry(0.15, 10.0, 20.0, GroutFill.NONE, t_eff_m=0.09), NSWallKind.FACADE,
                      (Panel("F1", 0.0, 2.5, 0.006),), SLAB)
    sol = NSWallReinforcement((PanelReinforcement("F1", GroutFill.NONE, dowel=Dowel("#3", 0.4, 100.0)),),
                              Separation.SEPARATED, 20.0)
    r = module().check(inp, sol, None, DesignOptions())
    assert not by_id(r, "ns.F1.permitted").passes
    assert r.status == "fail"


def test_grade_below_minimum_fails():
    inp = partition(site=SITE_III, grade=PerformanceGrade.BAJO)
    r = module().design(inp, None, DesignOptions())
    assert not by_id(r, "ns.grade").passes and r.status == "fail"


def test_anchor_type_below_required_fails():
    # Parapeto en grupo III (Superior) exige anclaje dúctil; dovela superficial (no dúctil) ⇒ falla.
    inp = NSWallInput(SITE_III, MAS, NSWallKind.PARAPET, (Panel("AT", 10.0, 1.0, 0.0),), SLAB)
    sol = NSWallReinforcement((PanelReinforcement("AT", GroutFill.REINFORCED_CELLS, "#4", 0.4,
                                                  Dowel("#4", 0.4, 100.0)),), Separation.SEPARATED, 0.0)
    r = module().check(inp, sol, None, DesignOptions())
    assert by_id(r, "ns.AT.anchor_type").value == 1.0 and not by_id(r, "ns.AT.anchor_type").passes


# ------------------------------------------------------------------ voladizos, viento


def test_parapet_cases_and_ap():
    # Parapeto en la cubierta (hx = 10 ⇒ ax = 0.8), h = 1 m, ap = 2.5, grupo II ⇒ Bueno ⇒ no dúctil (Rp 1.5).
    # Wp = 20·0.12·1 = 2.4; Fp = 0.8·2.5/1.5·2.4 = 3.2 kN/m. Carga lineal en la corona P = 1.0 kN/m (L).
    # 1.0E + 1.0L: Mu = 3.2·1/2 + 1.0·1 = 2.6; Vu = 4.2.  1.6L: Mu = 1.6, Vu = 1.6.
    # La losa de cubierta de 120 mm no desarrolla ganchos (ldh #3 = 209 mm): viga de borde de 300 mm.
    inp = NSWallInput(SITE_II, MAS, NSWallKind.PARAPET, (Panel("AT", 10.0, 1.0, 0.0, slab_thickness_mm=300.0),), SLAB,
                      top_line_load_kN_m=1.0)
    sol = NSWallReinforcement((PanelReinforcement("AT", GroutFill.REINFORCED_CELLS, "#4", 0.4,
                                                  Dowel("#4", 0.4, 100.0)),), Separation.SEPARATED, 0.0)
    r = module().check(inp, sol, None, DesignOptions())
    assert by_id(r, "ns.AT.flex[1.0E + 1.0L]").demand == pytest.approx(2.6, rel=REL)
    assert by_id(r, "ns.AT.shear[1.0E + 1.0L]").demand == pytest.approx(4.2, rel=REL)
    assert by_id(r, "ns.AT.flex[1.6L]").demand == pytest.approx(1.6, rel=REL)
    assert any("·2.5/1.5·" in t.equation for t in r.trace if "Fp" in t.title)  # ap y Rp reales (D-6)
    assert by_id(r, "ns.AT.dowel_dev").id  # desarrollo con gancho en la losa (C.12.5)
    d = module().design(inp, None, DesignOptions())
    assert all(c.passes for c in d.checks)
    p = d.reinforcement.for_panel("AT")
    from engine.design.common.rebar import bar

    assert bar(p.dowel.bar).area_mm2 >= bar(p.bar).area_mm2  # la dovela continúa la barra del voladizo


def test_parapet_on_thin_slab_cannot_develop_dowels():
    # Mismo parapeto anclado en losa de 120 mm: ningún gancho cabe (ldh ≥ 150 mm > 120 − 20) ⇒ design() lo
    # reporta en vez de "cumplir" (ARCO no verificaba el anclaje).
    inp = NSWallInput(SITE_II, MAS, NSWallKind.PARAPET, (Panel("AT", 10.0, 1.0, 0.0),), SLAB, top_line_load_kN_m=1.0)
    r = module().design(inp, None, DesignOptions())
    assert r.status == "fail" and any("no se encontró solución" in w for w in r.warnings)
    assert not by_id(r, "ns.AT.dowel_dev").passes


def test_cantilever_requires_slab_thickness():
    slab = AnchorSlab(21.0, Installation.POST_INSTALLED)
    inp = NSWallInput(SITE_II, MAS, NSWallKind.PARAPET, (Panel("AT", 10.0, 1.0, 0.0),), slab)
    sol = NSWallReinforcement((PanelReinforcement("AT", GroutFill.REINFORCED_CELLS, "#4", 0.4,
                                                  Dowel("#4", 0.4, 100.0)),), Separation.SEPARATED, 0.0)
    with pytest.raises(ValueError, match="slab_thickness_mm"):
        module().check(inp, sol, None, DesignOptions())


def test_facade_wind_governs_A954():
    # Fachada Bueno (grupo II), Rp = 1.5, P1: Fp = 0.366667·6/1.5 = 1.4667 kN/m; viento q = 1.0 kPa ⇒ Fw = 2.5
    # Fw > 0.7·Fp ⇒ caso 1.6W: Mu = 1.6·2.5·2.5/8 = 1.25; dovelas: 1.4·Fw/2 = 1.75 vs 3·Fp/2 = 2.2
    inp = NSWallInput(SITE_II, MAS, NSWallKind.FACADE, (Panel("F1", 0.0, 2.5, 0.006),), SLAB, wind_pressure_kPa=1.0)
    sol = NSWallReinforcement((PanelReinforcement("F1", GroutFill.REINFORCED_CELLS, "#4", 0.6,
                                                  Dowel("#4", 0.6, 100.0), JointReinforcement(5.0, 0.2)),),
                              Separation.SEPARATED, 20.0)
    r = module().check(inp, sol, None, DesignOptions())
    assert by_id(r, "ns.F1.flex[1.6W]").demand == pytest.approx(1.25, rel=REL)
    assert by_id(r, "ns.F1.anchor").demand == pytest.approx(2.2, rel=REL)


# ------------------------------------------------------------------ deriva (A.9.4.1, A.9.4.3, A.6.4)


def test_gap_and_structure_drift():
    inp = partition(panels=(Panel("P1", 0.0, 2.5, 0.012),))
    sol = NSWallReinforcement((PanelReinforcement("P1", GroutFill.REINFORCED_CELLS, "#4", 0.4,
                                                  Dowel("#4", 0.4, 100.0)),), Separation.SEPARATED, 15.0)
    r = module().check(inp, sol, None, DesignOptions())
    gap = by_id(r, "ns.P1.gap")
    assert gap.demand == pytest.approx(30.0) and not gap.passes  # Δ = 0.012·2500 = 30 mm > 15
    assert not by_id(r, "ns.P1.drift_a64").passes  # 1.2 % > 1.0 % (Tabla A.6.4-1)
    masonry_bldg = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=0.60, hn_m=10.0, use_group=UseGroup.II,
                              masonry_structure=True)
    assert masonry_bldg.drift_limit == 0.005


def test_attached_uses_drift_capacity():
    inp = partition(drift_capacity_ratio=0.010)
    r = module().design(inp, None, DesignOptions())
    assert r.reinforcement.separation == Separation.ATTACHED
    assert by_id(r, "ns.P1.drift_cap").passes


def test_confined_facade_requires_drift_capacity():
    site_i = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=0.60, hn_m=10.0, use_group=UseGroup.I)
    inp = NSWallInput(site_i, MAS, NSWallKind.FACADE_CONFINED, (Panel("F1", 0.0, 2.5, 0.006),), SLAB)
    with pytest.raises(ValueError, match="drift_capacity_ratio"):
        module().design(inp, None, DesignOptions())


def test_exemption_A913():
    site = NSWallSite(Aa=0.10, Av=0.10, Fa=1.0, I=1.0, Sa_g=0.25, hn_m=10.0, use_group=UseGroup.I)
    r = module().design(partition(site=site), None, DesignOptions())
    assert r.checks[0].id == "ns.exempt" and r.reinforcement is None


# ------------------------------------------------------------------ regresiones de ARCO


def test_arco_pdf_conclusion_not_fixed_D6():
    # ARCO concluía siempre "diseño adecuado". Aquí el veredicto sale de los checks: una partición no
    # reforzada sin inyectar falla en tracción por flexión y el resultado es "fail" con ese check gobernando.
    sol = NSWallReinforcement(tuple(PanelReinforcement(p.name, GroutFill.NONE, dowel=Dowel("#3", 0.6, 75.0))
                                    for p in PANELS), Separation.SEPARATED, 20.0)
    r = module().check(partition(), sol, None, DesignOptions())
    assert r.status == "fail"
    assert r.governing.id.startswith("ns.P4.flex_urm") and not r.governing.passes
    c = by_id(r, "ns.P1.flex_urm[1.0E]")
    assert c.demand == pytest.approx(0.356519, rel=REL)  # 0.381871 − 0.025352 MPa


def test_arco_shear_per_panel_not_global_D5():
    sol = NSWallReinforcement(tuple(PanelReinforcement(p.name, GroutFill.REINFORCED_CELLS, "#4", 0.4,
                                                       Dowel("#4", 0.4, 100.0)) for p in PANELS),
                              Separation.SEPARATED, 20.0)
    r = module().check(partition(), sol, None, DesignOptions())
    ids = {c.id for c in r.checks if ".shear[" in c.id}
    assert ids == {f"ns.P{i}.shear[1.0E]" for i in range(1, 5)}
    assert all(c.limit == pytest.approx(0.895) for c in r.checks if ".shear[" in c.id)  # umbral C/D


def test_arco_s_max_enforced():
    sol = NSWallReinforcement(tuple(PanelReinforcement(p.name, GroutFill.REINFORCED_CELLS, "#5", 1.6,
                                                       Dowel("#4", 0.4, 100.0)) for p in PANELS),
                              Separation.SEPARATED, 20.0)
    r = module().check(partition(), sol, None, DesignOptions())
    assert not by_id(r, "ns.P1.s_max").passes  # 1.6 m > 1.2 m (D.7.3.2(a)); ARCO no tenía s_max


def test_wet_anchorage_warns():
    sol = NSWallReinforcement(tuple(PanelReinforcement(p.name, GroutFill.REINFORCED_CELLS, "#4", 0.4)
                                    for p in PANELS), Separation.SEPARATED, 20.0)
    site_i = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=0.60, hn_m=10.0, use_group=UseGroup.I)
    r = module().check(partition(site=site_i), sol, None, DesignOptions())
    assert any("A.9.4.5" in w for w in r.warnings)
    assert by_id(r, "ns.P1.anchor_type").passes  # húmedo permitido para Bajo en divisorios
    assert AnchorageType.WET.Rp == 0.5
