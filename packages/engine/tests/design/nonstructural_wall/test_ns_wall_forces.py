"""Muros no estructurales — Fp (A.9.4), mampostería (Título D) y anclajes (C-D), contra cálculo a mano."""

import math

import pytest

from engine.design import Dissipation
from engine.design.common.rebar import bar
from engine.design.nonstructural_wall import (
    AnchorSlab,
    Dowel,
    GroutFill,
    HazardZone,
    Installation,
    Masonry,
    NSWallSite,
    UseGroup,
)
from engine.design.nonstructural_wall.anchorage import anchorage_type, dowel_shear
from engine.design.nonstructural_wall.inputs import AnchorageType, NSWallKind, PerformanceGrade
from engine.design.nonstructural_wall.levels import level_rules, table_row
from engine.design.nonstructural_wall.masonry import (
    flexure_reinforced,
    ft_allowable,
    ld_grout,
    shear_capacity,
    slenderness_Re,
    unreinforced_stress,
)
from engine.design.nonstructural_wall.seismic_force import ax_at, fp

REL = 1e-3
# Sitio de la referencia ARCO §7.1 (Aa = 0.20, Sa = 0.60, As = 0.25) con Fa = 1.25, I = 1.0
SITE = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=0.60, hn_m=10.0, use_group=UseGroup.II)
MAS = Masonry(t_m=0.12, fm_MPa=10.0, gamma_kN_m3=20.0, grout=GroutFill.NONE, t_eff_m=0.071)


# ------------------------------------------------------------------------- A.9.4.2


def test_ax_piecewise_A942():
    # As = Aa·Fa·I = 0.25; heq = 0.75·10 = 7.5
    assert SITE.As == pytest.approx(0.25)
    assert SITE.heq == pytest.approx(7.5)
    # hx = 5 ≤ heq: 0.25 + (0.60 − 0.25)·5/7.5 = 0.48333
    assert ax_at(SITE, 5.0).value == pytest.approx(0.483333, rel=REL)
    # hx = 10 > heq: 0.60·10/7.5 = 0.80
    assert ax_at(SITE, 10.0).value == pytest.approx(0.80, rel=REL)
    # A.9.4.8: en la base o por debajo, ax = Aa·I = 0.20
    c = ax_at(SITE, -3.0)
    assert c.value == pytest.approx(0.20) and c.clause == "A.9.4.8"


def test_As_includes_importance_and_override():
    s = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.5, Sa_g=0.90, hn_m=10.0, use_group=UseGroup.IV)
    assert s.As == pytest.approx(0.375)  # A.2.6-7 a T = 0: Aa·Fa·I
    # hx = 5: 0.375 + (0.90 − 0.375)·5/7.5 = 0.725
    assert ax_at(s, 5.0).value == pytest.approx(0.725, rel=REL)
    s2 = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=0.60, hn_m=10.0, use_group=UseGroup.II, As_g=0.30)
    assert s2.As == 0.30


def test_fp_main_and_minimum_A941():
    # Wp = 20·0.12·2.5 = 6 kN/m; ax = 0.80, ap = 1, Rp = 1.5 ⇒ Fp = 0.8·6/1.5 = 3.20 (ARCO §7.1 piso 4)
    f, gov_min = fp(SITE, 0.80, 1.0, 1.5, 6.0)
    assert f.value == pytest.approx(3.20, rel=REL) and not gov_min
    # Rp = 6 (anclaje dúctil), ax = 0.25: 0.25·6/6 = 0.25 < Aa·I/2·Wp = 0.10·6 = 0.60 ⇒ gobierna el mínimo
    f, gov_min = fp(SITE, 0.25, 1.0, 6.0, 6.0)
    assert f.value == pytest.approx(0.60, rel=REL) and gov_min


def test_I_only_in_minimum_D2():
    # D-2 resuelto con el texto de A.9.4-1: la rama principal NO lleva I.
    s = NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.5, Sa_g=0.60, hn_m=10.0, use_group=UseGroup.IV)
    f, _ = fp(s, 0.80, 1.0, 1.5, 6.0)
    assert f.value == pytest.approx(3.20, rel=REL)  # igual que con I = 1.0


def test_hazard_zone_A23():
    assert NSWallSite(0.10, 0.10, 1.0, 1.0, 0.25, 10, UseGroup.I).zone == HazardZone.BAJA
    assert NSWallSite(0.15, 0.20, 1.0, 1.0, 0.25, 10, UseGroup.I).zone == HazardZone.INTERMEDIA
    assert NSWallSite(0.25, 0.20, 1.0, 1.0, 0.25, 10, UseGroup.I).zone == HazardZone.ALTA


def test_missing_seismic_inputs_raise():
    with pytest.raises(ValueError):
        NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=0.0, hn_m=10.0, use_group=UseGroup.II)
    with pytest.raises(ValueError):
        NSWallSite(Aa=0.20, Av=0.20, Fa=1.25, I=1.0, Sa_g=float("nan"), hn_m=10.0, use_group=UseGroup.II)
    with pytest.raises(ValueError):  # t_eff obligatorio si no está todo inyectado
        Masonry(t_m=0.12, fm_MPa=10.0, gamma_kN_m3=20.0, grout=GroutFill.NONE)


# ------------------------------------------------------------------------- Tabla A.9.5-1 (regresión D-3)


def test_table_A951_ap_by_element_not_by_grouting_D3():
    # ARCO asignaba ap = 2.5 a los divisorios SIN INYECTAR (bug D-3). En la tabla, ap depende del elemento.
    assert table_row(NSWallKind.PARTITION_FULL, False).ap == 1.0
    assert table_row(NSWallKind.PARTITION_FULL, True).ap == 1.0
    assert table_row(NSWallKind.PARTITION_PARTIAL, False).ap == 2.5
    assert table_row(NSWallKind.PARAPET, False).ap == 2.5
    # anclaje mínimo por grado
    row = table_row(NSWallKind.PARAPET, True)
    assert row.anchorage(PerformanceGrade.SUPERIOR) == AnchorageType.DUCTILE
    assert row.anchorage(PerformanceGrade.BUENO) == AnchorageType.NON_DUCTILE
    # fachada no reforzada: no permitida en Superior y Bueno
    assert table_row(NSWallKind.FACADE, False).anchorage(PerformanceGrade.SUPERIOR) is None
    assert table_row(NSWallKind.FACADE, False).anchorage(PerformanceGrade.BAJO) == AnchorageType.NON_DUCTILE


# ------------------------------------------------------------------------- Título D


def test_reinforced_flexure_D57():
    # #3 @ 1.0 m, celdas reforzadas inyectadas, t = 0.12, h = 2.5 m apoyado arriba y abajo.
    # b = min(s, 6t) = min(1000, 720) = 720 mm; d = 60 mm; Pu = 0.9·(20·0.12·2.5/2) = 2.7 kN/m ⇒ 2700 N/barra
    # a = (71·420 + 2700)/(0.80·10·720) = 32520/5760 = 5.6458 mm
    # Mn = 32520·(60 − 2.8229)/1e6 = 1.85940 kN·m por barra = por metro (s = 1 m)
    # Re = 1 − (2.5/(42·0.12))² = 1 − 0.246064 = 0.753936; φReMn = 0.80·0.753936·1.85940 = 1.12148
    r = flexure_reinforced(MAS, GroutFill.REINFORCED_CELLS, bar("#3"), 1.0, 2.7, 2.5)
    assert r.b_bar_mm == pytest.approx(720.0)
    assert r.a_mm == pytest.approx(5.6458, rel=REL)
    assert r.Mn == pytest.approx(1.85940, rel=REL)
    assert r.Re == pytest.approx(0.753936, rel=REL)
    assert r.phi_Re_Mn == pytest.approx(1.12148, rel=REL)
    # ρb = 0.80·10·0.85·0.003/(0.003 + 0.0021)/420 = 0.0095238; ρ = 71/(720·60) = 0.0016435
    assert r.rho_b == pytest.approx(0.0095238, rel=REL)
    assert r.rho == pytest.approx(0.0016435, rel=REL)


def test_effective_width_fully_grouted_is_spacing():
    r = flexure_reinforced(MAS, GroutFill.FULL, bar("#3"), 1.0, 0.0, 2.5)
    assert r.b_bar_mm == pytest.approx(1000.0)


def test_slenderness_D552():
    assert slenderness_Re(2.5, 0.12).value == pytest.approx(0.753936, rel=REL)
    # voladizo h = 2 m ⇒ h' = 4 m, h'/t = 33.3 > 30 ⇒ (21·0.12/4)² = 0.396900
    assert slenderness_Re(4.0, 0.12).value == pytest.approx(0.3969, rel=REL)


def test_shear_D574_uses_effective_area():
    # φVn = 0.60·√10·1000·71/6 = 22.449 kN/m (sin inyectar, t_ef = 71 mm)
    assert shear_capacity(MAS, GroutFill.NONE).value == pytest.approx(22.449, rel=REL)
    # todo inyectado: 0.60·√10·120000/6 = 37.947 (= valor de ARCO §7.1 con t_ef = t)
    assert shear_capacity(MAS, GroutFill.FULL).value == pytest.approx(37.947, rel=REL)


def test_unreinforced_ASD_D15():
    # Paño inferior (hx = 2.5): ax = 0.25 + 0.35·2.5/7.5 = 0.366667; Fp = 0.366667·6/1.5 = 1.466667
    # M_E = Fp·h/8 = 0.458333; 0.7·M = 0.320833 kN·m; S = 1000·71²/6 = 840166.7 mm³ ⇒ fb = 0.381871
    # fa = 0.6·(6/2)e3/71000 = 0.025352 ⇒ ft = 0.356519 MPa > Ft = 0.17 (Tabla D-1.5-1)
    ft_net, fb, _ = unreinforced_stress(MAS, GroutFill.NONE, 0.320833, 0.6 * 3.0)
    assert fb == pytest.approx(0.381871, rel=REL)
    assert ft_net == pytest.approx(0.356519, rel=REL)
    assert ft_allowable(MAS, GroutFill.NONE).value == 0.17
    assert ft_allowable(MAS, GroutFill.FULL).value == 0.45


def test_development_in_grout_D421():
    # #4: K = min(60 − 6.35, 5·12.7) = 53.65; ld = 1.5·12.7²·420/(53.65·√10) = 101612.7/169.656 = 598.93 mm
    assert ld_grout(bar("#4"), MAS).value == pytest.approx(598.93, rel=REL)


# ------------------------------------------------------------------------- Anclajes C-D por nivel


SLAB = AnchorSlab(21.0, Installation.POST_INSTALLED)


def test_anchorage_type_by_embedment_A949():
    assert anchorage_type(None) == AnchorageType.WET
    assert anchorage_type(Dowel("#3", 1.0, 75.0)) == AnchorageType.NON_DUCTILE  # 75/9.5 = 7.9 ≤ 8
    assert anchorage_type(Dowel("#3", 1.0, 80.0)) == AnchorageType.DUCTILE  # 8.4 > 8
    assert AnchorageType.DUCTILE.Rp == 6.0 and AnchorageType.NON_DUCTILE.Rp == 1.5 and AnchorageType.WET.Rp == 0.5


def test_dowel_steel_governs_same_all_levels():
    # #3, hef = 75, s = 1 m. Acero: 0.65·0.6·71·550 = 15.230 kN.
    # Nb = 7·√21·75^1.5 = 20.836 kN; ANc/ANco = 1; kcp = 2 ⇒ φVcp = 0.70·2·20.836 = 29.170 kN
    # DES/DMO: 0.75·29.170 = 21.878 ≥ 15.230 ⇒ gobierna el acero dúctil; DMI igual.
    d = Dowel("#3", 1.0, 75.0)
    for lvl in Dissipation:
        c = dowel_shear(d, SLAB, level_rules(lvl))
        assert c.steel_kN == pytest.approx(15.230, rel=REL)
        assert c.pryout_kN == pytest.approx(29.170, rel=REL)
        assert c.phi_V_kN == pytest.approx(15.230, rel=REL)
        assert c.ductile_controlled


def test_dowel_concrete_governs_differs_by_level_CD33():
    # #4, hef = 50 mm: acero 0.65·0.6·129·550 = 27.671 kN; Nb = 7·√21·50^1.5 = 11.341 kN; kcp = 1
    # φVcp = 0.70·11.341 = 7.939 kN.
    # DMI: φVn = 7.939. DMO/DES: 0.75·7.939 = 5.954 < acero ⇒ C-D.3.3.6: 0.4·5.954 = 2.382 kN.
    d = Dowel("#4", 1.0, 50.0)
    dmi = dowel_shear(d, SLAB, level_rules(Dissipation.DMI))
    dmo = dowel_shear(d, SLAB, level_rules(Dissipation.DMO))
    des = dowel_shear(d, SLAB, level_rules(Dissipation.DES))
    assert dmi.steel_kN == pytest.approx(27.671, rel=REL)
    assert dmi.phi_V_kN == pytest.approx(7.939, rel=REL)
    assert dmo.phi_V_kN == pytest.approx(2.382, rel=REL)
    assert des.phi_V_kN == pytest.approx(2.382, rel=REL)
    assert not des.ductile_controlled


def test_dowel_edge_breakout_CD62():
    # #3, hef = 75, s = 0.4 m, ca1 = 100 mm, losa 150 mm, preinstalada (kc = 10), DMI.
    # Vb = 0.6·(75/9.5)^0.2·√9.5·√21·100^1.5 = 0.6·1.51216·3.08221·4.58258·1000 = 12.8156 kN
    # Avc = min(400, 300)·min(150, 150) = 45000; Avco = 4.5·100² = 45000 ⇒ 1; ψh = 1 (ha = 1.5ca1)
    # φVcb = 0.70·12.8156 = 8.971 kN; φVsa = 15.230; cabeceo con borde: ψed = 0.7 + 0.3·100/112.5 = 0.96667,
    # ANc = min(400, 225)·(100 + 112.5) = 47812.5; ANco = 50625; Nb = 10·√21·75^1.5 = 29.765 kN
    # Ncb = 0.94444·0.96667·29.765 = 27.174 ⇒ φVcp = 0.70·2·27.174 = 38.04 ⇒ gobierna el borde 8.971 kN.
    slab = AnchorSlab(21.0, Installation.CAST_IN, edge_distance_mm=100.0, slab_thickness_mm=150.0)
    c = dowel_shear(Dowel("#3", 0.4, 75.0), slab, level_rules(Dissipation.DMI))
    assert c.breakout_kN == pytest.approx(8.971, rel=2e-3)
    assert c.pryout_kN == pytest.approx(38.04, rel=2e-3)
    assert c.phi_V_kN == pytest.approx(8.971, rel=2e-3)
    assert math.isclose(c.steel_kN, 15.230, rel_tol=REL)
