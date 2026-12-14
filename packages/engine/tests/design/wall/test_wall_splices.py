"""Empalmes del refuerzo de muros por nivel (03_muros.md §12) — valores a mano.

ld (C.12.2.2, condición favorable, f'c 28 ⇒ √f'c = 5.2915, fy 420):
  #5: 420·15.9/(2.1·5.2915) = 600.96 mm      #8: 420·25.4/(1.7·5.2915) = 1185.9 mm
  #4 horizontal (barra superior ψt = 1.3): 1.3·420·12.7/(2.1·5.2915) = 624.0 mm
Traslapo clase B (C.12.15.1) = 1.3·(factor·ld); factor 1.25 en zona de fluencia (C.21.9.2.4c) DES/DMO.
"""

import math

import pytest

from engine.design import DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials, bar
from engine.design.wall import (
    SpliceDetail,
    SpliceType,
    StoryReinforcement,
    WallDemand,
    WallDesignInput,
    WallReinforcement,
    WallSection,
    WebReinforcement,
)
from engine.design.wall.levels import level_rules
from engine.design.wall.splices import lap_required, yield_zone_height

M28 = Materials(28.0, 420.0)
DES, DMO, DMI = Dissipation.DES, Dissipation.DMO, Dissipation.DMI
W = get("wall")
SQ = math.sqrt(28.0)


def _ld_hand(b: str, top: bool = False) -> float:
    bb = bar(b)
    k = 2.1 if bb.number <= 6 else 1.7
    return max((1.3 if top else 1.0) * 420.0 / (k * SQ) * bb.db_mm, 300.0)


def test_ld_hand_values():
    assert _ld_hand("#5") == pytest.approx(600.96, rel=1e-4)
    assert _ld_hand("#8") == pytest.approx(1185.9, rel=1e-4)
    assert _ld_hand("#4", top=True) == pytest.approx(624.0, rel=1e-3)


@pytest.mark.parametrize("level, zone, b, expected", [
    (DES, True, "#5", 1.3 * 1.25 * 600.96),  # 976.6 mm
    (DMO, True, "#5", 1.3 * 1.25 * 600.96),  # factor DMO 1.25 (C.21.4.4 → C.21.9.2.4(c))
    (DMI, True, "#5", 1.3 * 600.96),  # 781.2 mm: C.12.15 sin factor
    (DES, False, "#5", 1.3 * 600.96),
    (DMO, False, "#5", 1.3 * 600.96),
    (DES, True, "#8", 1.3 * 1.25 * 1185.9),  # 1927.1 mm
    (DMI, True, "#8", 1.3 * 1185.9),  # 1541.7 mm
])
def test_vertical_lap_by_level(level, zone, b, expected):
    r = lap_required(bar(b), M28, level_rules(level), in_yield_zone=zone, longitudinal=True)
    assert r.value == pytest.approx(expected, rel=1e-3)


@pytest.mark.parametrize("level", [DES, DMO, DMI])
def test_horizontal_lap_same_all_levels(level):
    """El factor 1.25 es solo para el longitudinal: horizontal #4 = 1.3·624.0 = 811.2 mm en los tres niveles."""
    r = lap_required(bar("#4"), M28, level_rules(level), in_yield_zone=True, longitudinal=False)
    assert r.value == pytest.approx(1.3 * 624.0, rel=1e-3)


def test_dmo_factor_configurable():
    lr = level_rules(DesignOptions(dissipation=DMO, company={"wall_dmo_ld_factor": 1.0}))
    assert lap_required(bar("#5"), M28, lr, in_yield_zone=True, longitudinal=True).value == \
        pytest.approx(1.3 * 600.96, rel=1e-3)


def test_yield_zone_height():
    # max(lw = 4000, Mu/4Vu = 9000/4800 = 1875) = 4000; max(4000, 9000/(4·500) = 4500) = 4500
    assert yield_zone_height(4000, 9000, 1200).value == pytest.approx(4000)
    assert yield_zone_height(4000, 9000, 500).value == pytest.approx(4500)


def _three_story():
    secs = tuple(WallSection(f"P{i + 1}", 3 * i, 3 * (i + 1), 250, 4000) for i in range(3))
    inp = WallDesignInput("S", secs, M28, hw_m=30.0, delta_u_m=0.05)
    ds = []
    for i, s in enumerate(secs):
        k = 1 - i / 3
        ds += [WallDemand(combo=f"E{g}", P=2000 * k, V2=1000 * k, M3=g * 3000 * k, seismic=True, story=s.story)
               for g in (1, -1)]
    return inp, DemandSet(tuple(ds))


@pytest.mark.parametrize("level, in_zone", [
    # zona = max(4000, 3000/(4·1000) = 750) = 4.0 m: empalmes en la base de P1 (z 0) y P2 (z 3) dentro; P3 (z 6) fuera
    (DES, {"P1": True, "P2": True, "P3": False}),
    (DMO, {"P1": True, "P2": True, "P3": False}),
    (DMI, {"P1": False, "P2": False, "P3": False}),  # DMI sin zona de fluencia (C.12.15)
])
def test_design_proposes_laps_by_level(level, in_zone):
    inp, ds = _three_story()
    res = W.design(inp, ds, DesignOptions(dissipation=level))
    k = level_rules(level).ld_yield_factor
    for r in res.reinforcement.stories:
        f = k if in_zone[r.story] else 1.0
        need = 1.3 * f * _ld_hand(r.web.vertical_bar)
        assert r.splices.web_vertical_lap_mm == math.ceil(need / 50 - 1e-9) * 50
        assert r.splices.horizontal_lap_mm == math.ceil(1.3 * _ld_hand(r.web.horizontal_bar, top=True) / 50 - 1e-9) * 50
        ck = [c for c in res.checks if c.id == "W-SPL-V" and f"[{r.story}]" in c.description][0]
        assert ck.passes and ck.demand == pytest.approx(need, rel=1e-3)
        assert ("en zona de fluencia" in ck.description) == in_zone[r.story]


def _check_with(level, splice: SpliceDetail, story_z=(0, 3)):
    s = WallSection("P1", story_z[0], story_z[1], 250, 4000)
    inp = WallDesignInput("M", (s,), M28, hw_m=30.0, delta_u_m=0.05, critical_story="P1")
    web = WebReinforcement(1, "#5", 300, "#4", 250)
    prov = WallReinforcement((StoryReinforcement("P1", web, splices=splice),))
    ds = DemandSet(tuple(WallDemand(combo=f"E{g}", P=500, V2=200, M3=g * 800, seismic=True) for g in (1, -1)))
    return W.check(inp, prov, ds, DesignOptions(dissipation=level))


@pytest.mark.parametrize("level, lap, passes", [
    (DES, 950.0, False),  # requiere 976.6 en la base (zona de fluencia)
    (DES, 1000.0, True),
    (DMO, 950.0, False),
    (DMI, 800.0, True),  # requiere 781.2
    (DMI, 750.0, False),
])
def test_check_vertical_lap_by_level(level, lap, passes):
    res = _check_with(level, SpliceDetail(SpliceType.LAP, lap, None, 850.0))
    v = [c for c in res.checks if c.id == "W-SPL-V"][0]
    assert v.passes is passes
    assert [c for c in res.checks if c.id == "W-SPL-H"][0].passes  # 850 ≥ 811.2


@pytest.mark.parametrize("level, kind, passes", [
    (DES, SpliceType.MECHANICAL_T1, False),  # C.21.1.6.2: no en zona de fluencia
    (DES, SpliceType.WELDED, False),  # C.21.1.7.1
    (DES, SpliceType.MECHANICAL_T2, True),
    (DMO, SpliceType.MECHANICAL_T1, False),  # C.21.4.4 → C.21.9.2.4(d) → C.21.1.6.2
    (DMO, SpliceType.MECHANICAL_T2, True),
    (DMI, SpliceType.MECHANICAL_T1, True),  # C.12.14.3: sin restricción de ubicación
    (DMI, SpliceType.WELDED, True),
])
def test_mechanical_splice_location_by_level(level, kind, passes):
    res = _check_with(level, SpliceDetail(kind))
    m = [c for c in res.checks if c.id == "W-SPL-MECH"][0]
    assert m.passes is passes
    assert not any(c.id == "W-SPL-V" for c in res.checks)


def test_mechanical_t1_allowed_outside_yield_zone_des():
    """Crítica P1 (z 0), hp = max(4000, 800/(4·200)·1000 = 1000) = 4.0 m: la base de P3 (z 6) queda fuera ⇒ tipo 1 permitido."""
    secs = (WallSection("P1", 0, 3, 250, 4000), WallSection("P2", 3, 6, 250, 4000), WallSection("P3", 6, 9, 250, 4000))
    inp = WallDesignInput("M", secs, M28, hw_m=30.0, delta_u_m=0.05)
    web = WebReinforcement(1, "#5", 300, "#4", 250)
    lap = SpliceDetail(SpliceType.LAP, 1000.0, None, 850.0)
    prov = WallReinforcement((StoryReinforcement("P1", web, splices=lap), StoryReinforcement("P2", web, splices=lap),
                              StoryReinforcement("P3", web, splices=SpliceDetail(SpliceType.MECHANICAL_T1))))
    ds = DemandSet(tuple(WallDemand(combo=f"E{g}", P=500, V2=200, M3=g * 800, seismic=True, story=s.story)
                         for s in secs for g in (1, -1)))
    res = W.check(inp, prov, ds, DesignOptions())
    m = [c for c in res.checks if c.id == "W-SPL-MECH"][0]
    assert m.passes and "fuera de zona" in m.description


def test_missing_splices_warns_with_required_lengths():
    res = _check_with(DES, None)
    assert any("Empalmes no indicados" in w and "977" in w for w in res.warnings)
