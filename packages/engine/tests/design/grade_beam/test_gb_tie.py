"""Vigas de amarre — fuerza de amarre, dimensiones y estribos por nivel (cálculo a mano NSR-10).

Regresiones de ARCO (06_cimentaciones.md §3.2, §8.2):
- Aa rotulado como "área tributaria (m²)" ⇒ aquí Aa es adimensional y se valida.
- Dimensión con max(B, H) y L/20 fijo ⇒ aquí L/20 · L/30 · L/40 por nivel y, en DES, dimensión
  MENOR ≥ min(ln/20, 450 mm) (C.21.12.3.2).
- Solo axial ⇒ aquí también flexo-axial, cortante y anclaje (ver test_gb_strap.py).
"""

import pytest

from engine.design import DemandSet, DesignOptions, Dissipation, ElementType, get
from engine.design.common import Materials
from engine.design.grade_beam import (
    GradeBeamGeometry,
    GradeBeamInput,
    GradeBeamReinforcement,
    Stirrups,
    TieForce,
    rules_for,
)

M21 = Materials(21, 420)
EMPTY = DemandSet(())
REL = 1e-3


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def ids(res):
    return {c.id for c in res.checks}


def module():
    m = get("grade_beam")
    assert m.element_type == ElementType.GRADE_BEAM and m.code == "NSR-10"
    return m


def opts(level):
    return DesignOptions(dissipation=Dissipation(level))


# VF-1 (methodology §7.2): B = 0.30, H = 0.40, 2#5 sup + 2#5 inf, T = 100 kN
VF1_G = GradeBeamGeometry(0.30, 0.40, 6.0, 6.0)
VF1_R = GradeBeamReinforcement("#5", 2, "#5", 2, Stirrups("#3", 2, 150.0))
VF1 = GradeBeamInput(VF1_G, M21, tie=TieForce(Aa=0.25, Pu_max_column_kN=1600.0))  # T = 0.25·0.25·1600 = 100


def test_fuerza_de_amarre_T():
    assert VF1.tie.T_kN == pytest.approx(100.0)


def test_vf1_capacidad_axial_a_mano():
    res = module().check(VF1, VF1_R, EMPTY, opts("DES"))
    # Ast = 4·199 = 796 mm²; φTn = 0.9·420·796 = 300.9 kN ⇒ C/D = 3.009
    assert by_id(res, "GB-AX-T").value == pytest.approx(300.888 / 100.0, rel=REL)
    # P0 = 0.85·21·(120000 − 796) + 420·796 = 2127.8 + 334.3 = 2462.1 kN; φPn,max = 0.52·P0 = 1280.3
    assert by_id(res, "GB-AX-C").value == pytest.approx(0.52 * 2462.111 / 100.0, rel=REL)


def test_aa_no_es_un_area():
    with pytest.raises(ValueError, match="adimensional"):
        TieForce(Aa=4.0, Pu_max_column_kN=1000.0)  # ARCO: "Aa_Tribu (m²)"


def test_factor_de_amarre_no_menor_que_el_de_a3642():
    """A.3.6.4.2: T no menor de 0.25·Aa·P ⇒ factor 0.20 se rechaza; 0.30 (más exigente) se permite:
    T = 0.30·0.25·1600 = 120 kN."""
    with pytest.raises(ValueError, match="A.3.6.4.2"):
        TieForce(Aa=0.25, Pu_max_column_kN=1600.0, factor=0.20)
    assert TieForce(Aa=0.25, Pu_max_column_kN=1600.0, factor=0.30).T_kN == pytest.approx(120.0)


@pytest.mark.parametrize("level", ["DES", "DMO", "DMI"])
def test_fuerza_de_amarre_rige_en_los_tres_niveles(level):
    """A.3.6.4.2 no distingue zona de amenaza ni nivel de disipación: VF1 (T = 0.25·0.25·1600 = 100 kN)
    tiene GB-AX-T y GB-AX-C en DES, DMO y DMI, con la cita de A.3.6.4.2 y sin «pendiente»."""
    res = module().check(VF1, VF1_R, EMPTY, opts(level))
    c = ids(res)
    assert {"GB-AX-T", "GB-AX-C"} <= set(c)
    from engine.design.grade_beam.levels import rules_for
    clause = rules_for(level).tie_clause
    assert "A.3.6.4.2" in clause and "pendiente" not in clause
    assert ("amenaza sísmica baja" in clause) is (level == "DMI")


def test_sin_fuerza_de_amarre_es_error_salvo_renuncia_explicita():
    with pytest.raises(ValueError, match="amarre"):
        GradeBeamInput(VF1_G, M21)
    inp = GradeBeamInput(VF1_G, M21, tie_waiver="Viga de enlace sin función de amarre (decisión del ingeniero)")
    res = module().check(inp, VF1_R, EMPTY, opts("DMI"))
    assert "GB-AX-T" not in ids(res)
    assert any("decisión del ingeniero" in w for w in res.warnings)


@pytest.mark.parametrize("level,k", [("DES", 20.0), ("DMO", 30.0), ("DMI", 40.0)])
def test_dimension_mayor_por_nivel(level, k):
    # ln = 6.0 m; h = 0.40 m ⇒ C/D = 0.40/(6/k)
    res = module().check(VF1, VF1_R, EMPTY, opts(level))
    assert by_id(res, "GB-DIM").value == pytest.approx(0.40 / (6.0 / k), rel=REL)
    assert rules_for(level).k_dim == k


def test_regresion_arco_max_vs_min_dimension_en_des():
    # b = 0.25, h = 0.40, ln = 6: ARCO (max(B,H) = 0.40 ≥ 0.30) cumple; DES exige min(b,h) ≥ min(6/20, 0.45) = 0.30
    g = GradeBeamGeometry(0.25, 0.40, 6.0, 6.0)
    inp = GradeBeamInput(g, M21, tie=TieForce(0.25, 1600.0))
    r = GradeBeamReinforcement("#5", 2, "#5", 2, Stirrups("#3", 2, 100.0))
    des = module().check(inp, r, EMPTY, opts("DES"))
    assert by_id(des, "GB-DIM").passes
    c = by_id(des, "GB-DIM-MIN")
    assert not c.passes and c.value == pytest.approx(0.25 / 0.30, rel=REL)
    # DMO y DMI no tienen el requisito de dimensión menor (matriz G3)
    for lv in ("DMO", "DMI"):
        assert "GB-DIM-MIN" not in ids(module().check(inp, r, EMPTY, opts(lv)))


def test_dimension_menor_tope_450mm():
    # ln = 12 m ⇒ ln/20 = 0.60 pero C.21.12.3.2 no exige más de 450 mm
    g = GradeBeamGeometry(0.45, 0.70, 12.0, 12.0)
    inp = GradeBeamInput(g, M21, tie=TieForce(0.25, 1600.0))
    r = GradeBeamReinforcement("#6", 3, "#6", 3, Stirrups("#3", 2, 150.0))
    assert by_id(module().check(inp, r, EMPTY, opts("DES")), "GB-DIM-MIN").value == pytest.approx(1.0, rel=REL)


@pytest.mark.parametrize("level,smax", [("DES", 150.0), ("DMO", 150.0), ("DMI", 150.0)])
def test_separacion_de_estribos_por_nivel(level, smax):
    # b = 0.30, h = 0.40, #5 y E#3, rec. 50: d = 400 − 50 − 9.5 − 7.95 = 332.55 mm
    # C.7.10.5.2: min(16·15.9 = 254.4, 48·9.5 = 456, 300) = 254.4 ; C.11.4.5.1: d/2 = 166.3
    # C.15.13.4 (los tres niveles; en DES además C.21.12.3.2): min(bmin/2 = 150, 300) = 150.
    # DMI antes quedaba en d/2 = 166.3 (s = 160 cumplía); con C.15.13.4 s = 160 > 150 no cumple.
    r = GradeBeamReinforcement("#5", 2, "#5", 2, Stirrups("#3", 2, 160.0))
    c = by_id(module().check(VF1, r, EMPTY, opts(level)), "GB-STIR")
    assert c.limit == pytest.approx(smax, rel=REL)
    assert c.passes == (160.0 <= smax)


def test_ganchos_de_estribos_por_nivel():
    assert "sísmico" in rules_for("DES").stirrup_hook
    assert "135°" in rules_for("DMO").stirrup_hook
    assert "estándar" in rules_for("DMI").stirrup_hook


def test_cuantia_minima_por_cara():
    # C.10.5.1 por cara: max(0.25√21/420, 1.4/420) = 0.003333 · 300 · 332.55 = 332.6 mm² ≤ 398 (2#5)
    res = module().check(VF1, VF1_R, EMPTY, opts("DES"))
    assert by_id(res, "GB-RHO-TOP").value == pytest.approx(398.0 / (1.4 / 420 * 300 * 332.55), rel=REL)


def test_anclaje_con_gancho():
    # ldh #5 = 0.24·420/√21·15.9 = 349.7 mm (C.12.5)
    inp = GradeBeamInput(VF1_G, M21, tie=TieForce(0.25, 1600.0), anchorage_available_mm=300.0)
    c = by_id(module().check(inp, VF1_R, EMPTY, opts("DES")), "GB-LD")
    assert not c.passes and c.value == pytest.approx(300.0 / 349.74, rel=REL)


@pytest.mark.parametrize("level", ["DES", "DMO", "DMI"])
def test_diseno_amarre_puro_por_nivel(level):
    # Solo T = 100 kN: el diseño propone la sección mínima del nivel y 2+2 barras de la cuantía mínima
    g = GradeBeamGeometry(0.25, 0.25, 6.0, 6.0)
    inp = GradeBeamInput(g, M21, tie=TieForce(0.25, 1600.0))
    res = module().design(inp, EMPTY, opts(level))
    d = res.reinforcement
    assert all(c.passes for c in res.checks), [c.id for c in res.checks if not c.passes]
    k = {"DES": 20.0, "DMO": 30.0, "DMI": 40.0}[level]
    assert max(d.geometry.b_m, d.geometry.h_m) >= 6.0 / k - 1e-9
    if level == "DES":
        assert min(d.geometry.b_m, d.geometry.h_m) >= 0.30 - 1e-9
    assert d.reinforcement.n_top >= 2 and d.reinforcement.n_bottom >= 2
    assert d.tie_force_kN == pytest.approx(100.0)
