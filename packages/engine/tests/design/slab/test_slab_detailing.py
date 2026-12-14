"""Despiece (C.12.10–C.12.12, Fig. C.13.3.8) y deflexión de paneles en dos direcciones (C.9.5.3.4)."""

import math
from dataclasses import replace

import pytest

from engine.design import DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.common.development import ld_simplified
from engine.design.common.rebar import bar
from engine.design.slab import (
    BarSpacing,
    FlatSlabColumn,
    OneWayReinforcement,
    OneWaySlabInput,
    PanelGeometry,
    SlabLoads,
    TwoWaySlabInput,
)
from engine.design.slab.cutoffs import BarMark, bottom_cut_requirements, top_requirements
from engine.design.slab.twoway import StripMoments, analyze_panel
from engine.design.slab.twoway_deflection import strip_deflection_mm

M21 = Materials(21, 420)
EMPTY = DemandSet(())
DMI = DesignOptions(dissipation=Dissipation.DMI)
EC = 4700 * math.sqrt(21)


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def test_punto_de_inflexion_viga_empotrada_y_extension_c12123():
    # Empotrada-empotrada con carga uniforme: M(x) = w(6Lx − 6x² − L²)/12 ⇒ inflexión en
    # x = L(1/2 − √3/6) = 0.2113·L. L = 5 m ⇒ 1.0566 m.
    L, w = 5.0, 10.0
    xs = [L * i / 1000 for i in range(1001)]
    hog = [-w * (6 * L * x - 6 * x * x - L * L) / 12 for x in xs]  # −M con signo
    req = top_requirements(xs, hog, side="start", ln_m=L, d_mm=125, db_mm=12.7, ld_mm=500, phiMn_cont=None)
    # extensión = max(d = 125, 12db = 152.4, ln/16 = 312.5) = 312.5 mm ⇒ 1.0566 + 0.3125 = 1.3691 m
    assert req["cont"].required_m == pytest.approx(L * (0.5 - math.sqrt(3) / 6) + 0.3125, abs=2e-3)
    # simétrico en el extremo final
    req_e = top_requirements(xs, hog, side="end", ln_m=L, d_mm=125, db_mm=12.7, ld_mm=500, phiMn_cont=None)
    assert req_e["cont"].required_m == pytest.approx(req["cont"].required_m, abs=1e-3)
    # grupo cortado: M = wL²/12 = 20.83 en la cara; φMn,cont = 10 ⇒ w(6Lx − 6x² − L²)/12 = −10 ⇒
    # 6x² − 30x + 25 − 12 = 0 ⇒ x = (30 − √(900 − 312))/12 = 0.4793 m; + max(d, 12db) = 0.1524
    r2 = top_requirements(xs, hog, side="start", ln_m=L, d_mm=125, db_mm=12.7, ld_mm=500, phiMn_cont=10.0)
    x_th = (30 - math.sqrt(900 - 312)) / 12
    assert r2["theoretical"].required_m == pytest.approx(x_th, abs=2e-3)
    assert r2["cut"].required_m == pytest.approx(max(x_th + 0.1524, 0.5), abs=2e-3)
    # el continuo tiene además ld más allá del punto teórico (C.12.10.4)
    assert r2["cont"].required_m >= x_th + 0.5 - 1e-9


def test_corte_inferior_c12103_y_ld_desde_maximo():
    # Vano simple M = w·x(L−x)/2, L = 4, w = 10 ⇒ Mmax = 20 en x = 2. φMn,cont = 15 ⇒
    # x(4 − x) = 3 ⇒ x = 1 y 3; ± max(d, 12db) = 0.15; ld = 1.2 m desde x = 2 ⇒ [0.80, 3.20]
    xs = [4 * i / 400 for i in range(401)]
    sag = [10 * x * (4 - x) / 2 for x in xs]
    a, b, _ = bottom_cut_requirements(xs, sag, d_mm=150, db_mm=12.7, ld_mm=1200, phiMn_cont=15.0)
    assert (a, b) == pytest.approx((0.80, 3.20), abs=1e-6)
    assert bottom_cut_requirements(xs, sag, d_mm=150, db_mm=12.7, ld_mm=500, phiMn_cont=25.0) is None


def _end_span():
    return OneWaySlabInput(M21, SlabLoads(1.5, 2.0), ln_m=3.6, span_type="end", h_m=0.15,
                           exterior_support="spandrel", n_spans=3)


def test_design_una_direccion_genera_marcas_que_cumplen():
    res = get("slab").design(_end_span(), EMPTY, DMI)
    r = res.reinforcement.reinforcement
    marks = {m.mark: m for m in r.marks}
    # inferior continuo ≥ 150 mm en cada apoyo (C.12.11.1)
    assert marks["I-cont"].x_from_m == pytest.approx(-0.15) and marks["I-cont"].x_to_m == pytest.approx(3.75)
    # superior en el apoyo interior (end): continúa sobre el apoyo; en el exterior: gancho
    assert marks["S-end-cont"].continues_end and marks["S-start-cont"].hook_start
    # Extensión del grupo continuo del apoyo interior: ≥ ln/16 = 225 mm más allá de la inflexión y ≥ ld
    ld = ld_simplified(bar(marks["S-end-cont"].bar), M21).value / 1e3
    assert 3.6 - marks["S-end-cont"].x_from_m >= max(ld, 0.225)
    assert all(c.passes for c in res.checks)
    assert any(c.id.startswith("slab.cutoff.top.end") for c in res.checks)


def test_check_barra_superior_corta_falla():
    res = get("slab").design(_end_span(), EMPTY, DMI)
    r = res.reinforcement.reinforcement
    short = tuple(replace(m, x_from_m=3.6 - 0.30) if m.mark.startswith("S-end") else m for m in r.marks)
    chk = get("slab").check(_end_span(), replace(r, marks=short), EMPTY, DMI)
    assert chk.status == "fail"
    assert not by_id(chk, "slab.cutoff.top.end.cont").passes
    # sin despiece: aviso, no se inventa
    chk2 = get("slab").check(_end_span(), replace(r, marks=None), EMPTY, DMI)
    assert any("Despiece no suministrado" in w for w in chk2.warnings)


def test_apoyo_simple_c12113():
    inp = OneWaySlabInput(M21, SlabLoads(1.5, 2.0), ln_m=3.0, span_type="simple", h_m=0.15)
    r = OneWayReinforcement(bottom=BarSpacing("#4", 200), temperature=BarSpacing("#3", 260),
                            marks=(BarMark("I-cont", "#4", "bottom", "@ 200 mm", -0.15, 3.15, "C.12.11.1", s_mm=200),))
    res = get("slab").check(inp, r, EMPTY, DMI)
    c = by_id(res, "slab.anchorage.start")
    # Mn = 645·420·(123.65 − 7.588)/1e6 = 31.44 kN·m/m; Vu (cara) = 9.32·1.5 = 13.98 kN/m
    # 1.3·Mn/Vu = 2.924 m ≥ ld(#4) = 420·12.7/(2.1·√21) = 554 mm
    Mn = 645 * 420 * (123.65 - 645 * 420 / (0.85 * 21 * 1000) / 2) / 1e6
    assert c.capacity == pytest.approx(1.3 * Mn / 13.98 * 1e3, rel=1e-3)
    assert c.demand == pytest.approx(420 * 12.7 / (2.1 * math.sqrt(21)), rel=1e-3)
    assert by_id(res, "slab.cutoff.bottom.start").passes


INTERIOR = PanelGeometry(6.0, 6.0, "continuous", "continuous", "continuous", "continuous",
                         cx_m=0.5, cy_m=0.5, n_spans_x=4, n_spans_y=4)


def test_fig_c1338_losa_plana():
    inp = TwoWaySlabInput(M21, SlabLoads(1.5, 2.0), INTERIOR, column=FlatSlabColumn(0.5, 0.5))
    res = get("slab").design(inp, EMPTY, DMI)
    m = {k.mark: k for k in res.reinforcement.reinforcement.marks}
    # ln = 5.5: franja de columna 50 % ≥ 0.30ln = 1.65 m, 50 % ≥ 0.20ln = 1.10 m; central 100 % ≥ 0.22ln = 1.21 → 1.25
    assert m["xC-top-start-long"].length_m == pytest.approx(1.65)
    assert m["xC-top-start-short"].length_m == pytest.approx(1.10)
    assert m["xM-top-start-long"].length_m == pytest.approx(1.25)
    assert m["xC-top-start-long"].s_mm == 2 * res.reinforcement.reinforcement.x_column.top_start.s_mm
    assert m["yM-bot"].x_from_m == pytest.approx(-0.15) and m["yM-bot"].x_to_m == pytest.approx(5.65)
    assert all(c.passes for c in res.checks)


def test_flecha_franja_parabolica_igual_a_5wl4_384ei():
    # Franja de 1 m sin momentos negativos: M+ = wL²/8 ⇒ δ = 5wL⁴/(384·Ec·Ig)
    w, L, h = 8.0, 5.0, 200.0
    Ig = 1000 * h**3 / 12
    sm = StripMoments("x", "middle", 1.0, 0.0, w * L**2 / 8, 0.0)
    d, _ = strip_deflection_mm(sm, L, 1.0, EC, lambda *a: (Ig, Ig))
    assert d == pytest.approx(5 * w * 5000**4 / (384 * EC * Ig), rel=1e-3)


def test_deflexion_panel_interior_vigas_cruzadas_a_mano():
    # h = 0.30, qD = 7.2 + 1.0 = 8.2, qL = 1.0 ⇒ qu = 11.44; servicio D+L sin fisurar (Ma < Mcr = 42.6)
    inp = TwoWaySlabInput(M21, SlabLoads(1.0, 1.0), INTERIOR, h_m=0.30, column=FlatSlabColumn(0.5, 0.5))
    res = get("slab").design(inp, EMPTY, DMI)
    an = analyze_panel(INTERIOR, 8.2, 1.0)
    Ig = 1000 * 300**3 / 12
    EI = EC * Ig  # por metro, N·mm²

    def delta(sm, q):
        # parábola de M−n en los extremos a M+p en el centro: δ = L²/EI·[5/48(Mp + Mn) − Mn/8]
        s = q / an.qu
        Mn, Mp = sm.M_neg_start * s * 1e6, sm.M_pos * s * 1e6
        return 5500**2 / EI * (5 / 48 * (Mp + Mn) - Mn / 8)

    dD = delta(an.strip("x", "column"), 8.2) + delta(an.strip("x", "middle"), 8.2)
    dDL = delta(an.strip("x", "column"), 9.2) + delta(an.strip("x", "middle"), 9.2)
    assert by_id(res, "slab.defl.live").value == pytest.approx(dDL - dD, rel=2e-3)
    assert by_id(res, "slab.defl.after").value == pytest.approx(2 * dD + (dDL - dD), rel=2e-3)
    assert by_id(res, "slab.defl.after").limit == pytest.approx(5500 / 480)


def test_opcion_h_min_sin_calculo_y_calculo_permite_menor_espesor():
    base = dict(column=FlatSlabColumn(0.5, 0.5))
    res_c = get("slab").design(TwoWaySlabInput(M21, SlabLoads(1.5, 2.0), INTERIOR, **base), EMPTY, DMI)
    res_h = get("slab").design(TwoWaySlabInput(M21, SlabLoads(1.5, 2.0), INTERIOR, deflection="h_min", **base), EMPTY, DMI)
    assert "slab.defl.live" in {c.id for c in res_c.checks}
    assert "slab.defl.live" not in {c.id for c in res_h.checks}
    assert res_h.reinforcement.h_m * 1e3 >= 5500 / 33 - 1e-6
    assert res_c.reinforcement.h_m <= res_h.reinforcement.h_m
    assert all(c.passes for c in res_c.checks)
