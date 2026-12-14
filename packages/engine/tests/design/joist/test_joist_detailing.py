"""Despiece de nervios (C.12.10–C.12.12) y deflexión de losas nervadas en dos direcciones (C.9.5.3.4)."""

import math
from dataclasses import replace

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.joist import (
    JoistGeometry,
    JoistInput,
    JoistReinforcement,
    RibbedPanelInput,
    RibSection,
)
from engine.design.slab.cutoffs import BarMark
from engine.design.slab.twoway import PanelGeometry, StripMoments, analyze_panel
from engine.design.slab.twoway_deflection import panel_deflection_mm, strip_deflection_mm

M21 = Materials(21, 420)
DMI = DesignOptions(dissipation=Dissipation.DMI)
L = 6.0
STATIONS = sorted({round(0.1 * k, 2) for k in range(61)} | {0.15, 5.85})
SQ21 = math.sqrt(21)


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def fixed_fixed(combo, w, seismic=False):
    return tuple(Demand(combo, station_m=x, M3=w * x * (L - x) / 2 - w * L**2 / 12, V2=w * (L / 2 - x),
                        seismic=seismic) for x in STATIONS)


def simple(combo, w):
    return tuple(Demand(combo, station_m=x, M3=w * x * (L - x) / 2, V2=w * (L / 2 - x)) for x in STATIONS)


SEC = RibSection(0.12, 0.45, 0.05, 0.70)
GEO = JoistGeometry(SEC, L, "both_ends", 0.15, 0.15, cross_rib_clear_spacing_m=3.0)
DS = DemandSet(fixed_fixed("U", 7.2) + fixed_fixed("D", 4.0) + fixed_fixed("L", 1.5))
INP = JoistInput(GEO, M21, ("U",), "D", "L", partitions="not_damageable")


# ----------------------------------------------------------------- despiece en una dirección


def test_corte_superior_biempotrado_punto_de_inflexion():
    res = get("joist").design(INP, DS, DMI)
    marks = {m.mark: m for m in res.reinforcement.marks}
    # Inflexión de la biempotrada: x(L − x)/2 = L²/12 ⇒ x = L(1/2 − √(1/12)) = 0.2113·L = 1.268 m
    # desde el eje; desde la cara (0.15): 1.118 m (cuerda entre estaciones de 0.1 m: 1.119).
    x_ip = L * (0.5 - math.sqrt(1 / 12)) - 0.15
    c = by_id(res, "joist.cutoff.top.i.inflection")
    assert f"x_inflexión = {x_ip:.3f}" in c.equation or f"x_inflexión = {x_ip + 0.001:.3f}" in c.equation
    # 1#5 superior: d = 450 − 20 − 7.95 = 422.05; max(d, 12db = 191, ln/16 = 5700/16 = 356) = 422 mm
    # ld (C.12.2.2, #5, favorable, ψt = 1.3: 414 mm de concreto debajo > 300):
    # 420·1.3/(2.1·√21)·15.9 = 902 mm < 1.118 + 0.422 = 1.540 ⇒ 1.55 m (redondeo a 50 mm)
    ld = 420 * 1.3 / (2.1 * SQ21) * 15.9
    assert by_id(res, "joist.cutoff.top.i.ld").value == pytest.approx(1550 / ld, rel=1e-3)
    assert marks["Si1"].x_to_m == pytest.approx(1.55)
    assert marks["Sj1"].x_from_m == pytest.approx(5.7 - 1.55)
    assert marks["Si1"].x_from_m == pytest.approx(-0.30) and marks["Si1"].continues_start
    # Inferior: 1#4 de cara a cara + 150 mm en cada apoyo (C.12.11.1); ln = 5.70
    assert (marks["I1"].x_from_m, marks["I1"].x_to_m, marks["I1"].n) == (-0.15, pytest.approx(5.85), 1)
    assert all(c.passes for c in res.checks if "cutoff" in c.id)


def test_check_falla_con_barra_superior_corta():
    res = get("joist").design(INP, DS, DMI)
    r = res.reinforcement
    short = tuple(replace(m, x_to_m=0.80) if m.mark == "Si1" else m for m in r.marks)
    chk = get("joist").check(INP, replace(r, marks=short), DS, DMI)
    # 0.80 m < x_ip + d = 1.54 m (C.12.12.3) y < ld = 0.902 m (C.12.12.2)
    assert not by_id(chk, "joist.cutoff.top.i.inflection").passes
    assert not by_id(chk, "joist.cutoff.top.i.ld").passes
    assert chk.status == "fail"
    # Sin despiece: aviso, sin verificaciones de corte
    none = get("joist").check(INP, replace(r, marks=None), DS, DMI)
    assert not any("cutoff" in c.id for c in none.checks)
    assert any("Despiece no suministrado" in w for w in none.warnings)


def test_grupos_cortados_con_carga_alta():
    ds = DemandSet(fixed_fixed("U", 22.0) + fixed_fixed("D", 12.0) + fixed_fixed("L", 3.0))
    sec = RibSection(0.15, 0.50, 0.05, 0.80)
    geo = JoistGeometry(sec, L, "both_ends", 0.15, 0.15, cross_rib_clear_spacing_m=3.0)
    inp = JoistInput(geo, M21, ("U",), "D", "L", partitions="not_damageable")
    res = get("joist").design(inp, ds, DMI)
    marks = res.reinforcement.marks
    tops_i = [m for m in marks if m.layer == "top" and m.x_from_m <= 0]
    assert len(tops_i) == 2  # grupo largo (≥ 1/3) + grupo cortado
    long_, cut = sorted(tops_i, key=lambda m: -m.x_to_m)
    n_tot = long_.n + cut.n
    assert long_.n == math.ceil(n_tot / 3)
    assert cut.x_to_m < long_.x_to_m
    # Todas las verificaciones de despiece del propio diseño cumplen (incl. C.12.10.5.1)
    assert all(c.passes for c in res.checks if "cutoff" in c.id or "anchorage" in c.id)


def test_des_nervio_a_columnas_dos_barras_continuas():
    ds = DemandSet(fixed_fixed("U", 7.2) + fixed_fixed("D", 4.0) + fixed_fixed("L", 1.5)
                   + fixed_fixed("E", 7.2, seismic=True))
    geo = replace(GEO, frames_into_columns=True)
    inp = JoistInput(geo, M21, ("U", "E"), "D", "L", partitions="not_damageable")
    res = get("joist").design(inp, ds, DesignOptions(dissipation=Dissipation.DES))
    marks = {m.mark: m for m in res.reinforcement.marks}
    # C.21.13.3 → C.21.5.2.1: 2 barras continuas arriba y abajo en todo el tramo
    assert marks["S0"].n == 2 and marks["S0"].x_from_m < 0 and marks["S0"].x_to_m > 5.7
    assert marks["I1"].n >= 2


def test_apoyo_exterior_gancho_y_apoyo_simple_c12113():
    ds = DemandSet(simple("U", 7.2) + simple("D", 4.0) + simple("L", 1.5))
    geo = JoistGeometry(SEC, L, "simple", 0.15, 0.15, cross_rib_clear_spacing_m=3.0, exterior_i=True)
    inp = JoistInput(geo, M21, ("U",), "D", "L", partitions="not_damageable")
    res = get("joist").design(inp, ds, DMI)
    # C.12.11.3 en ambos apoyos (sin momento negativo): ld ≤ 1.3·Mn/Vu + la, la = 150 − 150 = 0
    a = by_id(res, "joist.anchorage.bottom.i")
    rib = res.reinforcement.rib
    assert rib.top_i == {}
    assert a.passes
    # C.12.11.1 vano simple: ≥ 1/3 del As+ entra 150 mm
    assert "1/3" in by_id(res, "joist.cutoff.bottom.support").description


def test_anclaje_con_gancho_en_viga_de_borde():
    geo = replace(GEO, exterior_i=True)
    inp = replace(INP, geometry=geo)
    res = get("joist").design(inp, DS, DMI)
    c = by_id(res, "joist.anchorage.top.i")
    # #5: ldh = 0.24·420/√21·15.9 = 349.7 mm; disponible = 2·150 − 20 = 280 mm ⇒ no cumple
    assert c.demand == pytest.approx(0.24 * 420 / SQ21 * 15.9, rel=1e-3)
    assert c.capacity == pytest.approx(280.0)
    assert not c.passes
    m = next(m for m in res.reinforcement.marks if m.mark == "Si1")
    assert m.hook_start and m.x_from_m == pytest.approx(-0.28)


# ----------------------------------------------------------------- deflexión en dos direcciones


def const_ie(I):
    return lambda d, s, r, Ma: (I, I)


def test_franja_simple_parabola_5wl4_384ei():
    # Franja de 1 m sin momentos de extremo: M+ = wL²/8 ⇒ δ = 5wL⁴/(384·Ec·I)
    w, Ln, Ec, I = 10.0, 5.0, 21538.1, 4.0e8
    sm = StripMoments("x", "middle", 1.0, 0.0, w * Ln**2 / 8, 0.0)
    d, _ = strip_deflection_mm(sm, Ln, 1.0, Ec, const_ie(I))
    assert d == pytest.approx(5 * w * (Ln * 1e3) ** 4 / (384 * Ec * I), rel=1e-3)  # w kN/m = N/mm


def test_franja_con_momentos_de_extremo_forma_cerrada():
    # M(ξ) = −Mn + k·ξ(1−ξ), k = 4(M+ + Mn): δ = (10k/384 − Mn/8)·L²/(EI)
    Mn, Mp, Ln, Ec, I = 20.0, 12.0, 5.5, 21538.1, 3.0e8
    sm = StripMoments("x", "column", 2.0, Mn, Mp, Mn)
    d, _ = strip_deflection_mm(sm, Ln, 1.0, Ec, const_ie(I))
    k = 4 * (Mp + Mn)
    ref = (10 * k / 384 - Mn / 8) * 1e6 * (Ln * 1e3) ** 2 / (Ec * I)
    assert d == pytest.approx(ref, rel=1e-3)  # 120 estaciones, trapecios


def test_panel_vigas_cruzadas_combina_franjas():
    g = PanelGeometry(6.0, 6.0, "continuous", "continuous", "continuous", "continuous",
                      cx_m=0.5, cy_m=0.5, n_spans_x=4, n_spans_y=4)
    an = analyze_panel(g, 6.0, 2.0)
    Ec, I = 21538.1, 3.0e8
    pdf = panel_deflection_mm(an, g, 1.0, Ec, const_ie(I), I)

    def closed(sm):
        k = 4 * (sm.M_pos + (sm.M_neg_start + sm.M_neg_end) / 2)
        return (10 * k / 384 - sm.M_neg_start / 8) * 1e6 * 5500**2 / (Ec * I)

    cx, mx = closed(an.strip("x", "column")), closed(an.strip("x", "middle"))
    # Panel cuadrado: δ = ½[(δc,x + δm,y) + (δc,y + δm,x)] = δc + δm
    assert pdf.delta_mm == pytest.approx(cx + mx, rel=1e-3)


def ribbed(**kw):
    p = PanelGeometry(6.0, 6.0, "continuous", "continuous", "continuous", "continuous",
                      cx_m=0.5, cy_m=0.5, n_spans_x=4, n_spans_y=4)
    base = dict(bw_m=0.12, h_m=0.40, tf_m=0.05, spacing_x_m=0.8, spacing_y_m=0.8, materials=M21,
                qD_super=2.0, qL=2.0, method="ddm")
    base.update(kw)
    return RibbedPanelInput(p, **base)


def test_panel_nervado_deflexion_y_opcion_h_min():
    res = get("joist").design(ribbed(), None, DMI)
    live, after = by_id(res, "joist.panel.defl.live"), by_id(res, "joist.panel.defl.after")
    # Límites con la luz libre larga ln = 5.5 m: L/360 = 15.28 mm, L/480 = 11.46 mm
    assert "15.28" in live.equation and "11.46" in after.equation
    assert live.passes and after.passes
    assert "Informativo" in by_id(res, "joist.h_min").note
    # El usuario opta por h_min: sin cálculo de deflexiones
    res2 = get("joist").design(ribbed(deflection="h_min"), None, DMI)
    assert not any("defl" in c.id for c in res2.checks)


def test_panel_bajo_h_min_aceptado_si_deflexion_cumple_c9534():
    # h = 0.25 ⇒ h_eq ≈ h_min = 5500/33 = 167 mm (inercia equivalente de la T) — verificar con el check
    res = get("joist").design(ribbed(h_m=0.25, qL=1.8), None, DMI)
    h = by_id(res, "joist.h_min")
    defl_ok = all(c.passes for c in res.checks if "defl" in c.id)
    if h.value < 1.0:
        assert h.passes == defl_ok
        if defl_ok:
            assert "C.9.5.3.4" in h.note
    res2 = get("joist").design(ribbed(h_m=0.25, qL=1.8, deflection="h_min"), None, DMI)
    assert by_id(res2, "joist.h_min").passes == (by_id(res2, "joist.h_min").value >= 1.0)
