"""Diseño interno del muro (cargas mayoradas B.2.4.2) — RW-1 corregido, a mano.

Regresiones: B-M6 (reacción del suelo de servicio × 1.2 ⇒ aquí reacción de las MISMAS cargas
mayoradas), B-M1 (puntera = b1 − e1/2 ⇒ aquí la puntera real hasta la cara del vástago),
caras de tracción (vástago: suelo; talón: arriba; puntera: abajo).
"""

import pytest

from engine.design import DemandSet, DesignOptions, get
from engine.design.common import Materials
from engine.design.retaining_wall import (
    Backfill,
    BarSpacing,
    Foundation,
    RetainingWallGeometry,
    RetainingWallInput,
    RetainingWallReinforcement,
    Seismic,
    WallModel,
    ultimate_combos,
    ultimate_state,
)
from engine.design.retaining_wall.analysis import heel_demand, stem_demand, toe_demand

REL = 1e-3
M21 = Materials(21, 420)
G1 = RetainingWallGeometry(3.6, 0.30, 0.30, 0.40, 0.55, 1.65)
INP = RetainingWallInput(M21, Backfill(30.0, 18.0), Foundation(30.0, 18.0, 200.0, Df_front_m=1.0), Seismic(0.0),
                         geometry=G1)
M = WallModel(INP, G1)
U1 = ultimate_combos(False)[0]  # 1.2D + 1.6L + 1.6H


def test_combinaciones_b24():
    """NSR-10 B.2.4.2: B.2.4-2 = 1.2D + 1.6(L + H); B.2.4-5 = 1.2D + 1.0E + 1.0L (sin H);
    B.2.4-7 = 0.9D + 1.0E + 1.6H (B.2.4.2.5: H se anula solo si neutraliza E; el empuje activo suma).
    Lectura literal de la NSR-10 (γH = 0 en B.2.4-5)."""
    cs = ultimate_combos(True, 0.0)
    assert [c.name for c in cs] == ["1.2D+1.6L+1.6H", "1.2D+1.6L(lat)+1.6H", "1.2D+1.0L+1.0E",
                                    "1.2D+1.0L(lat)+1.0E", "0.9D+1.6H+1.0E"]
    assert [c.H for c in cs] == [1.6, 1.6, 0.0, 0.0, 1.6]
    assert [c.clause.split(" ")[0] for c in cs] == ["B.2.4-2"] * 2 + ["B.2.4-5"] * 2 + ["B.2.4-7"]


def test_combinaciones_b245_con_h_es_opcion_de_empresa():
    """Por defecto B.2.4-5 lleva 1.6H [EMPRESA] (decisión del ingeniero 2026-12-14); con
    company["rw_b245_gamma_H"] = 0 se obtiene la NSR-10 literal."""
    from engine.design.retaining_wall.analysis import b245_gamma_h
    assert b245_gamma_h({}) == 1.6 and b245_gamma_h(None) == 1.6
    assert b245_gamma_h({"rw_b245_gamma_H": 0.0}) == 0.0
    g = b245_gamma_h({})
    cs = ultimate_combos(True, g)
    assert [c.name for c in cs][2:4] == ["1.2D+1.0L+1.6H+1.0E", "1.2D+1.0L(lat)+1.6H+1.0E"]
    assert all(c.H == 1.6 for c in cs)
    assert "[EMPRESA]" in cs[2].clause
    with pytest.raises(ValueError):
        b245_gamma_h({"rw_b245_gamma_H": -1.0})


@pytest.mark.parametrize("gamma, Vu", [
    # Seismic(kh = 0) ⇒ E = 0; sin sobrecarga. Vu en la base del vástago = γH·½·γ·Ka·H² con Ka = 1/3:
    (0.0, 0.0),  # B.2.4-5 literal: solo 1.2D (vertical) ⇒ Vu = 0
    (1.0, 38.88),  # 1.0·½·18·3.6²/3 = 38.88 kN/m
    (1.6, 62.208),  # 1.6·½·18·3.6²/3 = 62.208 kN/m (= B.2.4-2 sin L)
])
def test_b245_empuje_estatico_en_el_vastago(gamma, Vu):
    c = ultimate_combos(True, gamma)[2]
    assert stem_demand(M, c, 3.6)[1] == pytest.approx(Vu, rel=REL, abs=1e-9)


def test_vastago_en_la_base():
    # Vu = 1.6·½·18·3.6²/3 = 62.208 kN/m ; Mu = 62.208·1.2 = 74.65 kN·m/m (= ARCO RW-1)
    Mu, Vu = stem_demand(M, U1, 3.6)
    assert Vu == pytest.approx(62.208, rel=REL)
    assert Mu == pytest.approx(74.650, rel=REL)


def test_reaccion_mayorada_y_talon_regresion_b_m6():
    # N = 1.2·156.84 = 188.208; ΣM = 1.2·227.235 − 1.6·64 = 170.282 ⇒ x̄ = 0.90476, e = 0.34524 ≤ B/6
    st = ultimate_state(M, U1)
    assert st.bp.N == pytest.approx(188.208, rel=REL)
    assert st.bp.e == pytest.approx(0.34524, rel=REL)
    assert st.bp.q_max == pytest.approx(137.66, rel=REL) and st.bp.q_min == pytest.approx(12.905, rel=2e-3)
    # Talón [0.85, 2.50]: q(0.85) = 95.245, q(2.5) = 12.905 ⇒ arriba 89.224 kN con brazo 0.61563 ⇒ 54.929
    # abajo 1.2·(24·0.4 + 18·3.6) = 89.28 kN/m · 1.65 = 147.312 con brazo 0.825 ⇒ 121.532
    # Vu = 58.09 kN/m ; Mu = 66.60 kN·m/m tracción ARRIBA (ARCO: 32.63 con q de servicio × 1.2)
    Mu, Vu = heel_demand(M, st)
    assert Vu == pytest.approx(58.088, rel=2e-3)
    assert Mu == pytest.approx(66.60, rel=2e-3)


def test_puntera_real_regresion_b_m1():
    # Puntera [0, 0.55]: q(0) = 137.66, q(0.55) = 110.214 ⇒ 68.165 kN con brazo 0.28515 ⇒ 19.437
    # peso propio 1.2·24·0.4·0.55 = 6.336 a 0.275 ⇒ 1.742 ⇒ Mu = 17.695 kN·m/m tracción ABAJO
    # (ARCO con L = b1 − e1/2 = 0.40 daba 8.16 de servicio)
    st = ultimate_state(M, U1)
    Mu, _ = toe_demand(M, st, 0.317)
    assert Mu == pytest.approx(17.695, rel=2e-3)
    # Vu a d = 0.317 de la cara: ∫_0^0.233 (q − 11.52)
    q0, slope = 137.66, (137.66 - 12.905) / 2.5
    a = 0.55 - 0.317
    Vd = (q0 - 11.52) * a - slope * a**2 / 2
    assert toe_demand(M, st, 0.317)[1] == pytest.approx(Vd, rel=2e-3)


def test_caras_de_traccion_en_el_check():
    r = RetainingWallReinforcement(BarSpacing("#5", 150), BarSpacing("#4", 300), BarSpacing("#4", 250),
                                   BarSpacing("#5", 150), BarSpacing("#5", 150), BarSpacing("#4", 250))
    res = get("retaining_wall").check(INP, r, DemandSet(()), DesignOptions())
    chk = {c.id: c for c in res.checks}
    assert "cara del suelo" in chk["RW-STEM-M"].description
    assert "tracción arriba" in chk["RW-HEEL-M"].description
    assert "tracción abajo" in chk["RW-TOE-M"].description
    # Flexión del vástago: d = 300 − 40 − 7.95 = 252.05; As = 1326.7 mm²/m (#5 c/150)
    # a = 1326.7·420/(0.85·21·1000) = 31.22; φMn = 0.9·1326.7·420·(252.05 − 15.61)/1e6 = 118.57
    assert chk["RW-STEM-M"].value == pytest.approx(118.57 / 74.65, rel=2e-3)
    # Gancho del vástago (#5): ldh = 349.7 > 400 − 75 − 15.9 = 309.1 ⇒ no cumple (C.12.5)
    assert not chk["RW-LDH"].passes
    assert chk["RW-LDH"].value == pytest.approx(309.1 / 349.74, rel=REL)
