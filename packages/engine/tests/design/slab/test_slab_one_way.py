"""Losa maciza en una dirección — cálculos a mano NSR-10 (ARCO no es la referencia)."""

import math

import pytest

from engine.design import DemandSet, DesignOptions, Dissipation, ElementType, get
from engine.design.common import Materials
from engine.design.slab import BarSpacing, OneWayReinforcement, OneWaySlabInput, SlabLoads
from engine.design.slab.serviceability import deflection_from_curvature, h_min_one_way

M21 = Materials(21, 420)
EMPTY = DemandSet(())
DMI = DesignOptions(dissipation=Dissipation.DMI)
EC = 4700 * math.sqrt(21)
FR = 0.62 * math.sqrt(21)


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def module():
    m = get("slab")
    assert m.element_type == ElementType.SLAB and m.code == "NSR-10"
    return m


# Vano simple ln = 3.0 m, h = 0.15, qD,sup = 1.5, qL = 2.0 kN/m², f'c 21, fy 420, rec. libre 20 mm.
SIMPLE = OneWaySlabInput(M21, SlabLoads(1.5, 2.0), ln_m=3.0, span_type="simple", h_m=0.15)
R_SIMPLE = OneWayReinforcement(bottom=BarSpacing("#4", 200), temperature=BarSpacing("#3", 260))


def test_check_vano_simple_flexion_cortante_temperatura():
    res = module().check(SIMPLE, R_SIMPLE, EMPTY, DMI)
    # qD = 24·0.15 + 1.5 = 5.1; wu = max(1.4·5.1 = 7.14, 1.2·5.1 + 1.6·2 = 9.32) = 9.32 kN/m²
    # Mu = 9.32·3²/8 = 10.485 kN·m/m
    # #4 @ 200: As = 129·1000/200 = 645 mm²/m; d = 150 − 20 − 12.7/2 = 123.65 mm
    # a = 645·420/(0.85·21·1000) = 15.176 mm; c = a/0.85 = 17.854; εt = 0.003·(123.65 − 17.854)/17.854 = 0.01778 ⇒ φ = 0.9
    # φMn = 0.9·645·420·(123.65 − 7.588)/1e6 = 28.297 kN·m/m ⇒ C/D = 2.699
    f = by_id(res, "slab.bottom.flex")
    assert f.demand == pytest.approx(10.485, rel=1e-4)
    assert f.capacity == pytest.approx(28.297, rel=1e-3)
    assert by_id(res, "slab.bottom.eps_t").value == pytest.approx(0.01778 / 0.004, rel=1e-3)
    # Cortante a d de la cara: Vu = 9.32·1.5 − 9.32·0.12365 = 12.828 kN/m
    # φVc = 0.75·0.17·√21·1000·123.65/1000 = 72.24 kN/m ⇒ C/D = 5.632
    v = by_id(res, "slab.shear")
    assert v.demand == pytest.approx(12.828, rel=1e-3)
    assert v.capacity == pytest.approx(72.24, rel=1e-3)
    # Temperatura C.7.12.2.1: 0.0018·1000·150 = 270 mm²/m; #3 @ 260 = 273.1 mm²/m
    assert by_id(res, "slab.temp").value == pytest.approx(273.08 / 270, rel=1e-3)
    assert by_id(res, "slab.temp.s_max").limit == 450.0  # min(5h = 750, 450)
    assert by_id(res, "slab.bottom.s_max").limit == 450.0  # min(3h = 450, 450)
    # h_min Tabla C.9.5(a) losa maciza simplemente apoyada: L/20 = 150 mm
    assert by_id(res, "slab.h_min").value == pytest.approx(1.0)
    assert res.status in ("ok", "warn")


def test_deflexion_vano_simple_igual_a_formula_elastica():
    res = module().check(SIMPLE, R_SIMPLE, EMPTY, DMI)
    # Ig = 1000·150³/12 = 281.25e6 mm⁴; Mcr = fr·Ig/yt = 2.8412·281.25e6/75 = 10.655 kN·m/m
    # Ma(D+L) = 7.1·9/8 = 7.99 < Mcr ⇒ Ie = Ig. δ = 5wL⁴/(384·Ec·Ig)
    Ig = 1000 * 150**3 / 12
    d_D = 5 * 5.1 * 3000**4 / (384 * EC * Ig)
    d_DL = 5 * 7.1 * 3000**4 / (384 * EC * Ig)
    live = by_id(res, "slab.defl.live")
    assert live.value == pytest.approx(d_DL - d_D, rel=1e-3)
    assert live.limit == pytest.approx(3000 / 360)
    after = by_id(res, "slab.defl.after")  # λΔ = 2 (ρ' = 0), ψ = 0: 2·δD + δL
    assert after.value == pytest.approx(2 * d_D + (d_DL - d_D), rel=1e-3)
    assert after.limit == pytest.approx(3000 / 480)


def test_regresion_arco_ie_con_momento_de_servicio_no_mayorado():
    # h = 0.13, ln = 3.0: qD = 3.12 + 1.5 = 4.62, qL = 2.0; wu = 1.2·4.62 + 3.2 = 8.744
    # Mcr = 2.8412·(1000·130³/12)/65/1e6 = 8.003 kN·m/m
    # Ma(D+L) = 6.62·9/8 = 7.448 < Mcr < Mu = 8.744·9/8 = 9.837
    # NSR-10 (C.9.5.2.3): Ie = Ig. ARCO usaba Ma = Mu ⇒ Ie < Ig (otra flecha).
    inp = OneWaySlabInput(M21, SlabLoads(1.5, 2.0), ln_m=3.0, span_type="simple", h_m=0.13)
    res = module().check(inp, R_SIMPLE, EMPTY, DMI)
    Ig = 1000 * 130**3 / 12
    Mcr = FR * Ig / 65 / 1e6
    assert 6.62 * 9 / 8 < Mcr < 8.744 * 9 / 8
    dL = 5 * 2.0 * 3000**4 / (384 * EC * Ig)
    assert by_id(res, "slab.defl.live").value == pytest.approx(dL, rel=1e-3)
    # Con Ma = Mu (ARCO) la inercia sería menor y la flecha distinta:
    n = 200000 / EC
    d = 130 - 20 - 6.35
    As = 645.0
    c = (-n * As + math.sqrt((n * As) ** 2 + 2 * 1000 * n * As * d)) / 1000
    Icr = 1000 * c**3 / 3 + n * As * (d - c) ** 2
    Ie_arco = (Mcr / 9.837) ** 3 * Ig + (1 - (Mcr / 9.837) ** 3) * Icr
    assert Ie_arco < 0.9 * Ig


def test_curvatura_numerica_viga_simple_y_voladizo():
    # Parábola M = w·x(L−x)/2 con EI = 1 ⇒ δmax = 5wL⁴/384
    L, w = 4.0, 3.0
    xs = [L * i / 400 for i in range(401)]
    ys = deflection_from_curvature(xs, [w * x * (L - x) / 2 for x in xs])
    assert max(ys) == pytest.approx(5 * w * L**4 / 384, rel=1e-4)
    # Voladizo con carga uniforme: M = −w(L−x)²/2 ⇒ δ(L) = wL⁴/8
    yc = deflection_from_curvature(xs, [-w * (L - x) ** 2 / 2 for x in xs], cantilever=True)
    assert yc[-1] == pytest.approx(w * L**4 / 8, rel=1e-4)


def test_h_min_tabla_c95a_y_factor_fy():
    assert h_min_one_way(4.2, "both_ends", "solid", 420).value == pytest.approx(150.0)  # 4200/28
    assert h_min_one_way(2.0, "cantilever", "solid", 420).value == pytest.approx(200.0)  # L/10
    # fy = 280: ×(0.4 + 280/700) = 0.8
    assert h_min_one_way(4.0, "simple", "solid", 280).value == pytest.approx(4000 / 20 * 0.8)


def test_coeficientes_c833_vano_extremo_con_viga_de_borde():
    # ln = 3.5 (> 3 m), n = 3 vanos, apoyo exterior = viga de borde:
    # M−ext = wu·ln²/24, M+ = wu·ln²/14, M−int = wu·ln²/10; V primer apoyo interior = 1.15·wu·ln/2
    inp = OneWaySlabInput(M21, SlabLoads(1.5, 1.8), ln_m=3.5, span_type="end", h_m=0.15,
                          exterior_support="spandrel", n_spans=3)
    r = OneWayReinforcement(bottom=BarSpacing("#3", 200), temperature=BarSpacing("#3", 260),
                            top_start=BarSpacing("#3", 260), top_end=BarSpacing("#4", 250))
    res = module().check(inp, r, EMPTY, DMI)
    wu = 1.2 * (3.6 + 1.5) + 1.6 * 1.8  # 9.0
    assert by_id(res, "slab.top.start.flex").demand == pytest.approx(wu * 3.5**2 / 24, rel=1e-6)
    assert by_id(res, "slab.bottom.flex").demand == pytest.approx(wu * 3.5**2 / 14, rel=1e-6)
    assert by_id(res, "slab.top.end.flex").demand == pytest.approx(wu * 3.5**2 / 10, rel=1e-6)
    # d (#3) = 150 − 20 − 4.75 = 125.25 ⇒ Vu = 1.15·9·1.75 − 9·0.12525 = 16.984 kN/m
    assert by_id(res, "slab.shear").demand == pytest.approx(1.15 * wu * 1.75 - wu * 0.12525, rel=1e-4)


def test_c833_fuera_de_alcance_es_error():
    inp = OneWaySlabInput(M21, SlabLoads(1.5, 20.0), ln_m=3.5, span_type="end", h_m=0.15, n_spans=3)
    with pytest.raises(ValueError, match="C.8.3.3"):
        module().check(inp, R_SIMPLE, EMPTY, DMI)
    with pytest.raises(ValueError, match="n_spans"):
        module().check(OneWaySlabInput(M21, SlabLoads(1.5, 2.0), ln_m=3.5, span_type="interior", h_m=0.15),
                       R_SIMPLE, EMPTY, DMI)


def test_design_selecciona_barra_exacta_y_espesor():
    # h fijo 0.15: As,req(10.485) con d = 125.25 (#3): Rn = 0.7426 MPa ⇒ ρ = 0.001807 ⇒ 226 mm²/m
    # < As,min = 270 ⇒ #3: s = 71000/270 = 263 ⇒ 260 (273 mm²/m); #4 ⇒ 450 (287); gana #3 @ 260
    res = module().design(SIMPLE, EMPTY, DMI)
    r = res.reinforcement.reinforcement
    assert res.reinforcement.h_m == 0.15
    assert r.bottom == BarSpacing("#3", 260.0)
    assert r.temperature == BarSpacing("#3", 260.0)
    assert r.top_start is None and r.top_end is None
    # sin espesor: arranca en h_min = L/20 = 150 mm redondeado a 10 mm
    res2 = module().design(OneWaySlabInput(M21, SlabLoads(1.5, 2.0), ln_m=3.0, span_type="simple"), EMPTY, DMI)
    assert res2.reinforcement.h_m == pytest.approx(0.15)
    assert all(c.passes for c in res2.checks)


def test_design_voladizo_refuerzo_superior():
    inp = OneWaySlabInput(M21, SlabLoads(1.5, 2.0), ln_m=1.5, span_type="cantilever")
    res = module().design(inp, EMPTY, DMI)
    r = res.reinforcement.reinforcement
    assert res.reinforcement.h_m >= 0.15  # L/10
    assert r.top_start is not None and all(c.passes for c in res.checks)


def test_check_insuficiente_falla():
    r = OneWayReinforcement(bottom=BarSpacing("#3", 450), temperature=BarSpacing("#3", 450))
    inp = OneWaySlabInput(M21, SlabLoads(3.0, 5.0), ln_m=4.0, span_type="simple", h_m=0.15)
    res = module().check(inp, r, EMPTY, DMI)
    assert res.status == "fail"
    assert not by_id(res, "slab.bottom.flex").passes
    assert not by_id(res, "slab.temp").passes


def test_cargas_obligatorias():
    with pytest.raises(TypeError):
        SlabLoads(1.5)  # type: ignore[call-arg]  # nunca se inventa la carga viva
    with pytest.raises(ValueError):
        module().check(OneWaySlabInput(M21, SlabLoads(1.5, 2.0), ln_m=3.0, span_type="simple"), R_SIMPLE, EMPTY, DMI)


@pytest.mark.parametrize("level", ["DES", "DMO", "DMI"])
def test_niveles_diafragma_una_direccion(level):
    res = module().check(SIMPLE, R_SIMPLE, EMPTY, DesignOptions(dissipation=level))
    ids = {c.id for c in res.checks}
    des_ids = {"slab.des.diaphragm.thickness", "slab.des.diaphragm.rho.main", "slab.des.diaphragm.s.main",
               "slab.des.diaphragm.rho.transverse", "slab.des.diaphragm.s.transverse"}
    if level == "DES":  # C.21.11.6 y C.21.11.7.1
        assert des_ids <= ids
        assert by_id(res, "slab.des.diaphragm.thickness").value == pytest.approx(150 / 50)
    else:  # DMO y DMI: C.21.11 no aplica; C.7.12 igual para todos
        assert not des_ids & ids
    assert "slab.temp" in ids
