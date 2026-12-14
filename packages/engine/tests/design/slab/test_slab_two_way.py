"""Losa maciza en dos direcciones: Método Directo C.13.6, punzonamiento C.11.11 y niveles DES/DMO/DMI."""

import math

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.slab import (
    BarSpacing,
    FlatSlabColumn,
    PanelGeometry,
    SlabLoads,
    StripBars,
    TwoWayReinforcement,
    TwoWaySlabInput,
)
from engine.design.slab.punching import critical_section, polar_props
from engine.design.slab.serviceability import h_min_two_way_no_beams, h_min_two_way_with_beams
from engine.design.slab.twoway import analyze_panel, cs_fraction

M21 = Materials(21, 420)
EMPTY = DemandSet(())
SQ21 = math.sqrt(21)


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def opts(level):
    return DesignOptions(dissipation=Dissipation(level))


# Panel interior de losa plana 6 × 6 m, columnas 0.5 × 0.5, 4 vanos por dirección.
INTERIOR = PanelGeometry(6.0, 6.0, "continuous", "continuous", "continuous", "continuous",
                         cx_m=0.5, cy_m=0.5, n_spans_x=4, n_spans_y=4)
LOADS = SlabLoads(1.5, 2.0)
TOP5 = BarSpacing("#5", 200)
BOT4 = BarSpacing("#4", 250)
R_FLAT = TwoWayReinforcement(
    x_column=StripBars(BOT4, TOP5, TOP5), x_middle=StripBars(BOT4, BOT4, BOT4),
    y_column=StripBars(BOT4, TOP5, TOP5), y_middle=StripBars(BOT4, BOT4, BOT4), outer="x",
)


def test_ddm_panel_interior_a_mano():
    # h = 0.20: qD = 24·0.2 + 1.5 = 6.3; qu = max(8.82, 1.2·6.3 + 1.6·2 = 10.76) = 10.76 kN/m²
    # ln = 6 − 0.5 = 5.5 m; Mo = qu·l2·ln²/8 = 10.76·6·5.5²/8 = 244.12 kN·m (C.13.6.2.2)
    # Interior: −0.65·Mo = 158.68, +0.35·Mo = 85.44 (C.13.6.3.2)
    # Sin vigas: franja de columna 75 % del negativo y 60 % del positivo (C.13.6.4)
    # Ancho franja de columna = 2·6/4 = 3.0 m; franja central = 3.0 m
    an = analyze_panel(INTERIOR, 6.3, 2.0)
    Mo = 10.76 * 6 * 5.5**2 / 8
    assert an.Mo["x"] == pytest.approx(Mo)
    cs, ms = an.strip("x", "column"), an.strip("x", "middle")
    assert cs.width_m == pytest.approx(3.0) and ms.width_m == pytest.approx(3.0)
    assert cs.M_neg_start == pytest.approx(0.65 * 0.75 * Mo / 3.0)  # 39.67 kN·m/m
    assert cs.M_pos == pytest.approx(0.35 * 0.60 * Mo / 3.0)  # 17.09
    assert ms.M_neg_end == pytest.approx(0.65 * 0.25 * Mo / 3.0)  # 13.22
    assert ms.M_pos == pytest.approx(0.35 * 0.40 * Mo / 3.0)  # 11.39


def test_ddm_vano_extremo_y_fracciones_de_franja():
    # Borde exterior sin vigas y sin viga de borde: (−int, +, −ext) = (0.70, 0.52, 0.26) — Tabla C.13.6.3.3
    g = PanelGeometry(6.0, 6.0, "discontinuous", "continuous", "continuous", "continuous",
                      cx_m=0.5, cy_m=0.5, n_spans_x=4, n_spans_y=4)
    an = analyze_panel(g, 6.3, 2.0)
    Mo = an.Mo["x"]
    cs, ms = an.strip("x", "column"), an.strip("x", "middle")
    # βt = 0 ⇒ 100 % del negativo exterior en la franja de columna (C.13.6.4.2)
    assert cs.M_neg_start == pytest.approx(0.26 * Mo / 3.0)
    assert ms.M_neg_start == pytest.approx(0.0)
    assert cs.M_pos == pytest.approx(0.52 * 0.60 * Mo / 3.0)
    assert cs.M_neg_end == pytest.approx(0.70 * 0.75 * Mo / 3.0)
    # Interpolación C.13.6.4: αf1·l2/l1 ≥ 1 y l2/l1 = 2 ⇒ 45 %; = 0.5 ⇒ 90 %; βt = 1.25 ⇒ promedio
    assert cs_fraction("int_neg", 2.0, 1.5, 0) == pytest.approx(0.45)
    assert cs_fraction("pos", 0.5, 1.0, 0) == pytest.approx(0.90)
    assert cs_fraction("ext_neg", 1.0, 0.0, 1.25) == pytest.approx(0.875)


def test_ddm_no_aplicable_es_error_explicito():
    g = PanelGeometry(6.0, 6.0, "continuous", "continuous", "continuous", "continuous", cx_m=0.5, cy_m=0.5)
    with pytest.raises(ValueError, match="C.13.6.1.1"):
        analyze_panel(g, 6.3, 2.0)  # número de vanos no informado
    with pytest.raises(ValueError, match="C.13.6.1.5"):
        analyze_panel(INTERIOR, 3.0, 7.0)  # L > 2D


def test_punzonamiento_columna_interior_a_mano():
    inp = TwoWaySlabInput(M21, LOADS, INTERIOR, h_m=0.20, column=FlatSlabColumn(0.5, 0.5, "interior"))
    res = get("slab").check(inp, R_FLAT, EMPTY, opts("DMI"))
    p = by_id(res, "slab.punching")
    # d: x exterior #5 ⇒ 200 − 20 − 7.95 = 172.05; y interior ⇒ 200 − 20 − 15.9 − 7.95 = 156.15
    d = (172.05 + 156.15) / 2  # 164.1 mm
    b1 = 500 + d
    b0 = 4 * b1
    Vu = 10.76 * (36 - (b1 / 1e3) ** 2)  # 382.6 kN
    # Mu (C.13.6.9.2, luces iguales) = 0.07·(0.5·1.6·2.0)·6·5.5² = 20.33 kN·m; γv = 1 − 1/(1 + 2/3) = 0.40
    Mu = 0.07 * 0.5 * 3.2 * 6 * 5.5**2
    Jc = d * b1**3 / 6 + b1 * d**3 / 6 + d * b1 * b1**2 / 2  # fórmula cerrada ACI R11.11.7.2
    vu = Vu * 1e3 / (b0 * d) + 0.4 * Mu * 1e6 * (b1 / 2) / Jc
    # vc = min(0.17·3, 0.083(40·d/b0 + 2), 0.33)·√21 = 0.33·√21 = 1.512 MPa; φvc = 1.134 MPa
    vc = min(0.17 * 3, 0.083 * (40 * d / b0 + 2), 0.33) * SQ21
    assert p.demand == pytest.approx(vu, rel=1e-4)
    assert p.capacity == pytest.approx(0.75 * vc, rel=1e-4)
    assert polar_props(critical_section(500, 500, d, "interior"), "x")[0] == pytest.approx(Jc)


def test_seccion_critica_borde_y_esquina():
    cs = critical_section(400, 500, 150, "edge")  # b1 = 400 + 75, b2 = 500 + 150
    assert (cs.b1_mm, cs.b2_mm, cs.b0_mm, cs.alpha_s) == (475, 650, 2 * 475 + 650, 30)
    # Centroide desde el borde libre: x̄ = (2·b1·b1/2 + b2·b1)/(2b1 + b2) = 334.0 mm;
    # desde la cara interior: b1²/(2b1 + b2) = 141.0 mm = c_AB (ACI R11.11.7.2)
    xb = 475 * (475 + 650) / (2 * 475 + 650)
    J_ref = 2 * (150 * 475**3 / 12 + 475 * 150**3 / 12 + 475 * 150 * (475 / 2 - xb) ** 2) + 650 * 150 * (475 - xb) ** 2
    J, c = polar_props(cs, "x")
    assert J == pytest.approx(J_ref)
    assert c == pytest.approx(475**2 / (2 * 475 + 650))  # cara interior
    # Dirección paralela al borde: simétrica ⇒ c = b2/2
    assert polar_props(cs, "y")[1] == pytest.approx(325)
    corner = critical_section(400, 400, 150, "corner")
    assert corner.b0_mm == pytest.approx(2 * 475) and corner.alpha_s == 20


def test_h_min_dos_direcciones():
    # Tabla C.9.5(c), fy 420, sin ábacos: exterior sin viga de borde ln/30; interior ln/33; ≥ 125 mm
    assert h_min_two_way_no_beams(5.5, 420, "interior", False).value == pytest.approx(5500 / 33)
    assert h_min_two_way_no_beams(3.0, 420, "interior", False).value == 125.0
    assert h_min_two_way_no_beams(5.5, 350, "exterior_no_edge_beam", False).value == pytest.approx(5500 / 31.5)
    # Ec. C.9-13 (αfm > 2): ln(0.8 + fy/1400)/(36 + 9β), ≥ 90 mm
    assert h_min_two_way_with_beams(5.6, 420, 1.2, 3.0).value == pytest.approx(5600 * 1.1 / (36 + 10.8))
    # Ec. C.9-12 (0.2 < αfm ≤ 2): /(36 + 5β(αfm − 0.2)), ≥ 125 mm
    assert h_min_two_way_with_beams(5.6, 420, 1.0, 1.2).value == pytest.approx(5600 * 1.1 / 41)


def test_design_losa_plana_interior_dmi():
    inp = TwoWaySlabInput(M21, LOADS, INTERIOR, column=FlatSlabColumn(0.5, 0.5, "interior"))
    res = get("slab").design(inp, EMPTY, opts("DMI"))
    h = res.reinforcement.h_m
    assert h * 1e3 >= 5500 / 33 - 1e-6  # h_min C.9.5.3
    assert all(c.passes for c in res.checks)
    # Con h − 10 mm algo deja de cumplir (el diseño es el menor espesor)
    r = res.reinforcement.reinforcement
    if h - 0.01 >= 0.17:
        res_thin = get("slab").check(TwoWaySlabInput(M21, LOADS, INTERIOR, h_m=h - 0.01,
                                                     column=FlatSlabColumn(0.5, 0.5, "interior")), r, EMPTY, opts("DMI"))
        assert res_thin.status == "fail"
    # Capa exterior en la dirección corta (aquí iguales ⇒ x); separaciones ≤ min(2h, 450)
    assert r.outer == "x"
    for s in (r.x_column, r.x_middle, r.y_column, r.y_middle):
        assert s.bottom.s_mm <= min(2 * h * 1e3, 450)


def test_design_coeficientes_empresa_con_vigas():
    g = PanelGeometry(4.3, 5.3, "continuous", "continuous", "continuous", "continuous",
                      cx_m=0.3, cy_m=0.3, alpha_f_x=3.0, alpha_f_y=3.0)
    inp = TwoWaySlabInput(M21, LOADS, g, method="coefficients")
    res = get("slab").design(inp, EMPTY, opts("DMI"))
    assert all(c.passes for c in res.checks)
    assert any("ACI 318-63" in t.title for t in res.trace)  # criterio de empresa explícito en la memoria
    # m = 4.0/5.0 = 0.8, caso 2 ⇒ Ma− = 0.065·qu·4²
    h = res.reinforcement.h_m
    qu = 1.2 * (24 * h + 1.5) + 1.6 * 2.0
    assert by_id(res, "slab.x.middle.neg.start.flex").demand == pytest.approx(0.065 * qu * 16, rel=1e-6)


# ----------------------------------------------------------------- niveles de disipación


def test_des_losa_columna_en_srs_no_permitida():
    inp = TwoWaySlabInput(M21, LOADS, INTERIOR, h_m=0.2, column=FlatSlabColumn(0.5, 0.5, part_of_sfrs=True))
    with pytest.raises(ValueError, match="DES"):
        get("slab").check(inp, R_FLAT, EMPTY, opts("DES"))


def test_des_losa_plana_no_srs_exige_deriva_c21136():
    col = FlatSlabColumn(0.5, 0.5)
    inp = TwoWaySlabInput(M21, LOADS, INTERIOR, h_m=0.2, column=col)
    with pytest.raises(ValueError, match="C.21.13.6"):
        get("slab").check(inp, R_FLAT, EMPTY, opts("DES"))
    inp2 = TwoWaySlabInput(M21, LOADS, INTERIOR, h_m=0.2, column=FlatSlabColumn(0.5, 0.5, drift_ratio=0.02))
    res = get("slab").check(inp2, R_FLAT, EMPTY, opts("DES"))
    c = by_id(res, "slab.des.drift_punching")
    # Vug = (1.2·6.3 + 2.0)·(36 − 0.6641²) = 339.9 kN; φVc = 0.75·1.512·b0·d = 494.3 kN
    # límite = max(0.005, 0.035 − 0.05·339.9/494.3) = 0.00062 → 0.005… ⇒ 0.02 > límite ⇒ requiere refuerzo
    d = 164.1
    b1 = 500 + d
    Vug = (1.2 * 6.3 + 2.0) * (36 - (b1 / 1e3) ** 2)
    phiVc = 0.75 * 0.33 * SQ21 * 4 * b1 * d / 1e3
    assert c.limit == pytest.approx(max(0.005, 0.035 - 0.05 * Vug / phiVc), rel=1e-4)
    assert not c.passes
    # Con refuerzo de cortante declarado (C.21.13.6 (a)-(b)) cumple
    inp3 = TwoWaySlabInput(M21, LOADS, INTERIOR, h_m=0.2,
                           column=FlatSlabColumn(0.5, 0.5, drift_ratio=0.02, shear_reinforcement=True))
    assert by_id(get("slab").check(inp3, R_FLAT, EMPTY, opts("DES")), "slab.des.drift_punching").passes
    # DES también exige diafragma (C.21.11)
    assert by_id(res, "slab.des.diaphragm.thickness").passes


def test_dmo_losa_columna_srs_exige_momentos_sismicos_y_c2136():
    col = FlatSlabColumn(0.5, 0.5, part_of_sfrs=True)
    inp = TwoWaySlabInput(M21, LOADS, INTERIOR, column=col)
    with pytest.raises(ValueError, match="C.21.3.6"):
        get("slab").design(inp, EMPTY, opts("DMO"))
    seis = DemandSet((Demand("1.2D+1.0L+Ex", M3=180.0, M2=180.0, seismic=True),))
    res = get("slab").design(inp, seis, opts("DMO"))
    ids = {c.id for c in res.checks}
    for d in ("x", "y"):
        for k in ("transfer", "column_strip", "half_in_band", "top_continuous", "bottom_continuous"):
            assert f"slab.dmo.{k}.{d}" in ids
    assert "slab.dmo.gravity_punching" in ids
    assert all(c.passes for c in res.checks)
    r = res.reinforcement.reinforcement
    assert r.x_column.top_continuous is not None
    # ≥ 1/2 del superior dentro de c2 + 3h (C.21.3.6.3)
    assert by_id(res, "slab.dmo.half_in_band.x").value >= 1.0


@pytest.mark.parametrize("level", ["DES", "DMO", "DMI"])
def test_matriz_por_nivel_losa_plana_no_srs(level):
    col = FlatSlabColumn(0.5, 0.5, drift_ratio=0.004)
    inp = TwoWaySlabInput(M21, LOADS, INTERIOR, h_m=0.2, column=col)
    res = get("slab").check(inp, R_FLAT, EMPTY, opts(level))
    ids = {c.id for c in res.checks}
    assert "slab.punching" in ids and "slab.h_min" in ids  # C.11.11 / C.9.5.3: no varían
    assert ("slab.des.drift_punching" in ids) == (level == "DES")  # C.21.13.6 solo DES
    assert ("slab.des.diaphragm.thickness" in ids) == (level == "DES")  # C.21.11 solo DES
    assert not any(i.startswith("slab.dmo.") for i in ids)  # C.21.3.6 solo si es parte del SRS
    if level == "DES":
        assert by_id(res, "slab.des.drift_punching").passes  # 0.004 ≤ 0.005


def test_columna_de_borde_transfiere_03_mo():
    # Borde libre en x = 0 (columna de borde): Mu,x = 0.3·Mo (C.13.6.3.6) con l2 = Ly
    g = PanelGeometry(6.0, 6.0, "discontinuous", "continuous", "continuous", "continuous",
                      cx_m=0.5, cy_m=0.5, n_spans_x=4, n_spans_y=4, edge_beam=False)
    inp = TwoWaySlabInput(M21, LOADS, g, column=FlatSlabColumn(0.5, 0.5, "edge"))
    res = get("slab").design(inp, EMPTY, opts("DMI"))
    h = res.reinforcement.h_m
    qu = 1.2 * (24 * h + 1.5) + 1.6 * 2.0
    Mo = qu * 6 * 5.5**2 / 8
    tx = by_id(res, "slab.transfer.x")
    # γf = 1/(1 + 2/3·√(b1/b2)) con b1 = 500 + d/2 < b2 = 500 + d ⇒ 0.6 < γf < 0.65 ⇒ demanda = γf·0.3·Mo
    assert tx.demand < 0.3 * Mo and tx.demand > 0.5 * 0.3 * Mo
    assert all(c.passes for c in res.checks)
