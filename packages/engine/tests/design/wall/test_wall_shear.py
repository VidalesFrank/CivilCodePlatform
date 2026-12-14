"""Cortante y refuerzo distribuido de muros — valores a mano NSR-10 C.21.9.2, C.21.9.4, C.11.9, C.14.3."""

import math

import pytest

from engine.design import Dissipation
from engine.design.common import Materials, bar
from engine.design.wall import WallDesignInput, WallSection
from engine.design.wall.shear import (
    alpha_c,
    aspect_ratio,
    curtains_required,
    phi_shear_wall,
    rho_min_c14,
    rho_minimums,
    shear_capacity,
    spacing_limits,
)

M28 = Materials(28.0, 420.0)
SQ = math.sqrt(28.0)  # 5.29150


def _inp(hw_m: float, tw=200.0, lw=4000.0, **kw) -> WallDesignInput:
    s = WallSection("P1", 0.0, min(hw_m, 3.0), tw, lw, **kw)
    return WallDesignInput("M", (s,), M28, hw_m=hw_m)


def test_alpha_c_c21941():
    assert alpha_c(1.0).value == 0.25  # hw/lw ≤ 1.5
    assert alpha_c(1.5).value == 0.25
    assert alpha_c(2.0).value == pytest.approx(0.17)
    assert alpha_c(7.5).value == pytest.approx(0.17)
    assert alpha_c(1.75).value == pytest.approx(0.21)  # 0.25 − 0.08·0.25/0.5


def test_hw_total_not_storey():
    """BUG-CC 2: hw/lw usa la altura TOTAL (30 m), no la del piso (3 m)."""
    inp = _inp(30.0)
    assert aspect_ratio(inp, inp.sections[0]).value == pytest.approx(7.5)


def test_segment_ratio_c21942():
    inp = _inp(30.0, segment_hw_m=40.0)  # el mayor entre muro y segmento
    assert aspect_ratio(inp, inp.sections[0]).value == pytest.approx(10.0)


def test_squat_wall_vn_alpha_025():
    """tw 200, lw 4000, hw 4 m (hw/lw = 1): Acv = 800 000 mm².
    Vc = 0.25·5.2915·800000 = 1058.30 kN; ρt = 2·129/(250·200) = 0.00516
    Vs = 0.00516·420·800000 = 1733.76 kN; Vn = 2792.06 kN; tope 0.83·5.2915·800000 = 3513.68 kN."""
    inp = _inp(4.0)
    cap = shear_capacity(inp, inp.sections[0], M28, 2 * 129 / (250 * 200), Dissipation.DES)
    assert cap.Vc_kN == pytest.approx(1058.30, rel=1e-4)
    assert cap.Vs_kN == pytest.approx(1733.76, rel=1e-4)
    assert cap.Vn_kN == pytest.approx(2792.06, rel=1e-4)
    assert cap.Vn_max_kN == pytest.approx(3513.68, rel=1e-4)


def test_slender_wall_alpha_017_and_arco_r1():
    """hw 30 m, lw 4 m ⇒ αc 0.17: Vc = 0.17·5.2915·800000 = 719.64 kN.
    R1 (03_muros §7): φ = 0.75, ρ = 0.0025 ⇒ φVc = 539.73, φVs = 630.00, φVn = 1169.73 kN."""
    inp = _inp(30.0)
    cap = shear_capacity(inp, inp.sections[0], M28, 0.0025, Dissipation.DES)
    assert cap.Vc_kN == pytest.approx(719.64, rel=1e-4)
    assert 0.75 * cap.Vc_kN == pytest.approx(539.73, rel=1e-4)
    assert 0.75 * cap.Vs_kN == pytest.approx(630.00, rel=1e-4)
    assert 0.75 * cap.Vn_kN == pytest.approx(1169.73, rel=1e-4)


def test_vn_capped():
    inp = _inp(4.0)
    cap = shear_capacity(inp, inp.sections[0], M28, 0.02, Dissipation.DES)
    assert cap.Vn_raw_kN > cap.Vn_max_kN
    assert cap.Vn_kN == pytest.approx(3513.68, rel=1e-4)


def test_dmi_c119():
    """DMI: d = 0.8·4000 = 3200; Vc = 0.17·5.2915·200·3200 = 575.71 kN; Vs = 0.0025·420·200·3200 = 672 kN;
    tope 0.83·5.2915·200·3200 = 2810.85 kN."""
    inp = _inp(30.0)
    cap = shear_capacity(inp, inp.sections[0], M28, 0.0025, Dissipation.DMI)
    assert cap.Vc_kN == pytest.approx(575.71, rel=1e-4)
    assert cap.Vs_kN == pytest.approx(672.0, rel=1e-6)
    assert cap.Vn_max_kN == pytest.approx(2810.85, rel=1e-4)


def test_phi_c934():
    assert phi_shear_wall(Dissipation.DES, 2000.0, 2500.0).value == 0.60  # Vn < V(Mn)
    assert phi_shear_wall(Dissipation.DES, 2000.0, 1500.0).value == 0.75
    assert phi_shear_wall(Dissipation.DES, 2000.0, None).value == 0.75  # sin combos sísmicos
    assert phi_shear_wall(Dissipation.DMI, 2000.0, 2500.0).value == 0.75


def test_rho_minimums_threshold_c21921():
    """Umbral 0.083·5.2915·800000 = 351.36 kN (R1): por debajo, mínimos de C.14.3."""
    inp = _inp(30.0)
    s = inp.sections[0]
    b4 = bar("#4")
    low = rho_minimums(inp, s, M28, 300.0, b4, b4, Dissipation.DES, 0.0)
    assert (low.rho_l, low.rho_t) == (0.0012, 0.0020)
    high = rho_minimums(inp, s, M28, 360.0, b4, b4, Dissipation.DES, 0.0)
    assert (high.rho_l, high.rho_t) == (0.0025, 0.0025)
    # barras > #5 ⇒ 0.0015 / 0.0025 (C.14.3.2-3)
    assert rho_min_c14(bar("#6"), bar("#6"), 420.0) == (0.0015, 0.0025)


def test_rho_minimums_dmi_c11994():
    """DMI, Vu > 0.5φVc (= 0.5·0.75·575.71 = 215.9): ρt ≥ 0.0025;
    ρl ≥ 0.0025 + 0.5(2.5 − hw/lw)(ρt − 0.0025) con hw/lw = 1 y ρt = 0.004 ⇒ 0.0025 + 0.75·0.0015 = 0.003625
    (≤ ρt = 0.004, C.11.9.9.4)."""
    inp = _inp(4.0)
    b4 = bar("#4")
    r = rho_minimums(inp, inp.sections[0], M28, 600.0, b4, b4, Dissipation.DMI, 0.004)
    assert r.rho_t == 0.0025
    assert r.rho_l == pytest.approx(0.003625)


def test_curtains_c21922_c1434():
    inp = _inp(30.0)
    s = inp.sections[0]
    # 0.17·5.2915·800000 = 719.64 kN
    assert curtains_required(s, M28, 720.0, Dissipation.DES).value == 2
    assert curtains_required(s, M28, 700.0, Dissipation.DES).value == 1
    thick = _inp(30.0, tw=300.0).sections[0]
    assert curtains_required(thick, M28, 0.0, Dissipation.DMI).value == 2  # tw > 250 mm


def test_spacing_limits():
    s = _inp(30.0, tw=120.0).sections[0]
    sv, sh = spacing_limits(s, Dissipation.DES)
    assert sv.value == 360.0 and sh.value == 360.0  # 3·tw
    s2 = _inp(30.0, tw=200.0, lw=1500.0).sections[0]
    sv, sh = spacing_limits(s2, Dissipation.DMI)
    assert sv.value == 450.0  # min(1500/3, 600, 450)
    assert sh.value == 300.0  # lw/5
