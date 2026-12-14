"""Flexo-compresión de muros con el núcleo P-M compartido — compatibilidad de deformaciones a mano."""

import math

import pytest

from engine.design.common import Materials
from engine.design.common.interaction import RebarPoint, Section, _state, pm_curve, rectangle
from engine.design.wall import (
    BoundaryElement,
    Flange,
    StoryReinforcement,
    WallSection,
    WebReinforcement,
)
from engine.design.wall.flexure_axial import bar_layout, neutral_axis_for_P, nominal_moment_at, outline

M28 = Materials(28.0, 420.0)


def _r6_section() -> Section:
    """R6: tw 250, lw 4000; por borde 3 pares #6 a 50/150/250 mm; alma #4 c/250 en 2 cortinas (y = ±1500)."""
    bars = []
    for d in (50, 150, 250):
        for sg in (1, -1):
            for x in (-75, 75):
                bars.append(RebarPoint(x, sg * (2000 - d), 284))
    for i in range(13):
        for x in (-75, 75):
            bars.append(RebarPoint(x, -1500 + 250 * i, 129))
    return Section(rectangle(250, 4000), tuple(bars))


def _hand_P(sec: Section, c: float) -> tuple[float, float]:
    """Equilibrio a mano (C.10.2): Cc = 0.85f'c·b·a, a = 0.85c; acero εs = 0.003(c − d)/c, |fs| ≤ fy;
    barras dentro del bloque descuentan 0.85f'c. Devuelve (Pn kN, Mn kN·m) respecto al centroide."""
    a = 0.85 * c
    Cc = 0.85 * 28 * 250 * a
    P, M = Cc, Cc * (2000 - a / 2)
    for b in sec.bars:
        d = 2000 - b.y_mm
        eps = 0.003 * (c - d) / c
        fs = max(-420, min(420, 200000 * eps))
        if eps > 0 and d <= a:
            fs -= 0.85 * 28
        P += fs * b.area_mm2
        M += fs * b.area_mm2 * b.y_mm
    return P / 1e3, M / 1e6


def test_r6_neutral_axis_and_mn():
    """R6 (03_muros §7, Pu = 3000 kN): c ≈ 807 mm, Mn ≈ 9805 kN·m, εt = 0.0117 ⇒ φ = 0.90.
    La bisección del módulo debe reproducir el equilibrio calculado a mano."""
    sec = _r6_section()
    assert sec.Ast_mm2 == 6762
    c = neutral_axis_for_P(sec, M28, "pos", 3000.0)
    P_hand, M_hand = _hand_P(sec, c)
    assert P_hand == pytest.approx(3000.0, abs=1.0)
    assert c == pytest.approx(807.36, rel=0.01)
    st = _state(sec, M28, 0.0, 1.0, c)
    assert st.Mx_kNm == pytest.approx(M_hand, rel=1e-6)
    assert st.Mx_kNm == pytest.approx(9804.9, rel=0.01)
    assert st.eps_t == pytest.approx(0.0117, rel=0.01)
    assert st.phi == 0.90
    # simetría: el extremo opuesto da el mismo c
    assert neutral_axis_for_P(sec, M28, "neg", 3000.0) == pytest.approx(c, rel=1e-4)


def test_nominal_moment_at_matches_state():
    sec = _r6_section()
    cv = pm_curve(sec, M28, 90.0, n=200)
    c = neutral_axis_for_P(sec, M28, "pos", 3000.0)
    assert nominal_moment_at(cv, 3000.0) == pytest.approx(_state(sec, M28, 0, 1, c).Mx_kNm, rel=0.01)


def test_flanged_t_wall_flange_in_compression():
    """T: alma 200×3000, aleta 1500×200 en +y; solo 4#8 (2040 mm²) a 60 mm del extremo −y.
    Aleta comprimida (P = 0): a = 2040·420/(0.85·28·1500) = 24.0 mm < tf; d = 2940 mm;
    φMn = 0.9·2040·420·(2940 − 12)/1e6 = 2257.84 kN·m (εt ≫ 0.005)."""
    s = WallSection("P1", 0, 3, 200, 3000, flange_pos=Flange(1500, 200))
    poly = outline(s, hw_m=30.0)
    bars = tuple(RebarPoint(x, -1440, 510) for x in (-60, -20, 20, 60))
    sec = Section(poly, bars)
    m = pm_curve(sec, M28, 90.0, n=300).moment_at(0.0)
    assert m is not None
    assert m[0] == pytest.approx(2257.84, rel=0.005)


def test_effective_flange_width_c21952():
    """Vuelo efectivo ≤ 0.25·hw: hw = 4 m ⇒ 1000 mm por lado ⇒ ancho 200 + 2·1000 = 2200 mm."""
    s = WallSection("P1", 0, 3, 200, 3000, flange_pos=Flange(3000, 200))
    from engine.design.wall.boundary import gross_props

    g = gross_props(outline(s, hw_m=4.0))
    assert g.A_mm2 == pytest.approx(200 * 2800 + 2200 * 200)


def test_l_shape_polygon():
    """L: aleta 800 desplazada (offset = (800 − 200)/2 = 300): área = 200·2800 + 800·200."""
    s = WallSection("P1", 0, 3, 200, 3000, flange_neg=Flange(800, 200, offset_mm=300))
    poly = outline(s, hw_m=30.0)
    sec = Section(poly, (RebarPoint(0, 0, 100),))
    assert sec.Ag_mm2 == pytest.approx(200 * 2800 + 800 * 200)


def test_bar_layout_boundary_bars_at_edges():
    """Las barras del borde van en el extremo (corrige A11 de ARCO), no repartidas en lw."""
    s = WallSection("P1", 0, 3, 250, 4000)
    web = WebReinforcement(2, "#4", 250, "#4", 250)
    be = BoundaryElement(600, "#6", 6, True, "#3", 100, 3, 2)
    r = StoryReinforcement("P1", web, be, be)
    pts = bar_layout(s, r, 30.0, 20.0)
    big = [p for p in pts if p.area_mm2 == 284]
    assert len(big) == 12
    assert all(abs(p.y_mm) >= 2000 - 600 for p in big)
    assert sum(p.area_mm2 for p in pts) == pytest.approx(12 * 284 + 129 * len([p for p in pts if p.area_mm2 == 129]))
    # malla del alma: separación ≤ 250 mm entre los EB
    ys = sorted({round(p.y_mm, 3) for p in pts if p.area_mm2 == 129})
    assert max(b - a for a, b in zip(ys, ys[1:])) <= 250 + 1e-6
    assert math.isclose(min(ys), -1400 + 2800 / math.ceil(2800 / 250), rel_tol=1e-6)
