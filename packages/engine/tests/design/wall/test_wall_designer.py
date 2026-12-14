"""design()/check() de muros de punta a punta — expectativas calculadas a mano (NSR-10 C.21.9)."""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, ElementType, get
from engine.design.common import Materials
from engine.design.wall import (
    BoundaryElement,
    EBMethod,
    Flange,
    StoryReinforcement,
    WallDemand,
    WallDesignInput,
    WallInputError,
    WallReinforcement,
    WallSection,
    WebReinforcement,
)

M28 = Materials(28.0, 420.0)
W = get("wall")
DES = DesignOptions()


def _by(res, id_, story=None, end=None):
    out = [c for c in res.checks if c.id == id_]
    if story:
        out = [c for c in out if f"[{story}]" in c.description]
    if end:
        out = [c for c in out if f"[{end}]" in c.description]
    return out


def _seis(P, V, M, story="", combo="E"):
    return [WallDemand(combo=f"{combo}+", P=P, V2=V, M3=M, seismic=True, story=story),
            WallDemand(combo=f"{combo}-", P=P, V2=V, M3=-M, seismic=True, story=story)]


def test_registered():
    assert W.element_type == ElementType.WALL and W.code == "NSR-10"


def test_squat_wall_design():
    """tw 200, lw 4000, hw 4 m ⇒ hw/lw = 1 ⇒ αc = 0.25; Vc = 1058.30 kN; Vu = 1500 kN, Mu = 1500 kN·m.
    V(Mn) = Vu·Mn/Mu ≫ Vn ⇒ φ = 0.60 (C.9.3.4a). ρt,req = (1500/0.60 − 1058.30)/(420·800000/1e3) = 0.004291.
    2 cortinas (1500 > 0.17√f'c·Acv = 719.6). Candidatos: #3@150 → 0.004733; #4@300 → 0.004300;
    #5@450 → 0.004422 ⇒ #4@300 (ρt = 0.0043). hw/lw ≤ 2 ⇒ ρl ≥ ρt ⇒ vertical #4@300.
    φVn = 0.60·(1058.30 + 0.0043·336000) = 0.60·2503.1 = 1501.9 ⇒ C/D = 1.0012."""
    inp = WallDesignInput("SQ", (WallSection("P1", 0, 4, 200, 4000),), M28, hw_m=4.0, delta_u_m=0.02,
                          eb_method=EBMethod.DISPLACEMENT)
    res = W.design(inp, DemandSet(tuple(_seis(1000, 1500, 1500))), DES)
    assert res.status == "ok"
    web = res.reinforcement.stories[0].web
    assert (web.curtains, web.horizontal_bar, web.horizontal_spacing_mm) == (2, "#4", 300.0)
    assert (web.vertical_bar, web.vertical_spacing_mm) == ("#4", 300.0)
    vn = _by(res, "W-SH-VN")[0]
    assert vn.value == pytest.approx(0.60 * (1058.30 + 0.0043 * 336000) / 1500, rel=1e-4)
    assert "αc = 0.250" in vn.equation
    assert _by(res, "W-RHO-LT")[0].passes
    # c_lim = 4000/(600·0.007) = 952.4 mm; c (Pu = 1000) ≈ 532 mm ⇒ no requiere EB
    assert all(c.passes and "no requiere" in c.note for c in _by(res, "W-EB-DEF"))
    assert res.reinforcement.stories[0].end_neg is None
    # horizontal termina sin EB y Vu ≥ 0.083√f'c·Acv ⇒ gancho (C.21.9.6.5b)
    assert web.horizontal_hooked


def test_slender_wall_requires_eb_by_displacement():
    """tw 250, lw 4000, hw 30 m (dos pisos de 3 m modelados): αc = 0.17, Vc = 899.56 kN.
    Vu = 1200: ρt = 0.0025 (mínimo) ⇒ #3@225 2 cortinas (ρ = 2·71/(225·250) = 0.0025244);
    φVn/Vu = 0.75·(899.56 + 0.0025244·420000)/1200 = 1.2249.
    δu = 0.285 ⇒ c_lim = 701.75 mm (R3); Pu = 3000 ⇒ c > c_lim ⇒ EB especial.
    L ≥ max(c − 400, c/2); extensión ≥ max(lw, Mu/4Vu) = max(4.0, 9000/4800 = 1.875) = 4.0 m."""
    secs = (WallSection("P1", 0, 3, 250, 4000), WallSection("P2", 3, 6, 250, 4000))
    inp = WallDesignInput("SL", secs, M28, hw_m=30.0, delta_u_m=0.285, eb_method=EBMethod.DISPLACEMENT)
    ds = _seis(3000, 1200, 9000, "P1") + _seis(2400, 960, 7200, "P2")
    res = W.design(inp, DemandSet(tuple(ds)), DES)
    assert res.status == "ok", [c for c in res.checks if not c.passes]
    web = res.reinforcement.stories[0].web
    assert (web.curtains, web.horizontal_bar, web.horizontal_spacing_mm) == (2, "#3", 225.0)
    vn = _by(res, "W-SH-VN", "P1")[0]
    assert "αc = 0.170" in vn.equation
    assert vn.value == pytest.approx(0.75 * (899.56 + 2 * 71 / (225 * 250) * 420000) / 1200, rel=1e-4)
    for e in ("neg", "pos"):
        d = _by(res, "W-EB-DEF", "P1", e)[0]
        assert d.value > 1.0 and "requiere EB especial — colocado" in d.note
        c = d.value * 701.754
        lh = _by(res, "W-EB-LH", "P1", e)[0]
        assert lh.demand == pytest.approx(max(c - 400, c / 2), rel=2e-3)
        lv = _by(res, "W-EB-LV", end=e)[0]
        assert lv.demand == pytest.approx(4.0)
        assert lv.capacity == pytest.approx(6.0)  # ambos pisos con EB especial
    for r in res.reinforcement.stories:
        assert r.end_neg.special and r.end_pos.special
        assert r.end_neg.length_mm % 50 == 0
    assert res.reinforcement.support_extension_mm == 300.0  # termina en zapata (C.21.9.6.4d)
    # el EB tiene confinamiento en ambas direcciones
    assert _by(res, "W-EB-ASH-L", "P1") and _by(res, "W-EB-ASH-T", "P1")


def test_stress_method_with_discontinuation():
    """σ = P/Ag + 6M/(tw·lw²) con tw 250, lw 4000 (Ag 1e6, M·y/I = M[kN·m]·1.5e-3 MPa):
    P1 (3000, 9000): 3 + 13.5 = 16.5 MPa > 5.6 ⇒ requiere (ratio 2.946)
    P2 (2000, 3000): 2 + 4.5 = 6.5 > 5.6 ⇒ requiere (1.161)
    P3 (1500, 2000): 1.5 + 3.0 = 4.5 ∈ [4.2, 5.6] ⇒ continúa (no se descontinúa, σ ≥ 0.15f'c)
    P4 (1000, 1000): 1.0 + 1.5 = 2.5 < 4.2 ⇒ se descontinúa."""
    secs = tuple(WallSection(f"P{i + 1}", 3 * i, 3 * (i + 1), 250, 4000) for i in range(4))
    inp = WallDesignInput("ST", secs, M28, hw_m=12.0, eb_method=EBMethod.STRESS)
    loads = {"P1": (3000, 9000), "P2": (2000, 3000), "P3": (1500, 2000), "P4": (1000, 1000)}
    ds = [d for k, (P, M) in loads.items() for d in _seis(P, 200, M, k)]
    res = W.design(inp, DemandSet(tuple(ds)), DES)
    assert res.status == "ok", [c for c in res.checks if not c.passes]
    esf = {k: _by(res, "W-EB-ESF", k, "pos")[0] for k in loads}
    assert esf["P1"].value == pytest.approx(16.5 / 5.6)
    assert esf["P2"].value == pytest.approx(6.5 / 5.6)
    assert esf["P3"].value == pytest.approx(4.5 / 5.6)
    special = {r.story: (r.end_pos is not None and r.end_pos.special) for r in res.reinforcement.stories}
    assert special == {"P1": True, "P2": True, "P3": True, "P4": False}
    assert "requiere EB especial" in esf["P3"].note and "no requiere" in esf["P4"].note


def test_wall_not_requiring_boundary_elements():
    """tw 250, lw 4000, hw 30: P 800, M 1500, V 300; δu 0.1 ⇒ δu/hw = 0.0033 < 0.007 ⇒ c_lim = 952 mm.
    σ = 0.8 + 2.25 = 3.05 < 5.6. Vu = 300 ≤ 0.083√f'c·Acv = 439 ⇒ mínimos C.14.3 (0.0012 / 0.0020), 1 cortina:
    horizontal #3@125 → 0.002272, #4@250 → 0.002064, #5@375 → 0.002123 ⇒ #4@250;
    vertical #3@225 → 0.001262, #4@425 → 0.0012141, #5@450 → 0.001769 ⇒ #4@425."""
    inp = WallDesignInput("NB", (WallSection("P1", 0, 3, 250, 4000),), M28, hw_m=30.0, delta_u_m=0.1)
    res = W.design(inp, DemandSet(tuple(_seis(800, 300, 1500))), DES)
    assert res.status == "ok"
    r = res.reinforcement.stories[0]
    assert (r.web.curtains, r.web.horizontal_bar, r.web.horizontal_spacing_mm) == (1, "#4", 250.0)
    assert (r.web.vertical_bar, r.web.vertical_spacing_mm) == ("#4", 425.0)
    assert not any(e is not None and e.special for e in (r.end_neg, r.end_pos))
    assert all("no requiere" in c.note for c in _by(res, "W-EB-DEF") + _by(res, "W-EB-ESF"))
    assert _by(res, "W-EB-ESF", end="pos")[0].value == pytest.approx(3.05 / 5.6)


def test_flanged_wall_design_and_eb_includes_flange():
    """T: alma 250×4000, aleta 1500×250 en +y. EB por esfuerzos en la punta del alma (−y) y P-M con el núcleo
    poligonal; si la aleta requiere EB, su longitud ≥ tf + 300 = 550 mm (C.21.9.6.4b)."""
    s = WallSection("P1", 0, 3, 250, 4000, flange_pos=Flange(1500, 250))
    inp = WallDesignInput("T", (s,), M28, hw_m=30.0, eb_method=EBMethod.STRESS)
    res = W.design(inp, DemandSet(tuple(_seis(4000, 600, 9000))), DES)
    assert res.status == "ok", [c for c in res.checks if not c.passes]
    r = res.reinforcement.stories[0]
    # la punta del alma (sin aleta) tiene mayor esfuerzo que la aleta bajo |M| igual
    s_neg = _by(res, "W-EB-ESF", end="neg")[0].value
    s_pos = _by(res, "W-EB-ESF", end="pos")[0].value
    assert s_neg > s_pos
    assert r.end_neg is not None and r.end_neg.special
    if r.end_pos is not None and r.end_pos.special:
        assert r.end_pos.length_mm >= 550
    assert _by(res, "W-FLX-DI")[0].value >= DES.umbral_cd


def test_failing_wall_check():
    """Muro de 200×3000 con malla mínima y demandas excesivas: falla P-M, cortante y EB no colocado.
    ρt = 71/(450·200) = 0.000789 ⇒ Vn = 0.17·5.2915·600000/1e3 + 0.000789·420·600 = 539.7 + 198.8 = 738.5 kN,
    menor que V(Mn) = Vu·Mn/Mu ⇒ φ = 0.60 (C.9.3.4a).
    Tope: φ·0.83√f'c·Acv = 0.60·0.83·5.2915·600000/1e3 = 1581.1 kN < Vu = 3000."""
    inp = WallDesignInput("F", (WallSection("P1", 0, 3, 200, 3000),), M28, hw_m=30.0, delta_u_m=0.3)
    web = WebReinforcement(1, "#3", 450, "#3", 450)
    prov = WallReinforcement((StoryReinforcement("P1", web),))
    res = W.check(inp, prov, DemandSet(tuple(_seis(8000, 3000, 12000))), DES)
    assert res.status == "fail"
    failed = {c.id for c in res.checks if not c.passes}
    assert {"W-FLX-DI", "W-SH-VN", "W-SH-MAX", "W-RHO-L", "W-RHO-T", "W-CURT", "W-EB-DEF", "W-EB-LH"} <= failed
    assert "C.9.3.4(a)" in _by(res, "W-SH-VN")[0].clause
    assert _by(res, "W-SH-MAX")[0].capacity == pytest.approx(0.60 * 0.83 * 28**0.5 * 600000 / 1e3, rel=1e-4)
    assert _by(res, "W-SH-VN")[0].capacity == pytest.approx(0.60 * (539.69 + 71 / (450 * 200) * 420 * 600), rel=1e-3)
    assert res.governing is not None and not res.governing.passes


def test_check_given_reinforcement_passes():
    """check() reproduce el resultado de design() con el mismo refuerzo."""
    inp = WallDesignInput("C", (WallSection("P1", 0, 3, 250, 4000),), M28, hw_m=30.0, delta_u_m=0.285)
    ds = DemandSet(tuple(_seis(3000, 1200, 9000)))
    d = W.design(inp, ds, DES)
    c = W.check(inp, d.reinforcement, ds, DES)
    assert [x.value for x in c.checks] == pytest.approx([x.value for x in d.checks])
    # quitar los EB especiales ⇒ falla por EB requerido no colocado
    r = d.reinforcement.stories[0]
    bad = WallReinforcement((StoryReinforcement("P1", r.web, None, None),), 300.0)
    res = W.check(inp, bad, ds, DES)
    assert res.status == "fail"
    assert any(x.id == "W-EB-DEF" and not x.passes for x in res.checks)


def test_alr_r13():
    """R13: 6000/(28·250·4000/1e3) = 0.2143 ≤ 0.35 (criterio de empresa, ratio)."""
    inp = WallDesignInput("A", (WallSection("P1", 0, 3, 250, 4000),), M28, hw_m=3.0, eb_method=EBMethod.STRESS)
    res = W.design(inp, DemandSet(tuple(_seis(6000, 300, 100))), DES)
    alr = _by(res, "W-ALR")[0]
    assert alr.kind == "ratio" and alr.limit == 0.35
    assert alr.value == pytest.approx(0.2143, rel=1e-3)
    lim = W.design(inp, DemandSet(tuple(_seis(6000, 300, 100))), DesignOptions(company={"wall_alr_limit": 0.20}))
    assert not _by(lim, "W-ALR")[0].passes


def test_dmi_has_no_special_boundary_checks():
    inp = WallDesignInput("D", (WallSection("P1", 0, 3, 200, 3000),), M28, hw_m=9.0)
    res = W.design(inp, DemandSet(tuple(_seis(1500, 400, 2000))), DesignOptions(dissipation=Dissipation.DMI))
    assert res.status in ("ok", "warn")
    assert not any(c.id.startswith("W-EB-DEF") or c.id.startswith("W-EB-ESF") for c in res.checks)
    assert "C.11.9" in _by(res, "W-SH-VN")[0].clause


def test_missing_demands_raise():
    secs = (WallSection("P1", 0, 3, 250, 4000), WallSection("P2", 3, 6, 250, 4000))
    inp = WallDesignInput("X", secs, M28, hw_m=6.0, eb_method=EBMethod.STRESS)
    with pytest.raises(WallInputError, match="sin demandas"):
        W.design(inp, DemandSet(tuple(_seis(1000, 100, 100, "P1"))), DES)
    with pytest.raises(WallInputError, match="sin piso"):
        W.design(inp, DemandSet((Demand("E", P=1.0),)), DES)
    with pytest.raises(WallInputError, match="sin demandas"):
        W.design(inp, DemandSet(()), DES)


def test_delta_u_required_for_displacement_method():
    inp = WallDesignInput("X", (WallSection("P1", 0, 3, 250, 4000),), M28, hw_m=30.0)
    with pytest.raises(WallInputError, match="δu"):
        W.design(inp, DemandSet(tuple(_seis(1000, 100, 100))), DES)


def test_hw_must_be_total_height():
    with pytest.raises(WallInputError, match="altura total"):
        WallDesignInput("X", (WallSection("P1", 0, 3, 250, 4000), WallSection("P2", 3, 6, 250, 4000)),
                        M28, hw_m=3.0)
