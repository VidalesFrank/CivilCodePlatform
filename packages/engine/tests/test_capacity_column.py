"""Capacidad de columnas as-built — tests del módulo engine.capacity.column.

Valida que la capacidad se calcula correctamente *dado el refuerzo* (flujo de revisión),
sin tocar el camino de diseño. Benchmarks contra:
- fórmulas NSR-10 cerradas (P₀, φPn,max, φPnt);
- el evaluador biaxial cacheado = `check_biaxial` del motor compartido;
- hand-calc de cortante (Vc con axial, Vs = Av·fyt·d/s) y ALR.
"""
from __future__ import annotations

import math

import pytest

from engine.capacity.column import (
    alr,
    column_capacity,
    pm_contour,
    pm_dcr,
    shear_capacity,
)
from engine.design.column import (
    ColumnGeometry,
    LongitudinalBars,
    TransverseBars,
    TransverseType,
)
from engine.design.common import Materials


M28 = Materials(fc_MPa=28.0, fy_MPa=420.0)
GEOM_40x60 = ColumnGeometry.rect(400.0, 600.0, 2600.0)
LONG_10_6 = LongitudinalBars("#6", n_x=3, n_y=4)   # 2·3 + 2·4 − 4 = 10 barras
TIES = TransverseBars("#3", s_lo_mm=100.0, s_mid_mm=150.0, legs_x=3, legs_y=4)


def _cap_40x60():
    return column_capacity(
        geometry=GEOM_40x60,
        longitudinal=LONG_10_6,
        tie_label="#3",
        clear_cover_mm=40.0,
        materials=M28,
        transverse_type=TransverseType.TIES,
    )


# ─────────────────────────────────────── límites axiales

def test_P0_phiPmax_phiPnt_closed_form():
    """P₀, φPn,max, φPnt deben coincidir con las fórmulas cerradas C.10.3.6, C.9.3.2."""
    cap = _cap_40x60()
    n_bars = LONG_10_6.count(GEOM_40x60.shape)
    assert n_bars == 10
    area_bar = 284.0  # #6
    Ast = n_bars * area_bar
    Ag = 400.0 * 600.0
    # P₀ = 0.85·f'c·(Ag − Ast) + fy·Ast
    P0_expected = (0.85 * 28.0 * (Ag - Ast) + 420.0 * Ast) / 1e3
    assert cap.P0_kN == pytest.approx(P0_expected, rel=1e-6)
    # φPn,max = φ_c · 0.80 · P₀ (estribos). φ_c para compresión pura = 0.65 (tied).
    assert cap.phiPn_max_kN == pytest.approx(0.65 * 0.80 * P0_expected, rel=1e-6)
    # Pnt = -fy·Ast; φPnt = 0.9·Pnt
    Pnt_expected = -420.0 * Ast / 1e3
    assert cap.Pnt_kN == pytest.approx(Pnt_expected, rel=1e-6)
    assert cap.phiPnt_kN == pytest.approx(0.9 * Pnt_expected, rel=1e-6)


def test_section_properties_exposed():
    cap = _cap_40x60()
    assert cap.Ag_mm2 == pytest.approx(240_000.0)
    assert cap.Ast_mm2 == pytest.approx(10 * 284.0)
    assert cap.rho == pytest.approx(10 * 284.0 / 240_000.0, rel=1e-9)


# ─────────────────────────────────────── C/D biaxial

def test_pm_dcr_inside_outside_states():
    cap = _cap_40x60()
    # Dentro del diagrama
    r_in = pm_dcr(cap, Pu_kN=1500.0, Mx_kNm=200.0, My_kNm=80.0)
    assert r_in.status == "inside"
    assert r_in.cd > 0
    # Pu > φPn,max ⇒ outside_compression, C/D < 1 (no 0)
    r_hi = pm_dcr(cap, Pu_kN=cap.phiPn_max_kN * 1.5, Mx_kNm=0.0, My_kNm=0.0)
    assert r_hi.status == "outside_compression"
    assert 0 < r_hi.cd < 1
    # Pu < φPnt ⇒ outside_tension
    r_lo = pm_dcr(cap, Pu_kN=cap.phiPnt_kN * 1.5, Mx_kNm=0.0, My_kNm=0.0)
    assert r_lo.status == "outside_tension"
    assert 0 < r_lo.cd < 1


def test_pm_dcr_matches_check_biaxial():
    """El evaluador cacheado debe reproducir EXACTAMENTE check_biaxial (no deriva numérica)."""
    from engine.design.common.interaction import check_biaxial
    cap = _cap_40x60()
    for Pu, Mx, My in [(1500.0, 220.0, 90.0), (800.0, -150.0, 120.0),
                       (-300.0, 40.0, -60.0), (3000.0, 10.0, 5.0), (0.0, 0.0, 0.0)]:
        a = pm_dcr(cap, Pu, Mx, My)
        b = check_biaxial(cap.section, cap.materials, Pu, Mx, My)
        assert a.cd == pytest.approx(b.cd, rel=1e-12)
        assert a.status == b.status


def test_pm_contour_72_points_at_moderate_P():
    cap = _cap_40x60()
    pts = pm_contour(cap, Pu_kN=1500.0)
    assert pts is not None
    assert len(pts) == 72
    # Todos los puntos deben ser magnitudes finitas y no NaN.
    for mx, my in pts:
        assert math.isfinite(mx) and math.isfinite(my)


def test_pm_contour_none_when_Pu_out_of_range():
    cap = _cap_40x60()
    assert pm_contour(cap, Pu_kN=cap.phiPn_max_kN * 2.0) is None


# ─────────────────────────────────────── Cortante

def test_shear_capacity_axis_2_hand_calc():
    """Eje 2 (V2 en y): bw = t2 = 400; d = t3 − cover al eje long ≈ 600 − (40 + 9.5 + 19.1/2)."""
    cap = _cap_40x60()
    sc = shear_capacity(cap, axis="2", Pu_kN=1200.0, transverse=TIES, zone="mid")
    assert sc.axis == "2"
    assert sc.bw_mm == pytest.approx(400.0)
    d_expected = 600.0 - (40.0 + 9.5 + 19.1 / 2.0)
    assert sc.d_mm == pytest.approx(d_expected, abs=1e-6)
    # legs_y = 4 ⇒ Av = 4 · 71 = 284 mm² (#3 area)
    assert sc.Av_mm2 == pytest.approx(4 * 71.0)
    assert sc.s_mm == 150.0
    assert sc.Vc_kN > 0
    assert sc.Vs_kN > 0
    assert sc.phiVn_kN == pytest.approx(0.75 * (sc.Vc_kN + sc.Vs_kN))


def test_shear_capacity_axis_3_differs_from_axis_2():
    """Sección 400×600: bw y d en eje 3 (V3 en x) son t3 y (t2 − cover)."""
    cap = _cap_40x60()
    sc2 = shear_capacity(cap, axis="2", Pu_kN=1200.0, transverse=TIES, zone="mid")
    sc3 = shear_capacity(cap, axis="3", Pu_kN=1200.0, transverse=TIES, zone="mid")
    # Eje 3: bw = t3 = 600, d = t2 − cover al eje long
    assert sc3.bw_mm == pytest.approx(600.0)
    d3_expected = 400.0 - (40.0 + 9.5 + 19.1 / 2.0)
    assert sc3.d_mm == pytest.approx(d3_expected, abs=1e-6)
    # Ramas distintas (legs_x = 3 para eje 3, legs_y = 4 para eje 2)
    assert sc3.Av_mm2 == pytest.approx(3 * 71.0)
    assert sc2.Av_mm2 != sc3.Av_mm2


def test_shear_zone_lo_vs_mid_uses_different_spacing():
    cap = _cap_40x60()
    sc_lo = shear_capacity(cap, axis="2", Pu_kN=1000.0, transverse=TIES, zone="lo")
    sc_mid = shear_capacity(cap, axis="2", Pu_kN=1000.0, transverse=TIES, zone="mid")
    assert sc_lo.s_mm == TIES.s_lo_mm == 100.0
    assert sc_mid.s_mm == TIES.s_mid_mm == 150.0
    # s menor ⇒ Vs mayor
    assert sc_lo.Vs_kN > sc_mid.Vs_kN


def test_shear_tension_axial_reduces_Vc():
    """Pu < 0 (tracción) debe reducir Vc vs compresión (C.11.2.2.3)."""
    cap = _cap_40x60()
    sc_comp = shear_capacity(cap, axis="2", Pu_kN=1500.0, transverse=TIES, zone="mid")
    sc_tens = shear_capacity(cap, axis="2", Pu_kN=-200.0, transverse=TIES, zone="mid")
    assert sc_tens.Vc_kN < sc_comp.Vc_kN


def test_shear_invalid_axis_raises():
    cap = _cap_40x60()
    with pytest.raises(ValueError, match="Eje de cortante"):
        shear_capacity(cap, axis="x", Pu_kN=0.0, transverse=TIES)


def test_shear_invalid_zone_raises():
    cap = _cap_40x60()
    with pytest.raises(ValueError, match="zone"):
        shear_capacity(cap, axis="2", Pu_kN=0.0, transverse=TIES, zone="top")


# ─────────────────────────────────────── ALR

def test_alr_passes_and_fails_around_limit():
    cap = _cap_40x60()
    # Pu = 0.25·f'c·Ag ⇒ ALR = 0.25 cumple (≤ 0.30)
    Pu_pass = 0.25 * M28.fc_MPa * cap.Ag_mm2 / 1e3
    r_pass = alr(cap, Pu_kN=Pu_pass)
    assert r_pass.alr == pytest.approx(0.25, rel=1e-9)
    assert r_pass.limit == 0.30
    assert r_pass.passes is True
    # Pu = 0.35·f'c·Ag ⇒ excede
    Pu_fail = 0.35 * M28.fc_MPa * cap.Ag_mm2 / 1e3
    r_fail = alr(cap, Pu_kN=Pu_fail)
    assert r_fail.alr == pytest.approx(0.35, rel=1e-9)
    assert r_fail.passes is False


def test_alr_custom_limit():
    cap = _cap_40x60()
    Pu = 0.25 * M28.fc_MPa * cap.Ag_mm2 / 1e3
    r_strict = alr(cap, Pu_kN=Pu, limit=0.20)
    assert r_strict.limit == 0.20
    assert r_strict.passes is False


# ─────────────────────────────────────── Circular + espiral

def test_circular_column_with_spiral():
    geom = ColumnGeometry.circ(500.0, 2800.0)
    lb = LongitudinalBars("#8", n_circ=8)
    cap = column_capacity(
        geometry=geom,
        longitudinal=lb,
        tie_label="#3",
        clear_cover_mm=40.0,
        materials=M28,
        transverse_type=TransverseType.SPIRAL,
    )
    assert cap.section.spiral is True
    # P₀ = 0.85·f'c·(Ag − Ast) + fy·Ast; Ag ≈ π·(250)² = 196 350 mm² (polígono de 96 lados ≈)
    assert cap.Ag_mm2 == pytest.approx(math.pi * 250.0**2, rel=1e-3)
    # φPn,max = 0.75 · 0.85 · P₀ (espiral)
    assert cap.phiPn_max_kN == pytest.approx(0.75 * 0.85 * cap.P0_kN, rel=1e-6)


def test_circular_shear_axis_r():
    geom = ColumnGeometry.circ(500.0, 2800.0)
    lb = LongitudinalBars("#8", n_circ=8)
    tb = TransverseBars("#3", s_lo_mm=75.0, s_mid_mm=150.0)
    cap = column_capacity(geom, lb, "#3", 40.0, M28, TransverseType.SPIRAL)
    sc = shear_capacity(cap, axis="r", Pu_kN=1500.0, transverse=tb, zone="mid")
    assert sc.axis == "r"
    assert sc.bw_mm == pytest.approx(500.0)
    assert sc.d_mm == pytest.approx(0.8 * 500.0)
    assert sc.Av_mm2 == pytest.approx(2 * 71.0)  # 2 ramas de #3


# ─────────────────────────────────────── Determinismo

def test_capacity_is_deterministic():
    """Dos capacidades con los mismos insumos producen idénticos límites y C/D."""
    a = _cap_40x60()
    b = _cap_40x60()
    assert a.P0_kN == b.P0_kN
    assert a.phiPn_max_kN == b.phiPn_max_kN
    r1 = pm_dcr(a, 1500.0, 200.0, 80.0)
    r2 = pm_dcr(b, 1500.0, 200.0, 80.0)
    assert r1.cd == pytest.approx(r2.cd, rel=1e-12)
