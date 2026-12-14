"""Viga de enlace (strap) de zapata medianera y asentamiento diferencial — equilibrio a mano.

ARCO no modela momentos en vigas de fundación (solo axial); el agente de zapatas reportó que una
medianera sin viga de enlace sale enorme: aquí la viga toma P·e y entrega R1 y ΔP a las zapatas.
"""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.grade_beam import (
    DifferentialSettlement,
    GradeBeamGeometry,
    GradeBeamInput,
    GradeBeamReinforcement,
    StrapAction,
    StrapLoad,
    Stirrups,
    TieForce,
    station_forces,
    strap_reaction,
    strap_summary,
)
from engine.design.grade_beam.demand import settlement_MV, strap_MV

M21 = Materials(21, 420)
EMPTY = DemandSet(())
REL = 1e-3

# Columna exterior c1 = 0.40 en el lindero, zapata medianera B1 = 1.60, luz entre ejes L = 5.0
# e = B1/2 − c1/2 = 0.60 m
STRAP = StrapAction(0.40, 1.60, (StrapLoad("1.2D+1.6L", 800.0, 0.0), StrapLoad("1.2D+1.0L+E", 600.0, 0.0, seismic=True)))
G = GradeBeamGeometry(0.30, 0.50, 5.0, 4.6)


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def test_equilibrio_strap_a_mano():
    ld = STRAP.loads[0]
    # R1 = P1·L/(L − e) = 800·5/4.4 = 909.09 kN ; ΔP = P1·e/(L − e) = 109.09 kN
    R1, dP = strap_reaction(STRAP, ld, 5.0)
    assert R1 == pytest.approx(909.0909, rel=REL)
    assert dP == pytest.approx(109.0909, rel=REL)
    # q1 = R1/B1 = 568.18 kN/m; V = 0 en x* = a + P1/q1 = −0.20 + 1.408 = 1.208 m
    # M(x*) = −P1·(x* + a)/2 = −800·1.008/2 = −403.2 kN·m (tracción arriba)
    s = strap_summary(STRAP, ld, 5.0)
    assert s.x_Mmax_m == pytest.approx(1.208, rel=REL)
    assert s.M_max_kNm == pytest.approx(-403.2, rel=REL)
    # Entre zapatas: V = ΔP constante, M lineal hasta 0 en la columna interior
    M, V = strap_MV(STRAP, ld, 5.0, 3.0)
    assert V == pytest.approx(109.0909, rel=REL)
    assert M == pytest.approx(109.0909 * 3.0 - 909.0909 * 0.6, rel=REL)
    assert strap_MV(STRAP, ld, 5.0, 5.0)[0] == pytest.approx(0.0, abs=1e-6)


def test_momento_de_columna_en_el_equilibrio():
    # R1 = (P1·L + M1)/(L − e) = (800·5 + 50)/4.4 = 920.45
    st = StrapAction(0.40, 1.60, (StrapLoad("U", 800.0, 50.0),))
    R1, dP = strap_reaction(st, st.loads[0], 5.0)
    assert R1 == pytest.approx(4050.0 / 4.4, rel=REL)
    assert dP == pytest.approx(4050.0 / 4.4 - 800.0, rel=REL)


def test_combinacion_sismica_lleva_T_en_traccion_y_compresion():
    inp = GradeBeamInput(G, M21, tie=TieForce(0.25, 1600.0), strap=STRAP)
    fs = station_forces(inp, EMPTY)
    seis = {f.P_kN for f in fs if f.seismic}
    grav = {f.P_kN for f in fs if not f.seismic}
    assert seis == {100.0, -100.0}
    assert grav == {0.0}


def test_combinaciones_incoherentes_son_error():
    inp = GradeBeamInput(G, M21, tie=TieForce(0.25, 1600.0), strap=STRAP)
    ds = DemandSet((Demand("OTRA", station_m=1.0, M3=10.0),))
    with pytest.raises(ValueError, match="coincidir"):
        station_forces(inp, ds)


def test_check_strap_flexion_negativa_usa_barras_superiores():
    inp = GradeBeamInput(G, M21, tie=TieForce(0.25, 1600.0), strap=STRAP)
    weak = GradeBeamReinforcement("#5", 2, "#8", 4, Stirrups("#3", 2, 100.0))  # acero abajo, no arriba
    c = by_id(get("grade_beam").check(inp, weak, EMPTY, DesignOptions(dissipation=Dissipation.DES)), "GB-PM")
    assert not c.passes and "tracción arriba" in c.equation


@pytest.mark.parametrize("level", ["DES", "DMO", "DMI"])
def test_diseno_strap(level):
    inp = GradeBeamInput(G, M21, tie=TieForce(0.25, 1600.0), strap=STRAP)
    res = get("grade_beam").design(inp, EMPTY, DesignOptions(dissipation=Dissipation(level)))
    d = res.reinforcement
    assert all(c.passes for c in res.checks), [(c.id, c.value) for c in res.checks if not c.passes]
    assert d.reinforcement.As_top_mm2 > d.reinforcement.As_bottom_mm2  # momento negativo del strap
    assert by_id(res, "GB-PM").value >= 1.0 and by_id(res, "GB-V").value >= 1.0
    assert [s.R_ext_kN for s in d.strap_reactions] == pytest.approx([909.0909, 681.8182], rel=REL)


def test_asentamiento_diferencial_a_mano():
    # b = 0.30, h = 0.50, L = 6, f'c = 21: Ec = 4700√21 = 21538 MPa; Ie = 0.35·0.3·0.5³/12 = 1.09375e-3 m⁴
    # EI = 23557.4 kN·m²; Δ = 10 mm ⇒ M = 6EIΔ/L² = 39.26 kN·m ; V = 12EIΔ/L³ = 13.09 kN
    g = GradeBeamGeometry(0.30, 0.50, 6.0, 5.6)
    st = DifferentialSettlement(0.010)
    inp = GradeBeamInput(g, M21, tie=TieForce(0.25, 1600.0), settlement=st)
    M0, M, V = settlement_MV(st, inp, 0.0)
    EI = 4700 * 21**0.5 * 1e3 * 0.35 * 0.3 * 0.5**3 / 12
    assert M0 == pytest.approx(6 * EI * 0.01 / 36, rel=REL) == pytest.approx(39.26, rel=2e-3)
    assert V == pytest.approx(12 * EI * 0.01 / 216, rel=REL)
    # Sin combinaciones gravitacionales se evalúa 1.2·Δ (B.2.4-2, T) con ambos signos; las estaciones
    # van de cara a cara (x = 0.20 m): M = 1.2·M0·(1 − 2·0.2/6)
    fs = station_forces(inp, EMPTY)
    assert max(abs(f.M_kNm) for f in fs) == pytest.approx(1.2 * M0 * (1 - 0.4 / 6), rel=REL)
    res = get("grade_beam").design(inp, EMPTY, DesignOptions(dissipation=Dissipation.DMO))
    assert all(c.passes for c in res.checks)


def test_demandas_de_analisis_interpoladas():
    # Muro sobre la viga: M3 de un análisis en 3 estaciones (combinación gravitacional)
    g = GradeBeamGeometry(0.30, 0.50, 6.0, 6.0)
    inp = GradeBeamInput(g, M21, tie=TieForce(0.25, 1600.0))
    ds = DemandSet((Demand("U", 0.0, M3=-60.0, V2=50.0), Demand("U", 3.0, M3=40.0, V2=0.0),
                    Demand("U", 6.0, M3=-60.0, V2=-50.0)))
    fs = [f for f in station_forces(inp, ds) if abs(f.x_m - 1.5) < 1e-9]
    assert fs[0].M_kNm == pytest.approx(-10.0) and fs[0].V_kN == pytest.approx(25.0)
