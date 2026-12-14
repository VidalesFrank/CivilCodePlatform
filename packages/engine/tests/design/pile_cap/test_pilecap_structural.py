"""Dados — puntal-tensor (Apéndice C-A), punzonamiento, cortante y flexión (casos S1/S2 de §7).

Dado 2.6 × 2.6 × 0.8, pilotes Ø0.60 en (±0.9, ±0.9), columna 0.40, f'c = 21, fy = 420,
FZ = 4000 ⇒ 1000 kN por pilote. Para comparar con la metodología se fija d = 725 mm.
"""

import pytest

from engine.design import Demand
from engine.design.common import Materials
from engine.design.pile_cap import BarLayer, CapGeometry, CapReinforcement, PileCapInput, PileSlot, PileType, distribute
from engine.design.pile_cap.structural import (
    Depths,
    face_moments,
    one_way_shear,
    punching_column,
    punching_piles,
    stm_struts_nodes,
    stm_ties,
)

M21 = Materials(21, 420)
PT = PileType("P", 0.6, 2000, 500)
SQ4 = tuple(PileSlot(x, y, "P") for x in (-0.9, 0.9) for y in (-0.9, 0.9))
DP = Depths(800.0, 725.0, 725.0)
U = 0.895


def _inp(piles=SQ4, B=2.6):
    return PileCapInput(CapGeometry.rectangle(B, B, 0.8, 0.4), M21, piles, (PT,), ("S",), ("U",), include_weight=False)


def _R0(inp, P=4000.0):
    return [distribute(inp, Demand("U", P=P), 0.0)]


def _by_id(cs):
    return {c.id: c for c in cs}


def test_s1_tensor_por_franja_corrige_arco():
    # T = 1000·0.9/0.725 = 1241.4 kN ⇒ As,req = 1241.4e3/(0.75·420) = 3940.9 mm² POR franja.
    # 20#6 uniformes en 2.6 m (rec. lat. 75): y_k = −1.21545 + 0.127942·k; franja y = 0.9 ± (0.6 + 0.725)/2
    # = [0.2375, 1.5625] ⇒ k = 12..19 ⇒ 8 barras = 2272 mm² ⇒ C/D = 0.5765.
    # ARCO: todo el acero inferior (5680) contra UN tensor ⇒ 1.44 (no conservador).
    inp = _inp()
    r = CapReinforcement(BarLayer("#6", 20), BarLayer("#6", 20))
    cs, _, _ = stm_ties(inp, DP, r, _R0(inp), U, {})
    ties = [c for c in cs if c.id.startswith("cap.stm.tie[")]
    assert len(ties) == 4  # 2 filas en x + 2 columnas en y
    for c in ties:
        assert c.demand == pytest.approx(3940.9, rel=1e-4)
        assert c.capacity == pytest.approx(2272.0)
        assert c.value == pytest.approx(0.5765, rel=1e-3)
        assert not c.passes


def test_s1_puntal_y_angulo():
    # r = 1.27279, θ = atan(0.725/1.27279) = 29.67° ≥ 25° (C-A.2.5)
    # sinθ = 0.494958, cosθ = 0.868913; h_t = 2·(800 − 725) = 150 mm
    # A = π/4·0.6²·sinθ + 0.6·0.15·cosθ = 0.139947 + 0.078202 = 0.218149 m²
    # βs = 0.60 (sin refuerzo C-A.3.3): f_ce = 0.85·0.60·21 = 10.71 ⇒ φFns = 0.75·10.71·218.149 = 1752.3 kN
    # F = 1000/0.494958 = 2020.4 ⇒ C/D = 0.8673. (ARCO: espesor = h del dado, βs = 0.75 ⇒ 1.31)
    inp = _inp()
    cs = _by_id(stm_struts_nodes(inp, DP, _R0(inp), False, U).checks)
    assert cs["cap.stm.strut_angle"].capacity == pytest.approx(29.67, abs=0.01)
    assert cs["cap.stm.strut_angle"].value == pytest.approx(29.67 / 25.0, abs=1e-3)
    assert cs["cap.stm.strut"].demand == pytest.approx(2020.4, rel=1e-4)
    assert cs["cap.stm.strut"].value == pytest.approx(0.8673, rel=1e-3)
    # con refuerzo C-A.3.3: βs = 0.75 ⇒ f_ce = 13.3875 ⇒ 2190.4 kN ⇒ 1.0842
    cs2 = _by_id(stm_struts_nodes(inp, DP, _R0(inp), True, U).checks)
    assert cs2["cap.stm.strut"].value == pytest.approx(1.0842, rel=1e-3)


def test_s1_nodos():
    # columna (CCC): 0.75·0.85·21·0.16·1000 = 2142 kN vs ΣR = 4000 ⇒ 0.5355
    # pilote (CCT): 0.75·0.85·0.80·21·π·0.6²/4·1000 = 3028.2 kN vs 1000 ⇒ 3.028
    inp = _inp()
    cs = _by_id(stm_struts_nodes(inp, DP, _R0(inp), False, U).checks)
    assert cs["cap.stm.node_column"].value == pytest.approx(0.5355, rel=1e-3)
    assert cs["cap.stm.node_pile"].value == pytest.approx(3.028, rel=1e-3)


def test_regresion_arco_longitud_de_desarrollo_del_tensor():
    # ARCO: ld(#4) = 0.055·420·12.7/√21 = 0.064 m. NSR-10 C.12.2.2: 420/(2.1·√21)·12.7 = 554.3 mm.
    # Disponible (C-A.4.3.2): borde − eje + Dp/2 − rec = 400 + 300 − 75 = 625 mm ⇒ 1.1276
    inp = _inp()
    r = CapReinforcement(BarLayer("#4", 40, hooked=False), BarLayer("#4", 40, hooked=False))
    cs, _, _ = stm_ties(inp, DP, r, _R0(inp), U, {})
    a = _by_id(cs)["cap.stm.anchorage_x"]
    assert a.capacity == pytest.approx(625.0)
    assert a.demand == pytest.approx(554.3, rel=1e-3)
    # con gancho: ldh = 0.24·420/√21·12.7·0.7 = 195.5 mm (C.12.5.2, C.12.5.3a)
    rh = CapReinforcement(BarLayer("#4", 40), BarLayer("#4", 40))
    cs, _, _ = stm_ties(inp, DP, rh, _R0(inp), U, {})
    assert _by_id(cs)["cap.stm.anchorage_x"].demand == pytest.approx(195.5, rel=1e-3)


def test_s2_punzonamiento_columna():
    # b0 = 4·(0.4 + 0.725) = 4.50 m; gobierna 0.33√21 = 1.5123 MPa ⇒ φVc = 0.75·1.5123·4.5·0.725·1e3 = 3700.3
    # pilotes: centro a √2·(0.9 − 0.5625) = 0.477 m fuera > Dp/2 ⇒ reacción completa ⇒ Vu = 4000 ⇒ 0.9251
    inp = _inp()
    (c,), _ = punching_column(inp, DP, _R0(inp), U)
    assert c.capacity == pytest.approx(3700.3, rel=1e-4)
    assert c.value == pytest.approx(0.9251, rel=1e-3)


def test_c1554_interpolacion_por_pilote():
    # Rombo: pilotes (±0.7, 0), (0, ±0.7); columna 0.40; d = 600 ⇒ semilado 0.5; centro 0.2 fuera
    # f = (0.2 + 0.3)/0.6 = 0.8333 ⇒ Vu = 4·0.8333·1000 = 3333.3 (ARCO: todo o nada ⇒ 4000)
    piles = (PileSlot(0.7, 0, "P"), PileSlot(-0.7, 0, "P"), PileSlot(0, 0.7, "P"), PileSlot(0, -0.7, "P"))
    inp = _inp(piles, B=2.4)
    (c,), _ = punching_column(inp, Depths(800, 600, 600), _R0(inp), U)
    assert c.demand == pytest.approx(3333.33, rel=1e-4)
    # b0 = 4.0; coeficientes (a) 0.51, (b) 0.083(40·0.6/4 + 2) = 0.664, (c) 0.33 ⇒ gobierna (c):
    # φVc = 0.75·0.33·√21·4.0·0.6·1e3 = 2722.1
    assert c.capacity == pytest.approx(2722.1, rel=1e-4)


def test_punzonamiento_pilote_de_esquina():
    # NO EN ARCO. rp = 0.3 + 0.3625 = 0.6625; bordes a 0.4 ⇒ cos φ = 0.60377 ⇒ φ = 52.86°;
    # fuera: 105.72° + 105.72° − 15.72° = 195.72° ⇒ dentro 164.28° ⇒ b0 = 0.6625·2.8672 = 1.8995 m
    # esquina αs = 20; gobierna 0.33√21 ⇒ φVc = 0.75·1.5123·1.8995·0.725·1e3 = 1561.9 ⇒ C/D = 1.562
    inp = _inp()
    (c,), _ = punching_piles(inp, DP, _R0(inp), U)
    assert c.capacity == pytest.approx(1561.9, rel=0.01)
    assert c.value == pytest.approx(1.562, rel=0.01)


def test_cortante_una_direccion_c1554():
    # NO EN ARCO. Sección x = 0.2 + 0.725 = 0.925; pilote en 0.9 ⇒ 0.025 dentro ⇒ f = 0.275/0.6 = 0.4583
    # Vu = 2·0.4583·1000 = 916.7; φVc = 0.75·0.17·√21·2.6·0.725·1e3 = 1101.4 ⇒ 1.2015
    inp = _inp()
    cs = _by_id(one_way_shear(inp, DP, _R0(inp), U))
    assert cs["cap.shear.one_way_x"].demand == pytest.approx(916.67, rel=1e-4)
    assert cs["cap.shear.one_way_x"].value == pytest.approx(1.2015, rel=1e-3)


def test_momento_en_la_cara_de_la_columna():
    # Mu = 2·1000·(0.9 − 0.2) = 1400 kN·m por dirección
    inp = _inp()
    fm = {f.axis: f for f in face_moments(inp, _R0(inp))}
    assert fm["x"].Mu_bottom == pytest.approx(1400.0)
    assert fm["y"].Mu_bottom == pytest.approx(1400.0)
    assert fm["x"].Mu_top == 0.0


def test_pilotes_a_traccion_generan_flexion_superior():
    # Mx = +3000 (comprime −y): b = −3000/3.24 ⇒ +y: 250 − 833.3 = −583.3 kN por pilote (tracción)
    # Mu⁻ (barras en y, cara +y) = 2·583.3·0.7 = 816.7 kN·m
    inp = _inp()
    fm = {f.axis: f for f in face_moments(inp, [distribute(inp, Demand("U", P=1000, M2=3000), 0.0)])}
    assert fm["y"].Mu_top == pytest.approx(2 * (925.926 * 0.9 - 250) * 0.7, rel=1e-4)
    # Cara +x: (0.9, +0.9) a tracción −583.3 y (0.9, −0.9) a compresión 1083.3. Cada signo se acumula
    # por separado (flexión negativa local en la franja del pilote a tracción, conservador):
    # Mu⁻ = 583.3·0.7 = 408.3; Mu⁺ = 1083.3·0.7 = 758.3 kN·m
    assert fm["x"].Mu_top == pytest.approx(408.333, rel=1e-4)
    assert fm["x"].Mu_bottom == pytest.approx(758.333, rel=1e-4)
