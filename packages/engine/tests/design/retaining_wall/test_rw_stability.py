"""Estabilidad externa del muro — caso RW-1 de 06_cimentaciones.md §7.3 corregido, a mano.

Geometría: H_vástago = 3.6, t = 0.30 constante, base 2.50 × 0.40, puntera 0.55 (a la CARA del
vástago), talón 1.65; relleno φ = 30°, γ = 18, Rankine; fundación φ = 30°, γ = 18, q_adm = 200,
Df = 1.0. Pasivo Rankine al 50 %. Suelo sobre la puntera NO estabilizante (por defecto).

Pesos: base 24·2.5·0.4 = 24.0 (x 1.25); vástago 24·0.3·3.6 = 25.92 (x 0.70);
relleno 18·1.65·3.6 = 106.92 (x 1.675) ⇒ N = 156.84; MR = 30 + 18.144 + 179.091 = 227.235
Empuje Pa = ½·18·4²/3 = 48 a 4/3 ⇒ MO = 64.0
"""

import pytest

from engine.design import DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.retaining_wall import (
    Backfill,
    BarSpacing,
    Foundation,
    RetainingWallGeometry,
    RetainingWallInput,
    RetainingWallReinforcement,
    Seismic,
    Surcharge,
    Theory,
    Water,
    WallModel,
    stability_case,
)

REL = 1e-3
M21 = Materials(21, 420)
G1 = RetainingWallGeometry(3.6, 0.30, 0.30, 0.40, 0.55, 1.65)
BF = Backfill(30.0, 18.0)
FD = Foundation(30.0, 18.0, 200.0, Df_front_m=1.0)
R1 = RetainingWallReinforcement(BarSpacing("#5", 150), BarSpacing("#4", 300), BarSpacing("#4", 250),
                                BarSpacing("#5", 150), BarSpacing("#5", 150), BarSpacing("#4", 250))
EMPTY = DemandSet(())


def wall(**kw):
    base = dict(materials=M21, backfill=BF, foundation=FD, seismic=Seismic(0.0), geometry=G1)
    base.update(kw)
    return RetainingWallInput(**base)


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def check(inp, level="DES"):
    return get("retaining_wall").check(inp, R1, EMPTY, DesignOptions(dissipation=Dissipation(level)))


def test_rw1_estatico_a_mano():
    sc = stability_case(WallModel(wall(), G1), seismic=False)
    assert sc.N_kN == pytest.approx(156.84, rel=REL)
    assert sc.MR_kNm == pytest.approx(227.235, rel=REL)
    assert sc.MO_kNm == pytest.approx(64.0, rel=REL)
    assert sc.FS_overturning == pytest.approx(3.5506, rel=REL)
    # μ = tan(20°) = 0.36397; Ep = ½·3·18·1² = 27 ⇒ 50 % = 13.5; FS = (57.085 + 13.5)/48 = 1.4705
    assert sc.FS_sliding == pytest.approx(1.4705, rel=REL)
    # x̄ = (227.235 − 64)/156.84 = 1.04078; e = 0.20922; q = 62.736·(1 ± 0.50213)
    assert sc.e_m == pytest.approx(0.20922, rel=REL)
    assert sc.q_max_kPa == pytest.approx(94.237, rel=REL) and sc.q_min_kPa == pytest.approx(31.234, rel=REL)


def test_fs_se_compara_exactamente_sin_umbral():
    res = check(wall())
    c = by_id(res, "RW-SLD-S")
    # 1.4705 < 1.60: falla aunque C/D = 0.919 ≥ 0.895 (ARCO aceptaba por el umbral)
    assert c.value == pytest.approx(1.4705, rel=REL) and c.limit == 1.6 and not c.passes
    assert by_id(res, "RW-OVT-S").passes


def test_regresion_b_m2_volcamiento_2_7_contra_3_0():
    # Sobrecarga q = 7.5 kPa (no estabilizante): MO = 64 + (1/3)·7.5·4·2 = 84.0; FS = 227.235/84 = 2.705
    # ARCO: 2.705/3.0 = 0.902 ≥ 0.895 ⇒ "cumple". NSR-10 H.6.9-1: FS ≥ 3.0 ⇒ NO cumple.
    c = by_id(check(wall(surcharge=Surcharge(7.5))), "RW-OVT-S")
    assert c.value == pytest.approx(2.7052, rel=REL)
    assert not c.passes


def test_regresion_b_m5_sobrecarga_no_estabilizante():
    sc = stability_case(WallModel(wall(surcharge=Surcharge(10.0)), G1), seismic=False)
    assert sc.MR_kNm == pytest.approx(227.235, rel=REL)  # q·talón NO entra en MR
    assert sc.MO_kNm == pytest.approx(64.0 + 10 / 3 * 4 * 2, rel=REL)
    assert sc.N_kN == pytest.approx(156.84, rel=REL)  # ni en N para deslizamiento
    assert sc.H_kN == pytest.approx(48.0 + 40 / 3, rel=REL)
    # presión: peor de con / sin q·talón (16.5 kN a x = 1.675):
    #   con:  N = 173.34, e = 1.25 − 164.206/173.34 = 0.30271 ⇒ q = 119.71
    #   sin:  N = 156.84, e = 1.25 − 136.568/156.84 = 0.37925 ⇒ q = 119.84 (gobierna)
    q = []
    for N, M in ((156.84 + 16.5, 227.235 + 16.5 * 1.675 - 90.667), (156.84, 227.235 - 90.667)):
        e = 1.25 - M / N
        q.append(N / 2.5 * (1 + 6 * e / 2.5))
    assert sc.q_max_kPa == pytest.approx(max(q), rel=REL) == pytest.approx(119.84, rel=REL)


def test_regresion_b_m5_pasivo_rankine_aun_con_coulomb():
    bf = Backfill(30.0, 18.0, theory=Theory.COULOMB, delta_deg=20.0)
    sc = stability_case(WallModel(wall(backfill=bf), G1), seismic=False)
    # Pa = ½·18·16·0.2973 = 42.81; EaH = 40.23; EaV = 14.64 en x = 2.5; Ep = 13.5 (Kp Rankine = 3, no 6.1)
    assert sc.H_kN == pytest.approx(42.81 * 0.93969, rel=2e-3)
    assert sc.N_kN == pytest.approx(156.84 + 42.81 * 0.34202, rel=2e-3)
    assert sc.FS_sliding == pytest.approx((sc.N_kN * 0.36397 + 13.5) / sc.H_kN, rel=REL)


def test_regresion_b_m1_suelo_sobre_puntera_con_puntera_real():
    # include_front_fill: (Df − h_base)·puntera·γ = 0.6·0.55·18 = 5.94 en x = 0.275 (ARCO: b1 − e1/2 = 0.40 ⇒ 4.32)
    sc = stability_case(WallModel(wall(include_front_fill=True), G1), seismic=False)
    assert sc.N_kN == pytest.approx(156.84 + 5.94, rel=REL)
    assert sc.MR_kNm == pytest.approx(227.235 + 5.94 * 0.275, rel=REL)


def test_rw3_sismico_con_inercias_a_mano():
    # kh = 0.15: ΔK = 0.43296 − 1/3 = 0.09963; ΔPae = ½·18·16·0.09963 = 14.347 a 0.6·4 = 2.4 m
    # Inercias kh·W: 3.6 (y 0.2), 3.888 (y 2.2), 16.038 (y 2.2)
    # ΣH = 48 + 14.347 + 23.526 = 85.873 ; MO = 64 + 34.433 + 0.72 + 8.554 + 35.284 = 142.99
    sc = stability_case(WallModel(wall(seismic=Seismic(0.15)), G1), seismic=True)
    assert sc.H_kN == pytest.approx(85.873, rel=REL)
    assert sc.MO_kNm == pytest.approx(142.99, rel=REL)
    res = check(wall(seismic=Seismic(0.15)))
    assert by_id(res, "RW-OVT-E").limit == 2.0 and by_id(res, "RW-SLD-E").limit == 1.05
    # e = 1.25 − (227.235 − 142.99)/156.84 = 0.7129 > B/4 = 0.625 ⇒ no cumple; Meyerhof triangular
    e = by_id(res, "RW-ECC-E")
    assert e.value == pytest.approx(0.7129, rel=REL) and e.limit == pytest.approx(0.625) and not e.passes
    assert "triangular" in by_id(res, "RW-BRG-E").equation
    # sin q_adm sísmica se usa la estática y se advierte
    assert any("q_adm sísmica" in w for w in res.warnings)


def test_agua_empuje_y_subpresion():
    # NF detrás a 2.0 m sobre la base (γsat = 20, γw = 9.81); delante en 0
    bf = Backfill(30.0, 18.0, gamma_sat_kN_m3=20.0)
    inp = wall(backfill=bf, water=Water(2.0))
    m = WallModel(inp, G1)
    names = {ld.name: ld for ld in m.loads()}
    assert names["Agua (detrás)"].H == pytest.approx(0.5 * 9.81 * 4, rel=REL)
    # subpresión triangular 0 (puntera) → 19.62 (talón): U = 19.62·2.5/2 = 24.525 a x = 2B/3
    assert names["Subpresión"].V == pytest.approx(-24.525, rel=REL)
    assert names["Subpresión"].x == pytest.approx(2.5 * 2 / 3, rel=REL)
    # relleno saturado sobre el talón: 1.6 m (2.0 − 0.4) con γsat = 20
    assert names["Relleno saturado sobre talón"].V == pytest.approx(20 * 1.65 * 1.6, rel=REL)


@pytest.mark.parametrize("bad", [
    dict(seismic=None),
    dict(water=Water(2.0), backfill=Backfill(30.0, 18.0, gamma_sat_kN_m3=20.0), seismic=Seismic(0.1)),
    dict(water=Water(2.0)),
    dict(supports_building=True),
])
def test_entradas_faltantes_o_fuera_de_alcance_son_error(bad):
    with pytest.raises(ValueError):
        wall(**bad)


def test_demandas_externas_son_error():
    from engine.design import Demand

    with pytest.raises(ValueError, match="vacío"):
        get("retaining_wall").check(wall(), R1, DemandSet((Demand("X", P=10.0),)), DesignOptions())
