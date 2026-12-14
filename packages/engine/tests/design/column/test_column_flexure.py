"""Flexo-compresión biaxial de columnas: ejes ETABS, contorno de carga y columna sobrecargada."""

import pytest

import engine.design.column  # noqa: F401  (registra el módulo)
from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.column import (
    ColumnGeometry,
    ColumnInput,
    ColumnReinforcement,
    LongitudinalBars,
    TransverseBars,
)
from engine.design.column.flexure_axial import BiaxialEvaluator, build_section
from engine.design.column.inputs import TransverseType
from engine.design.common import Materials, bar
from engine.design.common.interaction import check_biaxial, check_uniaxial, pm_curve

M28 = Materials(fc_MPa=28.0)
OPTS = DesignOptions(dissipation=Dissipation.DES)
TIES = TransverseBars("#3", 100, 100, legs_x=3, legs_y=3)


def _check(geom, lb, demands, tb=TIES):
    inp = ColumnInput(geom, M28)
    return get("column").check(inp, ColumnReinforcement(lb, tb), DemandSet(tuple(demands)), OPTS)


def _by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def test_evaluador_cacheado_igual_a_check_biaxial():
    """El evaluador con curvas precalculadas reproduce exactamente interaction.check_biaxial."""
    geom = ColumnGeometry.rect(400, 600, 2600)
    lb = LongitudinalBars("#6", n_x=3, n_y=4)
    sec = build_section(geom, lb, bar("#3"), 40.0, TransverseType.TIES)
    ev = BiaxialEvaluator(sec, M28)
    for P, Mx, My in [(1500, 220, 90), (800, -150, 120), (-300, 40, -60), (3000, 10, 5), (0, 0, 0)]:
        a = ev.check(P, Mx, My)
        b = check_biaxial(sec, M28, P, Mx, My)
        assert a.cd == pytest.approx(b.cd, rel=1e-12)
        assert a.status == b.status


def test_m3_se_asigna_a_t3_sin_suponer_lado_largo():
    """t3 (Depth ETABS) está en y y resiste M3: 300(t2)×600(t3) es más fuerte en M3 que en M2,
    y girar la sección (t2 ↔ t3, n_x ↔ n_y) intercambia exactamente las capacidades."""
    d3 = [Demand("C", 0, 1000, M3=200.0)]
    d2 = [Demand("C", 0, 1000, M2=200.0)]
    g_a = ColumnGeometry.rect(300, 600, 3000)  # columna "de pie"
    g_b = ColumnGeometry.rect(600, 300, 3000)  # misma columna "acostada" en ETABS
    lb_a = LongitudinalBars("#6", n_x=2, n_y=4)
    lb_b = LongitudinalBars("#6", n_x=4, n_y=2)
    cd_a3 = _by_id(_check(g_a, lb_a, d3), "col.pm.biaxial").value
    cd_a2 = _by_id(_check(g_a, lb_a, d2), "col.pm.biaxial").value
    cd_b3 = _by_id(_check(g_b, lb_b, d3), "col.pm.biaxial").value
    cd_b2 = _by_id(_check(g_b, lb_b, d2), "col.pm.biaxial").value
    assert cd_a3 > 1.5 * cd_a2  # M3 flecta sobre 600 mm
    assert cd_b3 == pytest.approx(cd_a2, rel=1e-6)  # acostada: M3 flecta sobre 300 mm
    assert cd_b2 == pytest.approx(cd_a3, rel=1e-6)


def test_biaxial_entre_bresler_lineal_y_uniaxial():
    """Columna cuadrada 500×500, 12#7, Pu = 1500 kN, Mx = My = M.

    Por convexidad del contorno de carga, el C/D biaxial (rayo a 45°) debe quedar entre el de
    Bresler lineal (1/(Mx/φMnx + My/φMny)) y el uniaxial con el momento resultante √2·M.
    """
    geom = ColumnGeometry.rect(500, 500, 3000)
    lb = LongitudinalBars("#7", n_x=4, n_y=4)
    sec = build_section(geom, lb, bar("#3"), 40.0, TransverseType.TIES)
    M = 150.0
    res = _check(geom, lb, [Demand("C", 0, 1500, M3=M, M2=M)])
    cd = _by_id(res, "col.pm.biaxial").value
    phiMnx = check_uniaxial(pm_curve(sec, M28, 90.0, n=60), 1500, 1.0).phiMn_at_Pu_kNm
    bresler = 1.0 / (M / phiMnx + M / phiMnx)
    uniax_resultant = phiMnx / (2**0.5 * M)
    assert bresler < cd < uniax_resultant
    assert cd == pytest.approx(check_biaxial(sec, M28, 1500, M, M).cd, rel=1e-12)


def test_columna_sobrecargada_falla_bug_A1_corregido():
    """400×400, 8#6 (Ast = 2272 mm²), f'c 28, fy 420:
    P₀ = 0.85·28·(160000 − 2272) + 420·2272 = 3 753 926 + 954 240 = 4 708 166 N
    φPn,max = 0.65·0.80·P₀ = 2 448.2 kN; Pu = 3 000 kN ⇒ C/D = 2448.2/3000 = 0.816 < 0.895.
    ARCO devolvía D/C = 0 (A1) y la combinación no gobernaba."""
    geom = ColumnGeometry.rect(400, 400, 2600)
    lb = LongitudinalBars("#6", n_x=3, n_y=3)
    res = _check(geom, lb, [Demand("D", 0, 3000, M3=10, M2=5)])
    pm = _by_id(res, "col.pm.biaxial")
    assert pm.value == pytest.approx(2448.2465 / 3000, rel=1e-4)
    assert pm.note == "outside_compression"
    assert not pm.passes
    ax = _by_id(res, "col.pm.axial_max")
    assert ax.capacity == pytest.approx(2448.2465, rel=1e-5)
    assert res.status == "fail"


def test_design_columna_sobrecargada_reporta_fallo():
    """Pu = 6 000 kN en 400×400: ni con ρ = 4 % alcanza (φPn,max ≤ 0.52·(23.8·153 600 + 420·6 400)/1e3
    = 0.52·6 343.7 = 3 298.7 kN) ⇒ design() devuelve fail con advertencia, nunca un C/D ficticio."""
    geom = ColumnGeometry.rect(400, 400, 2600)
    res = get("column").design(ColumnInput(geom, M28), DemandSet((Demand("D", 0, 6000, M3=20),)), OPTS)
    assert res.status == "fail"
    pm = _by_id(res, "col.pm.biaxial")
    assert pm.value < 3298.7 / 6000 + 1e-6
    assert any("aumentar la sección" in w for w in res.warnings)
