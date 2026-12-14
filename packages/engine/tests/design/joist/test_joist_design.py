"""Nervios en una dirección — design()/check() de punta a punta (cálculo a mano NSR-10)."""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, ElementType, get
from engine.design.common import Materials
from engine.design.joist import (
    JoistGeometry,
    JoistInput,
    JoistReinforcement,
    RibBars,
    RibSection,
    ToppingLoads,
)
from engine.design.slab.strips import BarSpacing

M21 = Materials(21, 420)
REL = 1e-3
DMI = DesignOptions(dissipation=Dissipation.DMI)
L = 6.0
STATIONS = sorted({round(0.1 * k, 2) for k in range(61)} | {0.15, 5.85})


def module():
    m = get("joist")
    assert m.element_type == ElementType.JOIST and m.code == "NSR-10"
    return m


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def fixed_fixed(combo, w, seismic=False):
    """Viga biempotrada con carga uniforme w (kN/m): M(x) = w·x(L−x)/2 − wL²/12; V = w(L/2 − x)."""
    return tuple(Demand(combo, station_m=x, M3=w * x * (L - x) / 2 - w * L**2 / 12, V2=w * (L / 2 - x),
                        seismic=seismic) for x in STATIONS)


DS = DemandSet(fixed_fixed("U", 7.2) + fixed_fixed("D", 4.0) + fixed_fixed("L", 1.5))
SEC = RibSection(0.12, 0.45, 0.05, 0.70)
GEO = JoistGeometry(SEC, L, "both_ends", 0.15, 0.15, cross_rib_clear_spacing_m=3.0)
INP = JoistInput(GEO, M21, ("U",), "D", "L", partitions="not_damageable",
                 topping_loads=ToppingLoads(2.0, 1.8))


def test_design_nervio_biempotrado():
    res = module().design(INP, DS, DMI)
    rib = res.reinforcement.rib
    # M+ = wL²/24 = 7.2·36/24 = 10.8 kN·m. 1#3 (d = 425.25): As,req ≈ 67 ⇒ 4/3·As,req = 90 > 71 ✗;
    # 1#4 (d = 423.65): φMn = 0.9·54180·(423.65 − 2.17) = 20.55 ≥ 10.8 y 129 ≥ 90 ✓
    assert rib.bottom == {"#4": 1}
    # M− en la cara (x = 0.15): 7.2·0.15·5.85/2 − 21.6 = −18.441 kN·m
    # 1#4 (d = 423.65): φMn = 0.9·54180·(423.65 − 12.65) = 20.04 ≥ 18.44 pero As,req ≈ 118.4 ⇒
    # need = max(118.4, min(As,min = 169.5, 157.9)) = 157.9 > 129 ✗ ⇒ 1#5 (199 mm²) ✓
    assert rib.top_i == {"#5": 1} and rib.top_j == {"#5": 1}
    assert by_id(res, "joist.flex.neg.i").demand == pytest.approx(18.441, rel=REL)
    # Vu a d = 422.05 mm de la cara: 7.2·(3 − 0.57205) = 17.48 kN
    # φ·1.1Vc = 0.75·1.1·0.17·√21·120·422.05 = 32.55 kN ≥ Vu ⇒ sin estribos (C.11.4.6.1 exime Av,min)
    assert rib.stirrups_i is None and rib.stirrups_j is None
    sh = by_id(res, "joist.shear.i")
    assert sh.demand == pytest.approx(17.48, rel=2e-3)
    assert sh.capacity == pytest.approx(32.55, rel=2e-3)
    # Loseta: As,ret = 0.0018·1000·50 = 90 mm²/m, s ≤ min(250, 450) ⇒ #2 @ 250 (128 mm²/m)
    # flexión: wu = 1.2(24·0.05 + 2) + 1.6·1.8 = 6.72 kN/m²; Mu = 6.72·0.58²/12 = 0.188 kN·m/m
    assert res.reinforcement.topping == BarSpacing("#2", 250.0)
    assert by_id(res, "joist.topping.flex").demand == pytest.approx(6.72 * 0.58**2 / 12, rel=REL)
    assert res.status == "ok"


def test_as_min_entra_al_veredicto_regresion_arco():
    # ARCO: C/D_As informativo. Con 1#4 arriba la flexión cumple (20.04 ≥ 18.44) pero As,min no.
    rib = RibBars({"#4": 1}, {"#4": 1}, {"#5": 1})
    res = module().check(INP, JoistReinforcement(rib, BarSpacing("#2", 250.0)), DS, DMI)
    assert by_id(res, "joist.flex.neg.i").passes
    assert not by_id(res, "joist.as_min.neg.i").passes
    assert res.status == "fail"


def test_deflexion_con_momentos_de_servicio():
    # Sin fisurar (Ma ≤ Mcr): Ig de la T (be = 700) = 1.672e9 mm⁴, yt,inf = 294.9 mm,
    # Mcr+ = 2.841·1.672e9/294.9 = 16.1 kN·m > M+(D+L) = 5.5·36/24 = 8.25 ⇒ Ie = Ig.
    # Biempotrada: δL = wL⁴/(384·Ec·Ig) = 1.5·6000⁴/(384·21538·1.672e9) = 0.1406 mm; límite L/360 = 16.67
    res = module().design(INP, DS, DMI)
    Ig = 120 * 450**3 / 12 + 54000 * (225 - 155.1205) ** 2 + 580 * 50**3 / 12 + 29000 * (25 - 155.1205) ** 2
    dL = 1.5 * 6000**4 / (384 * 4700 * 21**0.5 * Ig)
    assert by_id(res, "joist.defl.live").value == pytest.approx(dL / (6000 / 360), rel=1e-2)
    # Deflexión "después" (L/240, no susceptibles): λΔ·δD + δL, sin barras sup. continuas ⇒ λΔ = 2
    dD = 4.0 / 1.5 * dL
    assert by_id(res, "joist.defl.after").value == pytest.approx((2 * dD + dL) / (6000 / 240), rel=1e-2)


def test_ie_con_ma_de_servicio_no_mayorado_regresion_arco():
    # ARCO usaba Ma = Mu (mayorado) en Branson. Con cargas que fisuran la sección, la flecha con
    # Ma de servicio debe coincidir con la integración y NUNCA usar los momentos "U".
    ds = DemandSet(fixed_fixed("U", 30.0) + fixed_fixed("D", 15.0) + fixed_fixed("L", 5.0))
    inp = JoistInput(GEO, M21, ("U",), "D", "L", partitions="not_damageable")
    res_a = module().design(inp, ds, DMI)
    ds_b = DemandSet(fixed_fixed("U", 40.0) + fixed_fixed("D", 15.0) + fixed_fixed("L", 5.0))
    rib = res_a.reinforcement
    res_b = module().check(inp, rib, ds_b, DMI)
    # Cambiar solo la combinación mayorada no cambia la deflexión (depende solo de D y L de servicio)
    assert by_id(res_a, "joist.defl.live").value == pytest.approx(by_id(res_b, "joist.defl.live").value)
    tr = [t for t in res_a.trace if t.title.startswith("Deflexión inmediata (D+L)")][0]
    assert "Ma− = 60.00" in tr.equation  # 20·36/12 = 60 kN·m de servicio (no 30·36/12 = 90)


def test_deflexion_requerida_sin_servicio_es_error():
    inp = JoistInput(GEO, M21, ("U",), partitions="damageable")
    with pytest.raises(ValueError, match="deflexiones"):
        module().design(inp, DS, DMI)
    # Sin elementos susceptibles y h ≥ h_min (6000/21 = 285.7 mm): basta h_min
    inp2 = JoistInput(GEO, M21, ("U",), partitions="not_damageable")
    res = module().design(inp2, DS, DMI)
    assert by_id(res, "joist.h_min").value == pytest.approx(450 / (6000 / 21), rel=REL)
    assert not any(c.id.startswith("joist.defl") for c in res.checks)


def test_demandas_faltantes_son_error():
    with pytest.raises(ValueError, match="no tiene demandas"):
        module().design(JoistInput(GEO, M21, ("1.2D+1.6L",), partitions="not_damageable"), DS, DMI)
    with pytest.raises(ValueError, match="vacío"):
        module().design(INP, DemandSet(()), DMI)


def test_estribos_cuando_vu_supera_phi_1_1_vc():
    ds = DemandSet(fixed_fixed("U", 16.0) + fixed_fixed("D", 8.0) + fixed_fixed("L", 3.0))
    inp = JoistInput(GEO, M21, ("U",), "D", "L", partitions="not_damageable")
    res = module().design(inp, ds, DMI)
    st = res.reinforcement.rib.stirrups_i
    # Vu ≈ 16·(3 − 0.15 − 0.42) ≈ 38.9 kN > φ·1.1Vc ≈ 32.5 kN ⇒ estribo 1 rama, s ≤ d/2
    assert st is not None and st.legs == 1 and st.s_m * 1e3 <= 212
    assert by_id(res, "joist.shear.i").passes
    assert res.status in ("ok", "warn")


def test_redistribucion_limitada_por_eps_t():
    inp = JoistInput(GEO, M21, ("U",), "D", "L", partitions="not_damageable", redistribution_i=0.15,
                     redistribution_j=0.15)
    res = module().design(inp, DS, DMI)
    # 1#5 en bw = 120: εt ≫ 0.0075 ⇒ admisible min(1000εt %, 20 %) = 20 %
    assert by_id(res, "joist.redistribution.i").value == pytest.approx(0.15 / 0.20)
    # M− = 18.441·0.85 = 15.675; M+ = 10.8 + 0.15·18.441 = 13.566
    assert by_id(res, "joist.flex.neg.i").demand == pytest.approx(18.441 * 0.85, rel=REL)
    assert by_id(res, "joist.flex.pos").demand == pytest.approx(10.8 + 0.15 * 18.441, rel=REL)
