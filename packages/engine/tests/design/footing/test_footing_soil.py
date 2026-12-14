"""Zapatas — presión de contacto y verificaciones geotécnicas (cálculo a mano, NSR-10 C.15.2.2 / H.4)."""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, get
from engine.design.common import Materials
from engine.design.footing import (
    Column,
    DirectionBars,
    Dowels,
    FootingGeometry,
    FootingInput,
    FootingReinforcement,
    SoilParams,
    solve_pressure,
)
from engine.design.footing.soil import self_weights

REL = 1e-3


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


# ----------------------------------------------------------------- distribución de presiones


def test_contacto_total_biaxial_formula_clasica():
    # B = 2.0 (x), L = 2.5 (y); P = 800, ex = 0.05, ey = 0.075 (núcleo: 6·0.05/2 + 6·0.075/2.5 = 0.33 ≤ 1)
    # q = P/A ± 6·P·ex/(L·B²) ± 6·P·ey/(B·L²) = 160 ± 24 ± 28.8
    f = solve_pressure(800, 0.05, 0.075, 2.0, 2.5)
    assert f.full_contact
    assert f.q_max == pytest.approx(160 + 24 + 28.8, rel=REL)
    assert f.q_min_linear == pytest.approx(160 - 24 - 28.8, rel=REL)
    assert f.contact_ratio == pytest.approx(1.0)


def test_contacto_parcial_uniaxial():
    # e = 0.5 > B/6 = 0.333: distribución triangular de longitud 3(B/2 − e) = 1.5 m
    # q_max = 2P/(3·L·(B/2 − e)) = 2·100/(3·2·0.5) = 66.67 kPa; contacto = 1.5/2 = 0.75
    f = solve_pressure(100, 0.5, 0.0, 2.0, 2.0)
    assert f.q_max == pytest.approx(66.667, rel=REL)
    assert f.contact_ratio == pytest.approx(0.75, rel=REL)


def test_contacto_parcial_biaxial_triangulo_en_esquina():
    # Resultante a u = 0.3, v = 0.4 de la esquina (+x, +y) de una zapata 2×2 (ex = 0.7, ey = 0.6).
    # Presión lineal nula en la hipotenusa ⇒ tetraedro: catetos p = 4u = 1.2, r = 4v = 1.6,
    # q0 = 6P/(p·r) = 6·100/1.92 = 312.5 kPa; contacto = (½·1.2·1.6)/4 = 0.24
    f = solve_pressure(100, 0.7, 0.6, 2.0, 2.0)
    assert f.q_max == pytest.approx(312.5, rel=REL)
    assert f.contact_ratio == pytest.approx(0.24, rel=REL)


def test_contacto_parcial_biaxial_pentagono_cumple_equilibrio():
    # Caso intermedio (eje neutro corta dos lados opuestos y una esquina): se verifica el equilibrio
    P, ex, ey, B, L = 1000.0, 0.45, 0.25, 2.5, 3.0
    f = solve_pressure(P, ex, ey, B, L)
    assert not f.full_contact
    F, Fx, Fy = f.integrate(-B / 2, B / 2, -L / 2, L / 2)
    assert F == pytest.approx(P, rel=1e-6)
    assert Fx / F == pytest.approx(ex, rel=1e-6)
    assert Fy / F == pytest.approx(ey, rel=1e-6)
    assert 0.5 < f.contact_ratio < 1.0


def test_resultante_fuera_de_la_planta_no_tiene_equilibrio():
    assert solve_pressure(100, 1.0, 0.0, 2.0, 2.0) is None
    assert solve_pressure(-10, 0.0, 0.0, 2.0, 2.0) is None


def test_pesos_estabilizantes_z_w():
    # Z-W (06_cimentaciones §7.1): 2×2, h = 0.5, pedestal 0.4×0.4, Df = 1.5, γc = 24, γs = 18
    # W_zap = 48.00, W_ped = 3.84, W_suelo = 69.12 ⇒ 120.96 kN
    inp = _inp(Df=1.5, geometry=FootingGeometry(2.0, 2.0, 0.5))
    W, dMx, dMy = self_weights(inp, inp.geometry)
    assert W == pytest.approx(120.96, rel=1e-6)
    assert dMx == dMy == 0.0


# ----------------------------------------------------------------- verificaciones con check()


def _inp(*, Df=0.5, q=200.0, geometry=None, soil=None, svc=("S",), fac=("U",)):
    return FootingInput(
        column=Column(0.4), materials=Materials(21, 420), soil=soil or SoilParams(q, 18.0),
        Df_m=Df, service_combos=svc, factored_combos=fac, geometry=geometry,
    )


REINF = FootingReinforcement(DirectionBars("#5", 14), DirectionBars("#5", 14), "x", Dowels("#5", 5))


def test_presion_mayor_que_q_adm_falla_aunque_cd_pase_umbral():
    # 2×2×0.5, Df = h ⇒ W = 4·0.5·24 = 48 kN; P = 772 ⇒ q = 820/4 = 205 kPa > 200
    # ratio = 1.025: con C/D sería 0.976 ≥ 0.895 ("cumple" en ARCO); aquí límite 1.0 ⇒ NO cumple
    inp = _inp(geometry=FootingGeometry(2.0, 2.0, 0.5))
    ds = DemandSet((Demand("S", P=772.0), Demand("U", P=1000.0)))
    res = get("footing").check(inp, REINF, ds, DesignOptions())
    brg = by_id(res, "FTG-BRG")
    assert brg.kind == "ratio" and brg.limit == 1.0
    assert brg.value == pytest.approx(1.025, rel=REL)
    assert not brg.passes
    assert res.status == "fail"


def test_q_adm_neta_resta_sobrecarga():
    # q_bruta = 205 kPa; neta = 205 − 18·0.5 = 196 ≤ 200 ⇒ cumple
    inp = _inp(geometry=FootingGeometry(2.0, 2.0, 0.5), soil=SoilParams(200, 18.0, q_adm_is_net=True))
    ds = DemandSet((Demand("S", P=772.0), Demand("U", P=1000.0)))
    brg = by_id(get("footing").check(inp, REINF, ds, DesignOptions()), "FTG-BRG")
    assert brg.value == pytest.approx(196 / 200, rel=REL)
    assert brg.passes


def test_excentricidad_con_contacto_parcial_sismico():
    # 2.5×2.5×0.5, Df = h ⇒ W = 6.25·0.5·24 = 75 kN; servicio sísmico P = 925, My = 500
    # N = 1000; ex = 0.5 > B/6 = 0.4167 ⇒ contacto parcial: 3(1.25 − 0.5)/2.5 = 0.90 ≥ 0.75 (sismo)
    # q_max = 2N/(3·L·(B/2 − e)) = 2000/(3·2.5·0.75) = 355.6 kPa ≤ q_adm,sismo = 400
    soil = SoilParams(250.0, 18.0, q_adm_seismic_kPa=400.0)
    inp = _inp(geometry=FootingGeometry(2.5, 2.5, 0.5), soil=soil, svc=("S", "SE"))
    ds = DemandSet((Demand("S", P=600.0), Demand("SE", P=925.0, M3=500.0, seismic=True),
                    Demand("U", P=900.0)))
    res = get("footing").check(inp, REINF, ds, DesignOptions())
    ct = by_id(res, "FTG-CONTACT")
    brg = by_id(res, "FTG-BRG")
    assert ct.passes
    assert brg.governing_combo == "SE"
    assert brg.value == pytest.approx(355.56 / 400.0, rel=REL)
    assert any("Contacto parcial en 'SE'" in w and "90%" in w for w in res.warnings)


def test_levantamiento_estatico_no_cumple_contacto():
    # Misma carga como estática: contacto 0.90 < 1.0 exigido [EMPRESA] ⇒ falla FTG-CONTACT
    inp = _inp(geometry=FootingGeometry(2.5, 2.5, 0.5), q=400.0)
    ds = DemandSet((Demand("S", P=925.0, M3=500.0), Demand("U", P=900.0)))
    ct = by_id(get("footing").check(inp, REINF, ds, DesignOptions()), "FTG-CONTACT")
    assert ct.value == pytest.approx(0.90, rel=REL)
    assert not ct.passes


def test_deslizamiento_si_hay_mu():
    # N = 600 + 48 = 648; H = 200; FS = 0.5·648/200 = 1.62 ≥ 1.5
    inp = _inp(geometry=FootingGeometry(2.0, 2.0, 0.5), soil=SoilParams(400, 18, mu_base=0.5))
    ds = DemandSet((Demand("S", P=600.0, V2=200.0), Demand("U", P=800.0)))
    sl = by_id(get("footing").check(inp, REINF, ds, DesignOptions()), "FTG-SLIDE")
    assert sl.value == pytest.approx(1.62, rel=REL)
    assert sl.limit == 1.5 and sl.passes
