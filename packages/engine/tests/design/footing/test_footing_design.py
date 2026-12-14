"""Zapatas — design()/check() de punta a punta (valores a mano NSR-10; ARCO no es la referencia)."""

import math

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, ElementType, get
from engine.design.common import Materials
from engine.design.footing import (
    Column,
    DirectionBars,
    Dowels,
    FootingGeometry,
    FootingInput,
    FootingReinforcement,
    PlanConstraints,
    SoilParams,
)

M21 = Materials(21, 420)
DMI = DesignOptions(dissipation=Dissipation.DMI)
REL = 1e-3


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def module():
    m = get("footing")
    assert m.element_type == ElementType.FOOTING and m.code == "NSR-10"
    return m


# ----------------------------------------------------------------- zapata concéntrica: design()

CONC = FootingInput(
    column=Column(0.4), materials=M21, soil=SoilParams(200.0, 18.0), Df_m=1.5,
    service_combos=("D+L",), factored_combos=("1.2D+1.6L",),
)
CONC_DS = DemandSet((Demand("D+L", P=800.0), Demand("1.2D+1.6L", P=1100.0)))


def test_diseno_concentrico_planta_espesor_y_refuerzo():
    res = module().design(CONC, CONC_DS, DMI)
    g = res.reinforcement.geometry
    r = res.reinforcement.reinforcement
    # Planta (h = 0.40): W = 24·0.4·A + 24·0.16·1.1 + 18·(A − 0.16)·1.1 = 29.4A + 1.056
    # (800 + W)/A ≤ 200 ⇒ A ≥ 801.056/170.6 = 4.6955 m² ⇒ B ≥ 2.167 ⇒ B = L = 2.20 m (2.15 da 202.7 kPa)
    assert (g.B_m, g.L_m, g.col_x_m, g.col_y_m) == (2.2, 2.2, 0.0, 0.0)
    assert by_id(res, "FTG-BRG").value == pytest.approx((801.056 / 4.84 + 29.4) / 200, rel=REL)
    # Espesor: gobierna punzonamiento. h = 0.40, #5 abajo (x), #4 arriba (y):
    # d = (317.05 + 302.75)/2 = 309.9 mm; b0 = 4(0.4 + 0.3099) = 2.8396 m
    # Vu = 1100 − 1100/4.84·0.7099² = 985.47 kN; vu = 985.47/(2.8396·0.3099) = 1119.9 kPa
    # φvc = 0.75·0.33·√21 = 1134.2 kPa ⇒ C/D = 1.013
    assert g.h_m == 0.4
    p = by_id(res, "FTG-PUNCH")
    assert p.value == pytest.approx(1.0128, rel=REL)
    # Flexión x: Mu = 227.27·2.2·0.9²/2 = 202.5 kN·m; d = 317.05 ⇒ Rn = 1.0174 MPa, ρ = 0.002496,
    # As = 1740.8 mm² > As,min = 0.0018·2200·400 = 1584 ⇒ 9#5 (1791 mm²)
    # Flexión y (capa superior, d = 302.75): As = 1828.6 ⇒ 15#4 (1935) es más liviano que 10#5 (1990)
    assert (r.x.bar, r.x.n, r.y.bar, r.y.n, r.bottom) == ("#5", 9, "#4", 15, "x")
    assert by_id(res, "FTG-FLEX-X").demand == pytest.approx(202.5, rel=REL)
    # Dovelas: 0.005·Ag = 800 mm² ⇒ 5#5 (barra de columna no informada ⇒ #5); DMI, Pu > 0 sin momento ⇒
    # traslapo a compresión 0.071·420·15.9 = 474 mm → proyección 500 mm (C.12.16.1)
    assert r.dowels == Dowels("#5", 5, 500.0)
    assert res.status == "ok"
    assert all(c.passes for c in res.checks)


def test_un_espesor_menor_falla_por_punzonamiento():
    # h = 0.35: d = 259.9 mm; b0 = 2.6396; Vu = 1100 − 227.27·0.6599² = 1001.0 kN
    # vu = 1001.0/(2.6396·0.2599) = 1459 kPa ⇒ C/D = 1134.2/1459 = 0.777 < 0.895 (punzonamiento gobierna)
    inp = FootingInput(**{**CONC.__dict__, "geometry": FootingGeometry(2.2, 2.2, 0.35)})
    reinf = FootingReinforcement(DirectionBars("#5", 9), DirectionBars("#4", 15), "x", Dowels("#5", 5, 500.0))
    res = module().check(inp, reinf, CONC_DS, DMI)
    p = by_id(res, "FTG-PUNCH")
    assert p.value == pytest.approx(0.777, rel=2e-3)
    assert not p.passes
    assert res.status == "fail"
    assert res.governing.id == "FTG-PUNCH"


# ----------------------------------------------------------------- zapata rectangular: banda C.15.4.4.2


def _rect_input(**kw):
    return FootingInput(
        column=Column(0.4), materials=M21, soil=SoilParams(250.0, 18.0), Df_m=0.5,
        service_combos=("S",), factored_combos=("U",), geometry=FootingGeometry(2.0, 3.0, 0.5), **kw,
    )


RECT_DS = DemandSet((Demand("S", P=850.0), Demand("U", P=1200.0)))


def test_banda_rectangular_uniforme_no_cumple_y_con_banda_cumple():
    # 2.0 (x) × 3.0 (y): barras x (cortas) repartidas en 3.0 m; Mu,x = 200·3·0.8²/2 = 192 kN·m
    # d_x (capa superior, y abajo con #5) = 500 − 75 − 15.9 − 7.95 = 401.15 ⇒ As,req = 1283 mm²
    # As,min = 0.0018·3000·500 = 2700 mm² gobierna. β = 1.5 ⇒ γs = 0.8 ⇒ banda (2.0 m) ≥ 2160 mm²
    # 14#5 uniformes = 2786 mm² ⇒ en la banda 2786·2/3 = 1857 < 2160 ⇒ NO cumple
    m = module()
    uni = FootingReinforcement(DirectionBars("#5", 14), DirectionBars("#5", 12), "y", Dowels("#5", 5, 500.0))
    b = by_id(m.check(_rect_input(), uni, RECT_DS, DMI), "FTG-BAND")
    assert b.capacity == pytest.approx(2786 * 2 / 3, rel=REL)
    assert b.demand == pytest.approx(2160, rel=REL)
    assert not b.passes
    # 11#5 en la banda (2189 mm²) + 3 fuera (s = (500 − 75)/1 = 425 mm ≤ 450) ⇒ cumple
    band = FootingReinforcement(DirectionBars("#5", 14, n_band=11), DirectionBars("#5", 12), "y", Dowels("#5", 5, 500.0))
    res = m.check(_rect_input(), band, RECT_DS, DMI)
    assert by_id(res, "FTG-BAND").passes
    assert by_id(res, "FTG-SMAX-X").passes
    assert res.reinforcement.layout_x.band.n_band == 11


def test_diseno_rectangular_coloca_banda_y_barras_largas_abajo():
    inp = FootingInput(
        column=Column(0.3, 0.6), materials=Materials(28, 420), soil=SoilParams(250.0, 18.0), Df_m=1.8,
        service_combos=("S",), factored_combos=("U",), constraints=PlanConstraints(aspect_L_over_B=1.6),
    )
    res = module().design(inp, DemandSet((Demand("S", P=1200.0), Demand("U", P=1650.0))), DMI)
    g, r = res.reinforcement.geometry, res.reinforcement.reinforcement
    assert g.L_m / g.B_m == pytest.approx(1.6, abs=0.03)
    assert r.bottom == "y"  # barras paralelas al lado largo en la capa inferior
    assert r.x.n_band is not None  # barras cortas con banda
    assert by_id(res, "FTG-BAND").passes
    assert res.status == "ok"


# ----------------------------------------------------------------- desarrollo


def _short_input():
    # 1.2×1.2×0.5, columna 0.40 ⇒ voladizo 0.40 m ⇒ disponible = 400 − 75 = 325 mm
    return FootingInput(
        column=Column(0.4), materials=M21, soil=SoilParams(400.0, 18.0), Df_m=0.5,
        service_combos=("S",), factored_combos=("U",), geometry=FootingGeometry(1.2, 1.2, 0.5),
    )


SHORT_DS = DemandSet((Demand("S", P=300.0), Demand("U", P=420.0)))


def test_desarrollo_recto_insuficiente():
    # #6 recta: cb = min(75 + 9.55, s/2 = 103) ⇒ (cb + Ktr)/db = 4.43 → 2.5; ψs = 0.8
    # ld = 420/(1.1·√21)·0.8/2.5·19.1 = 509.2 mm > 325 ⇒ C/D = 0.638 (NO cumple)
    r = FootingReinforcement(DirectionBars("#6", 6), DirectionBars("#6", 6), "x", Dowels("#5", 5, 500.0))
    ld = by_id(module().check(_short_input(), r, SHORT_DS, DMI), "FTG-LD-X")
    assert ld.demand == pytest.approx(509.2, rel=REL)
    assert ld.value == pytest.approx(325 / 509.2, rel=REL)
    assert not ld.passes


def test_desarrollo_con_gancho_cumple():
    # ldh = 0.24·420/√21·19.1·0.7 (rec. lateral ≥ 65 mm, C.12.5.3a) = 294.1 mm ≤ 325 ⇒ cumple
    r = FootingReinforcement(DirectionBars("#6", 6, hooked=True), DirectionBars("#6", 6, hooked=True), "x",
                             Dowels("#5", 5, 500.0))
    ld = by_id(module().check(_short_input(), r, SHORT_DS, DMI), "FTG-LD-X")
    assert ld.demand == pytest.approx(294.1, rel=REL)
    assert ld.passes


def test_diseno_con_voladizo_corto_usa_gancho_o_agranda_planta():
    inp = FootingInput(column=Column(0.4), materials=M21, soil=SoilParams(300.0, 18.0), Df_m=1.0,
                       service_combos=("S",), factored_combos=("U",))
    res = module().design(inp, DemandSet((Demand("S", P=200.0), Demand("U", P=280.0))), DMI)
    r = res.reinforcement.reinforcement
    assert res.status == "ok"
    assert r.x.hooked and r.y.hooked  # #4 recta: ld = 339 mm no cabe en voladizos < 0.42 m
    assert by_id(res, "FTG-LD-X").passes


# ----------------------------------------------------------------- excentricidad y lindero


def test_diseno_centrado_en_la_resultante():
    # Servicio permanente P = 1000, My = 100 ⇒ e = 0.10 m: la zapata se corre +0.10 m respecto a la columna
    inp = FootingInput(
        column=Column(0.4), materials=M21, soil=SoilParams(200.0, 18.0), Df_m=1.5,
        service_combos=("S",), factored_combos=("U",),
        constraints=PlanConstraints(center_on_resultant_combo="S"),
    )
    res = module().design(inp, DemandSet((Demand("S", P=1000.0, M3=100.0), Demand("U", P=1400.0, M3=140.0))), DMI)
    g = res.reinforcement.geometry
    assert g.col_x_m == pytest.approx(-0.10, abs=1e-3)
    assert res.status == "ok"


def test_diseno_medianera_con_lindero():
    inp = FootingInput(
        column=Column(0.4), materials=M21, soil=SoilParams(150.0, 18.0), Df_m=1.5,
        service_combos=("S",), factored_combos=("U",),
        constraints=PlanConstraints(max_xneg_m=0.2),
    )
    res = module().design(inp, DemandSet((Demand("S", P=500.0), Demand("U", P=700.0))), DMI)
    g = res.reinforcement.geometry
    assert g.col_x_m - 0.2 == pytest.approx(-g.B_m / 2, abs=1e-6)  # cara de la columna en el borde
    assert "borde" in by_id(res, "FTG-PUNCH").description
    assert any("viga de enlace" in w for w in res.warnings)


# ----------------------------------------------------------------- aplastamiento, dovelas, DES, contrato


def _std(geometry=FootingGeometry(2.0, 2.0, 0.5), column=Column(0.4)):
    return FootingInput(column=column, materials=M21, soil=SoilParams(600.0, 18.0), Df_m=0.5,
                        service_combos=("S",), factored_combos=("U",), geometry=geometry)


def test_aplastamiento_columna_gobierna():
    # A1 = 0.16; A2 = (0.4 + 2·0.8)² = 4.0 ⇒ √(A2/A1) = 5 → 2; zapata 0.65·0.85·21·0.16·2 = 3712.8 kN
    # columna 0.65·0.85·21·0.16 = 1856.4 kN ⇒ Pu = 2000: C/D = 0.928
    r = FootingReinforcement(DirectionBars("#5", 14), DirectionBars("#5", 14), "x", Dowels("#5", 5, 500.0))
    res = module().check(_std(), r, DemandSet((Demand("S", P=1000.0), Demand("U", P=2000.0))), DMI)
    br = by_id(res, "FTG-BEAR")
    assert br.capacity == pytest.approx(1856.4, rel=REL)
    assert br.value == pytest.approx(0.928, rel=REL)
    # Dovelas: max(0.005·Ag = 800, (2000 − 1856.4)/(0.65·420) = 526) = 800 mm² ≤ 5#5 = 995
    assert by_id(res, "FTG-DOWEL").demand == pytest.approx(800, rel=REL)


def test_sin_dovelas_no_cumple():
    r = FootingReinforcement(DirectionBars("#5", 14), DirectionBars("#5", 14), "x", None)
    res = module().check(_std(), r, DemandSet((Demand("S", P=600.0), Demand("U", P=800.0))), DMI)
    assert not by_id(res, "FTG-DOWEL").passes
    assert res.status == "fail"


@pytest.mark.parametrize(("h", "passes"), [(0.50, True), (0.45, False)])
def test_des_barras_de_columna_a_traccion(h, passes):
    # C.21.12.2.1: #8 con gancho: ldh = 0.24·420/√21·25.4·0.7 = 391.1 mm
    # disponible = h − 75 − 2·15.9 = 393.2 (h = 0.50) / 343.2 (h = 0.45)
    col = Column(0.4, bar="#8", n_bars=8)
    r = FootingReinforcement(DirectionBars("#5", 14), DirectionBars("#5", 14), "x", Dowels("#8", 8))
    res = module().check(_std(FootingGeometry(2.0, 2.0, h), col), r,
                         DemandSet((Demand("S", P=600.0), Demand("U", P=800.0))), DesignOptions())
    c = by_id(res, "FTG-COL-LDH")
    assert c.demand == pytest.approx(391.1, rel=REL)
    assert c.passes is passes


def test_cargas_faltantes_o_sin_clasificar_son_error():
    m = module()
    with pytest.raises(ValueError, match="sin demandas"):
        m.design(CONC, DemandSet((Demand("D+L", P=800.0),)), DMI)
    with pytest.raises(ValueError, match="sin clasificar"):
        m.design(CONC, DemandSet(CONC_DS.demands + (Demand("1.4D", P=900.0),)), DMI)
    with pytest.raises(ValueError, match="MAYORADAS"):
        m.design(FootingInput(**{**CONC.__dict__, "factored_combos": ()}), CONC_DS, DMI)
    with pytest.raises(ValueError, match="geometry"):
        m.check(CONC, FootingReinforcement(DirectionBars("#5", 9), DirectionBars("#5", 9)), CONC_DS, DMI)


def test_recubrimiento_menor_a_75_es_error():
    with pytest.raises(ValueError, match="C.7.7.1"):
        FootingInput(**{**CONC.__dict__, "cover_mm": 50.0})


def test_cd_no_usa_umbral_en_suelo_pero_si_en_estructura():
    res = module().design(CONC, CONC_DS, DMI)
    assert by_id(res, "FTG-BRG").kind == "ratio" and by_id(res, "FTG-BRG").limit == 1.0
    assert by_id(res, "FTG-PUNCH").limit == DMI.umbral_cd
    assert math.isfinite(by_id(res, "FTG-PUNCH").value)
