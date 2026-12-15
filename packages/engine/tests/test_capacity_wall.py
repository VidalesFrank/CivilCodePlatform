"""Capacidad de muros as-built — tests del módulo engine.capacity.wall.

Valida que la capacidad se calcula correctamente *dado el refuerzo* (flujo de revisión),
sin tocar el camino de diseño. Benchmarks contra:
- fórmulas NSR-10 cerradas (P₀, φPn,max, φPnt, Acv, αc);
- el motor P-M compartido (check_uniaxial sobre la curva por extremo);
- `engine.design.wall.flexure_axial` (neutral_axis_for_P, curves) y
  `engine.design.wall.boundary.c_limit` para EB por deformaciones;
- la fórmula C.21.9.4 de cortante en el plano con αc de hw/lw.
"""
from __future__ import annotations

import math

import pytest

from engine.capacity.wall import (
    alr,
    edge_element_check,
    pm_contour,
    pm_dcr,
    shear_capacity,
    wall_capacity,
)
from engine.design.common import Materials
from engine.design.common.interaction import check_uniaxial
from engine.design.types import Dissipation
from engine.design.wall import (
    BoundaryElement,
    Flange,
    StoryReinforcement,
    WallSection,
    WebReinforcement,
)
from engine.design.wall.flexure_axial import neutral_axis_for_P

M28 = Materials(fc_MPa=28.0, fy_MPa=420.0)
# Muro R6: tw 250 mm, lw 4000 mm, hw 30 m.  Refuerzo simétrico con EB en ambos extremos.
WS_R6 = WallSection("P1", z_bot_m=0.0, z_top_m=3.0, tw_mm=250.0, lw_mm=4000.0)
WEB_R6 = WebReinforcement(curtains=2, vertical_bar="#4", vertical_spacing_mm=250.0,
                          horizontal_bar="#4", horizontal_spacing_mm=250.0)
EB_R6 = BoundaryElement(length_mm=400.0, bar="#6", n_bars=6, special=True,
                        hoop_bar="#3", hoop_spacing_mm=100.0, legs_across=2, legs_along=2)
STORY_R6 = StoryReinforcement("P1", WEB_R6, end_neg=EB_R6, end_pos=EB_R6)


def _cap_r6(hw_m: float = 30.0):
    return wall_capacity(
        wall_section=WS_R6,
        story_reinf=STORY_R6,
        materials=M28,
        hw_m=hw_m,
        clear_cover_mm=20.0,
    )


# ─────────────────────────────────────── Límites axiales (cerrados)


def test_P0_phiPmax_phiPnt_closed_form():
    """P₀, φPn,max, φPnt deben coincidir con las fórmulas cerradas C.10.3.6, C.9.3.2."""
    cap = _cap_r6()
    Ag = WS_R6.tw_mm * WS_R6.lw_mm  # 1 000 000 mm² (sin aletas)
    assert cap.Ag_mm2 == pytest.approx(Ag, rel=1e-9)
    Ast = cap.Ast_mm2
    # P₀ = 0.85·f'c·(Ag − Ast) + fy·Ast
    P0_expected = (0.85 * 28.0 * (Ag - Ast) + 420.0 * Ast) / 1e3
    assert cap.P0_kN == pytest.approx(P0_expected, rel=1e-6)
    # φPn,max = φ_c · 0.80 · P₀ (estribos ⇒ φ_c = 0.65)
    assert cap.phiPn_max_kN == pytest.approx(0.65 * 0.80 * P0_expected, rel=1e-6)
    # Pnt = −fy·Ast; φPnt = 0.9·Pnt
    Pnt_expected = -420.0 * Ast / 1e3
    assert cap.Pnt_kN == pytest.approx(Pnt_expected, rel=1e-6)
    assert cap.phiPnt_kN == pytest.approx(0.9 * Pnt_expected, rel=1e-6)


def test_section_properties_exposed():
    cap = _cap_r6()
    assert cap.lw_mm == 4000.0
    assert cap.tw_mm == 250.0
    assert cap.Acv_mm2 == 250.0 * 4000.0
    assert cap.rho > 0.0025  # con 2 EB #6 + malla #4 ρ es claramente mayor al mínimo


# ─────────────────────────────────────── C/D P-M en el plano


def test_pm_dcr_inside_outside_states():
    cap = _cap_r6()
    # Dentro del diagrama
    r_in = pm_dcr(cap, Pu_kN=1500.0, Mu_kNm=4000.0)
    assert r_in.status == "inside"
    assert r_in.cd > 0.0
    # Pu > φPn,max ⇒ outside_compression, C/D < 1 (no 0)
    r_hi = pm_dcr(cap, Pu_kN=cap.phiPn_max_kN * 1.5, Mu_kNm=0.0)
    assert r_hi.status == "outside_compression"
    assert 0.0 < r_hi.cd < 1.0
    # Pu < φPnt ⇒ outside_tension
    r_lo = pm_dcr(cap, Pu_kN=cap.phiPnt_kN * 1.5, Mu_kNm=0.0)
    assert r_lo.status == "outside_tension"
    assert 0.0 < r_lo.cd < 1.0


def test_pm_dcr_matches_check_uniaxial():
    """El wrapper debe reproducir EXACTAMENTE check_uniaxial sobre la curva del extremo."""
    cap = _cap_r6()
    for Pu, Mu in [(1500.0, 3000.0), (3000.0, 6000.0),
                   (-500.0, 2000.0), (1000.0, -3000.0), (0.0, 0.0)]:
        end = "pos" if Mu >= 0 else "neg"
        a = pm_dcr(cap, Pu, Mu)
        b = check_uniaxial(cap.curves_by_end[end], Pu, abs(Mu))
        assert a.cd == pytest.approx(b.cd, rel=1e-12)
        assert a.status == b.status


def test_pm_dcr_sign_of_M_picks_end():
    """M3 > 0 ⇒ extremo pos, M3 < 0 ⇒ extremo neg. En un muro simétrico, |C/D| coincide."""
    cap = _cap_r6()
    r_pos = pm_dcr(cap, Pu_kN=2000.0, Mu_kNm=4000.0)
    r_neg = pm_dcr(cap, Pu_kN=2000.0, Mu_kNm=-4000.0)
    assert r_pos.cd == pytest.approx(r_neg.cd, rel=1e-9)  # simetría


def test_pm_contour_returns_points_per_end():
    cap = _cap_r6()
    pts_pos = pm_contour(cap, end="pos")
    pts_neg = pm_contour(cap, end="neg")
    assert len(pts_pos) == len(cap.curves_by_end["pos"].points)
    assert len(pts_neg) == len(cap.curves_by_end["neg"].points)
    # el full concatena neg (invertido) + pos
    pts_full = pm_contour(cap)
    assert len(pts_full) == len(pts_pos) + len(pts_neg)
    # todos los valores finitos excepto los puntos de P₀ (c = inf) que tienen Mn = 0
    for Pn, Mn in pts_full:
        assert math.isfinite(Pn) and math.isfinite(Mn)


# ─────────────────────────────────────── Cortante en el plano


def test_shear_alpha_025_squat_wall():
    """hw/lw = 1 ⇒ αc = 0.25. R6 con hw = 4 m, lw = 4 m, malla #4 c/250 en 2 cortinas.
    Vc = 0.25·√28·800 000/1e3 ≈ ... (tw = 200 en ARCO test; aquí tw = 250 ⇒ Acv = 1e6)."""
    cap = _cap_r6(hw_m=4.0)
    # ρt = 2·#4/(250·250) = 2·129/62500 = 0.004128
    expected_rho_t = 2 * 129.0 / (250.0 * 250.0)
    sc = shear_capacity(cap, Vu_kN=800.0, dissipation=Dissipation.DES)
    assert sc.rho_t == pytest.approx(expected_rho_t, rel=1e-6)
    assert sc.hw_lw == pytest.approx(4.0 * 1000.0 / 4000.0, rel=1e-9)
    assert sc.alpha_c == pytest.approx(0.25, rel=1e-9)
    # Vc = 0.25·1.0·√28·1e6/1e3 = 1322.88 kN
    assert sc.Vc_kN == pytest.approx(0.25 * math.sqrt(28.0) * 1e6 / 1e3, rel=1e-4)
    # Vs = ρt·fy·Acv/1e3
    assert sc.Vs_kN == pytest.approx(expected_rho_t * 420.0 * 1e6 / 1e3, rel=1e-4)
    # φVn con φ = 0.75
    assert sc.phiVn_kN == pytest.approx(0.75 * sc.Vn_kN, rel=1e-9)


def test_shear_alpha_017_slender_wall():
    """hw/lw = 7.5 ⇒ αc = 0.17 (R6 con hw = 30 m)."""
    cap = _cap_r6(hw_m=30.0)
    sc = shear_capacity(cap, Vu_kN=800.0, dissipation=Dissipation.DES)
    assert sc.alpha_c == pytest.approx(0.17, rel=1e-9)
    assert sc.Vc_kN == pytest.approx(0.17 * math.sqrt(28.0) * 1e6 / 1e3, rel=1e-4)


def test_shear_tope_vmax_applies():
    """Vn del cálculo debe limitarse por 0.83·√f'c·Acv (C.21.9.4)."""
    cap = _cap_r6(hw_m=4.0)
    sc = shear_capacity(cap, Vu_kN=800.0, dissipation=Dissipation.DES)
    assert sc.Vn_max_kN == pytest.approx(0.83 * math.sqrt(28.0) * 1e6 / 1e3, rel=1e-4)
    assert sc.Vn_kN == min(sc.Vn_raw_kN, sc.Vn_max_kN)


def test_shear_dmi_uses_d_08lw():
    """DMI: d = 0.8·lw; Vc = 0.17·λ·√f'c·h·d (C.11.9)."""
    cap = _cap_r6(hw_m=30.0)
    sc = shear_capacity(cap, Vu_kN=800.0, dissipation=Dissipation.DMI)
    d = 0.8 * cap.lw_mm
    Vc_expected = 0.17 * math.sqrt(28.0) * cap.tw_mm * d / 1e3
    assert sc.Vc_kN == pytest.approx(Vc_expected, rel=1e-4)


def test_shear_custom_phi_060():
    """El consumidor puede imponer φ = 0.60 (C.9.3.4a)."""
    cap = _cap_r6(hw_m=30.0)
    sc = shear_capacity(cap, Vu_kN=800.0, dissipation=Dissipation.DES, phi=0.60)
    assert sc.phi == 0.60
    assert sc.phiVn_kN == pytest.approx(0.60 * sc.Vn_kN, rel=1e-9)


# ─────────────────────────────────────── Elementos de borde (C.21.9.6.2)


def test_edge_element_floor_drift_007():
    """δu/hw < 0.007 ⇒ aplica mínimo 0.007. c_lim = lw / (600·0.007) = 952.38 mm."""
    cap = _cap_r6(hw_m=30.0)
    # δu = 0.2 m / hw = 30 m = 0.00667 < 0.007 ⇒ aplica el mínimo
    ec = edge_element_check(cap, delta_u_m=0.20, Pu_kN=3000.0, end="pos", drift_min=0.007)
    assert ec.c_lim_mm == pytest.approx(4000.0 / (600.0 * 0.007), rel=1e-5)
    # c_dem debe venir de la bisección (igual a neutral_axis_for_P)
    c_exp = neutral_axis_for_P(cap.section, cap.materials, "pos", 3000.0)
    assert ec.c_dem_mm == pytest.approx(c_exp, rel=1e-9)


def test_edge_element_required_when_drift_large():
    """δu/hw = 0.009 > 0.007 y Pu alta ⇒ c_lim chico ⇒ puede requerir EB."""
    cap = _cap_r6(hw_m=30.0)
    # δu = 0.27 m / 30 m = 0.009
    ec = edge_element_check(cap, delta_u_m=0.27, Pu_kN=4000.0, end="pos", drift_min=0.007)
    assert ec.c_lim_mm == pytest.approx(4000.0 / (600.0 * 0.009), rel=1e-5)
    # El veredicto es consistente con el ratio
    assert ec.required == (ec.index > 1.0)


def test_edge_element_end_picked_from_Mu():
    """Mu > 0 ⇒ extremo pos; Mu < 0 ⇒ extremo neg. En un muro simétrico, c_dem coincide."""
    cap = _cap_r6()
    ec_pos = edge_element_check(cap, delta_u_m=0.2, Pu_kN=2000.0, Mu_kNm=1000.0)
    ec_neg = edge_element_check(cap, delta_u_m=0.2, Pu_kN=2000.0, Mu_kNm=-1000.0)
    assert ec_pos.end == "pos"
    assert ec_neg.end == "neg"
    assert ec_pos.c_dem_mm == pytest.approx(ec_neg.c_dem_mm, rel=1e-6)


def test_edge_element_dmo_drift_min_0035():
    """DMO usa drift_min = 0.0035 (valor NSR-10). c_lim mayor ⇒ menos probable requerir."""
    cap = _cap_r6(hw_m=30.0)
    # δu/hw < 0.0035 ⇒ aplica mínimo DMO
    ec = edge_element_check(cap, delta_u_m=0.05, Pu_kN=3000.0, end="pos", drift_min=0.0035)
    assert ec.c_lim_mm == pytest.approx(4000.0 / (600.0 * 0.0035), rel=1e-5)


# ─────────────────────────────────────── ALR


def test_alr_passes_and_fails_around_0_35():
    cap = _cap_r6()
    # Pu tal que ALR = 0.30 ⇒ pasa con límite 0.35
    Pu_pass = 0.30 * M28.fc_MPa * cap.Ag_mm2 / 1e3
    r_pass = alr(cap, Pu_kN=Pu_pass)
    assert r_pass.alr == pytest.approx(0.30, rel=1e-9)
    assert r_pass.limit == 0.35
    assert r_pass.passes is True
    # Pu tal que ALR = 0.40 ⇒ excede
    Pu_fail = 0.40 * M28.fc_MPa * cap.Ag_mm2 / 1e3
    r_fail = alr(cap, Pu_kN=Pu_fail)
    assert r_fail.alr == pytest.approx(0.40, rel=1e-9)
    assert r_fail.passes is False


def test_alr_tension_passes_trivially():
    cap = _cap_r6()
    r = alr(cap, Pu_kN=-500.0)
    assert r.alr == 0.0
    assert r.passes is True


def test_alr_custom_limit_strict():
    cap = _cap_r6()
    Pu = 0.25 * M28.fc_MPa * cap.Ag_mm2 / 1e3
    r_strict = alr(cap, Pu_kN=Pu, limit=0.20)
    assert r_strict.limit == 0.20
    assert r_strict.passes is False


# ─────────────────────────────────────── Casos especiales de geometría


def test_wall_without_boundary_elements():
    """Muro sólo con malla (sin EB) debe construirse sin error y dar C/D razonable."""
    story = StoryReinforcement("P1", WEB_R6, end_neg=None, end_pos=None)
    cap = wall_capacity(WS_R6, story, M28, hw_m=10.0, clear_cover_mm=20.0)
    # Sin EB la cuantía de borde la aporta la malla; Ast > 0 siempre
    assert cap.Ast_mm2 > 0
    r = pm_dcr(cap, Pu_kN=500.0, Mu_kNm=1000.0)
    assert r.status == "inside"
    # EB check no explota aunque no haya EB: devuelve un ratio
    ec = edge_element_check(cap, delta_u_m=0.05, Pu_kN=500.0, end="pos")
    assert math.isfinite(ec.index) or ec.index == math.inf


def test_t_wall_with_flange():
    """Muro T con aleta en +y: la aleta efectiva (C.21.9.5.2) se aplica dentro de outline()."""
    ws = WallSection("P1", 0.0, 3.0, tw_mm=250.0, lw_mm=4000.0,
                     flange_pos=Flange(width_mm=1500.0, thickness_mm=200.0))
    cap = wall_capacity(ws, STORY_R6, M28, hw_m=10.0, clear_cover_mm=20.0)
    # Ag incluye el aporte de la aleta
    Ag_rect = 250.0 * 4000.0
    assert cap.Ag_mm2 > Ag_rect
    # la capacidad a flexión con aleta comprimida (M > 0) debería ser mayor que sin aleta
    r_flange = pm_dcr(cap, Pu_kN=500.0, Mu_kNm=3000.0)
    cap_rect = wall_capacity(WS_R6, STORY_R6, M28, hw_m=10.0, clear_cover_mm=20.0)
    r_rect = pm_dcr(cap_rect, Pu_kN=500.0, Mu_kNm=3000.0)
    assert r_flange.cd > r_rect.cd


def test_capacity_is_deterministic():
    """Dos capacidades con los mismos insumos producen idénticos límites y C/D."""
    a = _cap_r6()
    b = _cap_r6()
    assert a.P0_kN == b.P0_kN
    assert a.phiPn_max_kN == b.phiPn_max_kN
    r1 = pm_dcr(a, 2000.0, 4000.0)
    r2 = pm_dcr(b, 2000.0, 4000.0)
    assert r1.cd == pytest.approx(r2.cd, rel=1e-12)
