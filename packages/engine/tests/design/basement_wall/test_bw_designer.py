"""Muro de sótano — design()/check(), matriz por nivel y regresiones de ARCO (D-8 … D-12)."""

import math

import pytest

from engine.design import DesignOptions, Dissipation, ElementType, get
from engine.design.basement_wall import (
    BasementWallGeometry,
    BasementWallInput,
    BasementWallReinforcement,
    FaceBars,
    SeismicEarth,
    SeismicMethod,
    SoilProfile,
    SpanReinforcement,
    Support,
    SupportKind,
    Surcharge,
    SurchargeKind,
)
from engine.design.common import Materials

S = SupportKind
REL = 1e-3
M21 = Materials(21, 420)
NO_EQ = SeismicEarth(0.0, SeismicMethod.WOOD)  # a_max = 0 explícito (zona sin aceleración: solo para aislar casos)


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def module():
    m = get("basement_wall")
    assert m.element_type == ElementType.BASEMENT_WALL and m.code == "NSR-10"
    return m


# Caso §7.2 de la metodología (voladizo H = 3 m, t = 0.30, Ka = 1/3 ⇒ aquí K0 = 1/3 dado, γ = 18, EH = 1.6)
CANT = BasementWallInput(
    BasementWallGeometry((Support(0, S.FIXED, "Cim"), Support(3.0, S.FREE, "Corona")), (0.30,)),
    SoilProfile(18, 3.0, K0=1 / 3), M21, (), None, NO_EQ, footing_thickness_m=0.5)


def test_cantilever_tension_on_soil_face_D8():
    # w(base) = 1.6·(1/3)·18·3 = 28.8 kPa ⇒ Mu(base) = w·H²/6 = 43.2 kN·m/m, Vu = w·H/2 = 43.2 kN/m.
    # Tracción FÍSICA en la cara del terreno (ARCO la asignaba a la cara exterior con rec 50 mm — D-8).
    r = module().design(CANT, None, DesignOptions(dissipation=Dissipation.DMO))
    flex = by_id(r, "bw.S1.flex.soil")
    assert flex.demand == pytest.approx(43.2, rel=REL)
    assert not any(c.id == "bw.S1.flex.interior" for c in r.checks)  # M+ = 0: sin chequeo de flexión
    sol = r.reinforcement.spans[0]
    # Cara del terreno: rec 75 mm ⇒ C.10.6.4: s ≤ 380 − 2.5·75 = 192.5 mm ⇒ s = 175 mm
    # d = 300 − 75 − 6.35 = 218.65; Rn = 43.2e6/(0.9·1000·218.65²) = 1.00399 MPa
    # ρ = 0.85·21/420·(1 − √(1 − 2·1.00399/17.85)) = 0.0024617 ⇒ As = 538.3 mm²/m ⇒ #4 @ 175 (737 mm²/m)
    assert (sol.soil.bar, sol.soil.spacing_m) == ("#4", 0.175)
    assert sol.soil.spacing_m * 1000 <= 380 - 2.5 * 75
    # Cortante: φVc = 0.75·0.17·√21·1000·218.65 = 127.75 kN/m ≥ 43.2
    sh = by_id(r, "bw.S1.shear")
    assert sh.capacity == pytest.approx(127.75, rel=REL) and sh.demand == pytest.approx(43.2, rel=REL)
    assert by_id(r, "bw.base.anchorage").passes  # gancho en zapata de 500 mm (C.12.5)
    assert all(c.passes for c in r.checks)


def test_cantilever_check_soil_face_capacity_hand_calc():
    # #4 @ 175 en la cara del terreno: As = 737.1; a = 737.1·420/(0.85·21·1000) = 17.34 mm
    # φMn = 0.9·737.1·420·(218.65 − 8.67)/1e6 = 58.50 kN·m/m ⇒ C/D = 58.50/43.2 = 1.354
    prov = BasementWallReinforcement((SpanReinforcement(0, 0.30, FaceBars("#4", 0.30), FaceBars("#4", 0.175),
                                                        FaceBars("#4", 0.30)),))
    r = module().check(CANT, prov, None, DesignOptions())
    c = by_id(r, "bw.S1.flex.soil")
    assert c.capacity == pytest.approx(58.50, rel=2e-3)
    assert c.value == pytest.approx(1.354, rel=2e-3)


def test_crack_control_soil_face():
    prov = BasementWallReinforcement((SpanReinforcement(0, 0.30, FaceBars("#4", 0.30), FaceBars("#5", 0.25),
                                                        FaceBars("#4", 0.30)),))
    r = module().check(CANT, prov, None, DesignOptions())
    assert not by_id(r, "bw.S1.crack.soil").passes  # 250 > 192.5 mm (C.10.6.4); ARCO permitía 200
    assert r.status == "fail"


def test_temperature_steel_verified_D10():
    # t = 0.40: C.14.3.3 ρh = 0.0020 ⇒ 800 mm²/m en total. ARCO ponía #4@20 fijo (645 mm²/m) sin verificar.
    g = BasementWallGeometry((Support(0, S.PINNED), Support(3.0, S.PINNED)), (0.40,))
    inp = BasementWallInput(g, SoilProfile(18, 3.0, phi_deg=30), M21, (), None, NO_EQ)
    prov = BasementWallReinforcement((SpanReinforcement(0, 0.40, FaceBars("#5", 0.20), FaceBars("#4", 0.30),
                                                        FaceBars("#4", 0.40)),))
    r = module().check(inp, prov, None, DesignOptions())
    c = by_id(r, "bw.S1.rho_h")
    assert c.capacity == pytest.approx(2 * 129 / 0.40) and c.demand == pytest.approx(800.0)
    assert not c.passes
    d = module().design(inp, None, DesignOptions())
    h = d.reinforcement.spans[0].horizontal
    assert 2 * h.area_mm2_per_m >= 800.0 - 1e-6
    assert all(c.passes for c in d.checks)


def test_wall_minimum_not_beam_minimum_D9():
    # C.14.3.2: ρv ≥ 0.0012 (barras ≤ #5, fy 420) sobre b·t, NO max(1.4/fy, 0.25√f'c/fy)·b·d.
    g = BasementWallGeometry((Support(0, S.PINNED), Support(3.0, S.PINNED)), (0.25,))
    inp = BasementWallInput(g, SoilProfile(18, 3.0, phi_deg=30), M21, (), None, NO_EQ)
    r = module().design(inp, None, DesignOptions())
    c = by_id(r, "bw.S1.rho_v")
    assert c.demand == pytest.approx(0.0012 * 1000 * 250)


# ------------------------------------------------------------------ sótano de dos niveles: diseño completo


def two_level(seismic=SeismicEarth(0.25, SeismicMethod.WOOD), sfrs=False):
    g = BasementWallGeometry((Support(0, S.FIXED, "Cim"), Support(3.0, S.PINNED, "N-1"),
                              Support(6.0, S.PINNED, "N0")), (0.25, 0.25))
    return BasementWallInput(g, SoilProfile(18, 6.0, phi_deg=30, gamma_sat_kN_m3=20), Materials(28, 420),
                             (Surcharge(10, SurchargeKind.LIVE),), 2.0, seismic, footing_thickness_m=0.6,
                             sfrs_member=sfrs)


@pytest.mark.parametrize("lvl", list(Dissipation))
def test_two_level_design_all_levels(lvl):
    r = module().design(two_level(), None, DesignOptions(dissipation=lvl))
    assert all(c.passes for c in r.checks), [c.id for c in r.checks if not c.passes]
    spans = r.reinforcement.spans
    assert len(spans) == 2
    # El tramo inferior (empotrado, Vu = 163.8 kN/m) exige más espesor: φVc(0.25) < Vu ⇒ design() lo aumenta
    assert spans[0].thickness_m > 0.25 and any("Espesor aumentado" in w for w in r.warnings)
    # Reacciones transmitidas a las losas (fuerza del muro sobre la losa, > 0 hacia el lado libre)
    labels = {x.label for x in r.reinforcement.reactions}
    assert labels == {"Cim", "N-1", "N0"}
    assert all(x.force_kN_m > 0 for x in r.reinforcement.reactions)
    assert r.reinforcement.lap_lengths_mm["S1.soil"] >= 300


def test_levels_identical_when_not_sfrs_and_differ_when_sfrs():
    res = {lvl: module().design(two_level(), None, DesignOptions(dissipation=lvl)) for lvl in Dissipation}
    assert res[Dissipation.DES].reinforcement.spans == res[Dissipation.DMI].reinforcement.spans
    sfrs = {lvl: module().design(two_level(sfrs=True), None, DesignOptions(dissipation=lvl)) for lvl in Dissipation}
    # DES y DMO: C.21.9.2.1 ρ ≥ 0.0025 en ambas direcciones; DMI: C.14.3 (0.0012 / 0.0020)
    for lvl, rho in ((Dissipation.DES, 0.0025), (Dissipation.DMO, 0.0025), (Dissipation.DMI, 0.0012)):
        t = sfrs[lvl].reinforcement.spans[1].thickness_m
        assert by_id(sfrs[lvl], "bw.S2.rho_v").demand == pytest.approx(rho * 1000 * t * 1000)
    assert any("engine.design.wall" in w for w in sfrs[Dissipation.DES].warnings)


def test_seismic_input_required_H68():
    with pytest.raises(ValueError, match="H.6.8"):
        module().design(two_level(seismic=None), None, DesignOptions())


def test_check_rejects_mismatched_thickness():
    inp = two_level()
    prov = BasementWallReinforcement(tuple(SpanReinforcement(i, 0.30, FaceBars("#5", 0.2), FaceBars("#5", 0.15),
                                                             FaceBars("#4", 0.25)) for i in range(2)))
    with pytest.raises(ValueError, match="espesor"):
        module().check(inp, prov, None, DesignOptions())


def test_deterministic():
    a = module().design(two_level(), None, DesignOptions())
    b = module().design(two_level(), None, DesignOptions())
    assert a == b
    assert math.isfinite(a.governing.value)
