"""Elementos de borde — valores a mano NSR-10 C.21.9.6.2 a C.21.9.6.4 (casos R3–R12 de 03_muros.md)."""

import pytest

from engine.design import DesignOptions, Dissipation
from engine.design.common import Materials, bar
from engine.design.common.interaction import rectangle
from engine.design.wall import Flange
from engine.design.wall.boundary import (
    ash_required,
    c_limit,
    core_dims,
    eb_height_displacement,
    eb_length_required,
    eb_params,
    eb_spacing_max,
    edge_stress,
    gross_props,
    s0_mm,
)
from engine.design.wall.detailing import design_hoops, horizontal_anchorage

M28 = Materials(28.0, 420.0)


def test_c_limit_r3_r4_r5():
    # R3: δu/hw = 0.285/30 = 0.0095 ⇒ c_lim = 4000/(600·0.0095) = 701.754 mm
    assert c_limit(4000, 0.285, 30.0).value == pytest.approx(701.754, rel=1e-5)
    # R4: δu/hw < 0.007 ⇒ c_lim = 4000/(600·0.007) = 952.381 mm
    assert c_limit(4000, 0.0, 30.0).value == pytest.approx(952.381, rel=1e-5)
    # R5 (DMO, mínimo 0.0035 de empresa): 4000/(600·0.0035) = 1904.76 mm
    p = eb_params(DesignOptions(dissipation=Dissipation.DMO))
    assert c_limit(4000, 0.05, 30.0, p.drift_min).value == pytest.approx(1904.76, rel=1e-5)


def test_eb_length_r7_and_flange():
    # R7: c = 807.36, lw = 4000 ⇒ max(407.36, 403.68) = 407.36 mm
    assert eb_length_required(807.36, 4000, None).value == pytest.approx(407.36)
    # aleta comprimida tf = 200: ≥ tf + 300 = 500 > max(100, 250)
    assert eb_length_required(500.0, 4000, Flange(1500, 200)).value == pytest.approx(500.0)


def test_eb_height_r12():
    # R12: max(lw = 4000, Mu/(4Vu) = 9000/(4·500) = 4.5 m) = 4500 mm
    assert eb_height_displacement(4000, 9000, 500).value == pytest.approx(4500.0)
    assert eb_height_displacement(4000, 9000, 1200).value == pytest.approx(4000.0)


def test_stress_r9_units_correct():
    """R9: tw 250, lw 4000: Ag = 1e6 mm², I = 250·4000³/12 = 1.3333e12 mm⁴.
    σ = 3000e3/1e6 + 9000e6·2000/1.3333e12 = 3.0 + 13.5 = 16.5 MPa (> 0.2·28 = 5.6 ⇒ requiere)."""
    g = gross_props(rectangle(250, 4000))
    assert g.A_mm2 == pytest.approx(1e6)
    assert g.I_mm4 == pytest.approx(250 * 4000**3 / 12)
    assert edge_stress(g, 3000, 9000, "pos") == pytest.approx(16.5)
    assert edge_stress(g, 3000, 9000, "neg") == pytest.approx(3.0 - 13.5)
    assert edge_stress(g, 3000, -9000, "neg") == pytest.approx(16.5)


def test_gross_props_t_section():
    """Alma 200×2800 (centro y = −100) + aleta 1500×200 (centro y = 1400):
    A = 560000 + 300000 = 860000; yc = (−56e6 + 420e6)/860000 = 423.256 mm."""
    from engine.design.wall import WallSection
    from engine.design.wall.flexure_axial import outline

    s = WallSection("P1", 0, 3, 200, 3000, flange_pos=Flange(1500, 200))
    g = gross_props(outline(s, hw_m=30.0))
    assert g.A_mm2 == pytest.approx(860000)
    yc = (560000 * -100 + 300000 * 1400) / 860000
    assert g.yc_mm == pytest.approx(yc)
    I = 200 * 2800**3 / 12 + 560000 * (-100 - yc) ** 2 + 1500 * 200**3 / 12 + 300000 * (1400 - yc) ** 2
    assert g.I_mm4 == pytest.approx(I)


def test_s0_and_spacing_c21643():
    assert s0_mm(200) == pytest.approx(150.0)  # 100 + 150/3 = 150
    assert s0_mm(350) == pytest.approx(100.0)
    assert s0_mm(293) == pytest.approx(119.0)
    # tw 250, #4 longitudinal, hx 293: min(250/3 = 83.3, 6·12.7 = 76.2, 119) = 76.2
    assert eb_spacing_max(250, 12.7, 293).value == pytest.approx(76.2)


def test_ash_two_directions():
    """tw 250, L_EB 600, rec 40: bc,long = 560, bc,espesor = 170.
    Ash = 0.09·100·560·28/420 = 336 mm²; Ash = 0.09·100·170·28/420 = 102 mm²."""
    cd = core_dims(600, 250, 40, 3, 2)
    assert (cd.bc_long_mm, cd.bc_thick_mm) == (560, 170)
    assert cd.hx_mm == pytest.approx(280)  # max(560/2, 170/1)
    assert ash_required(0.09, 100, 560, 28, 420).value == pytest.approx(336.0)
    assert ash_required(0.09, 100, 170, 28, 420).value == pytest.approx(102.0)


def test_design_hoops_satisfies_ash_and_hx():
    hd = design_hoops(900, 250, 20, 12.7, M28, 0.09, (bar("#3"), bar("#4")))
    cd = core_dims(900, 250, 20, hd.legs_across, hd.legs_along)
    assert cd.hx_mm <= 350
    assert hd.spacing_mm <= eb_spacing_max(250, 12.7, cd.hx_mm).value
    a = bar(hd.hoop_bar).area_mm2
    assert hd.legs_across * a >= ash_required(0.09, hd.spacing_mm, cd.bc_long_mm, 28, 420).value
    assert hd.legs_along * a >= ash_required(0.09, hd.spacing_mm, cd.bc_thick_mm, 28, 420).value


def test_horizontal_anchorage_c21964e():
    """#4, f'c 28, fy 420: ld = 420/(2.1·5.2915)·12.7 = 480.0 mm; ldh = 0.24·420/5.2915·12.7 = 241.9 mm."""
    hook, ld, lh = horizontal_anchorage(bar("#4"), M28, 400.0)
    assert hook is True
    assert ld.value == pytest.approx(480.0, rel=1e-3)
    assert lh.value == pytest.approx(241.9, rel=1e-3)
    assert horizontal_anchorage(bar("#4"), M28, 500.0)[0] is False
