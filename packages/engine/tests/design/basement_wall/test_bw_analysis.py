"""Muro de sótano — empujes (H.6), combinaciones (B.2.4) y viga continua, contra soluciones cerradas."""

import math

import pytest

from engine.design.basement_wall import (
    BasementWallGeometry,
    BasementWallInput,
    SeismicEarth,
    SeismicMethod,
    SoilProfile,
    Support,
    SupportKind,
    Surcharge,
    SurchargeKind,
    analyze,
)
from engine.design.basement_wall.beam_fem import solve
from engine.design.basement_wall.earth_pressure import load_cases, strength_combos
from engine.design.common import Materials

S = SupportKind
REL = 1e-3
M21 = Materials(21, 420)


def geo(kinds, els, t=0.3):
    return BasementWallGeometry(tuple(Support(e, k) for e, k in zip(els, kinds)), tuple(t for _ in els[1:]))


# ------------------------------------------------------------------ H.6.4.3


def test_K0_jaky_ocr_slope():
    assert SoilProfile(18, 3, phi_deg=30).K0h == pytest.approx(0.5)  # 1 − sin30°
    assert SoilProfile(18, 3, phi_deg=30, ocr=2.0).K0h == pytest.approx(0.5 * math.sqrt(2.0), rel=REL)  # H.6.4-4
    assert SoilProfile(18, 3, phi_deg=30, beta_deg=10).K0h == pytest.approx(0.5 * (1 + math.sin(math.radians(10))),
                                                                          rel=REL)  # H.6.4-5
    assert SoilProfile(18, 3, K0=0.45).K0h == 0.45


def test_missing_soil_inputs_raise():
    with pytest.raises(ValueError, match="φ' o K0"):
        SoilProfile(18, 3)
    g = geo([S.PINNED, S.PINNED], [0, 3])
    with pytest.raises(ValueError, match="γsat"):
        BasementWallInput(g, SoilProfile(18, 3, phi_deg=30), M21, (), 1.0, None)


def test_pressures_with_water_and_seismic():
    # Base 0, terreno a 6 m, NF a 2 m. σ'v(0) = 18·4 + (20 − 9.81)·2 = 92.38; pH = 0.5·92.38 + 9.81·2 = 65.81 kPa
    g = geo([S.FIXED, S.PINNED, S.PINNED], [0, 3, 6], 0.25)
    inp = BasementWallInput(g, SoilProfile(18, 6, phi_deg=30, gamma_sat_kN_m3=20), M21,
                            (Surcharge(10, SurchargeKind.LIVE),), 2.0, SeismicEarth(0.25, SeismicMethod.WOOD))
    lc = load_cases(inp)
    assert lc.H(0.0) == pytest.approx(65.81, rel=REL)
    assert lc.H(4.0) == pytest.approx(0.5 * 18 * 2, rel=REL)  # sobre el NF: K0·γ·z
    assert lc.L(1.0) == pytest.approx(5.0)  # K0·q
    assert lc.kh == pytest.approx(0.20)  # 0.80·0.25 (Tabla H.5.2-1)
    assert lc.E(1.0) == pytest.approx(0.2 * 18 * 6)  # Wood: kh·γ·Hs = 21.6 kPa
    sw = BasementWallInput(g, inp.soil, M21, (), 2.0, SeismicEarth(0.25, SeismicMethod.SEED_WHITMAN))
    lcs = load_cases(sw)
    assert lcs.E(6.0 - 1e-9) == pytest.approx(0.75 * 0.2 * 18 * 6, rel=REL)  # máximo arriba
    assert lcs.E(0.0) == pytest.approx(0.0, abs=1e-6)


def test_combinations_B242_seismic_uses_16H():
    g = geo([S.PINNED, S.PINNED], [0, 3])
    inp = BasementWallInput(g, SoilProfile(18, 3, phi_deg=30), M21, (Surcharge(10, SurchargeKind.DEAD),), None,
                            SeismicEarth(0.2, SeismicMethod.WOOD))
    cs = {c.clause: c for c in strength_combos(inp)}
    assert set(cs) == {"B.2.4-1", "B.2.4-2", "B.2.4-7"}
    assert (cs["B.2.4-7"].fH, cs["B.2.4-7"].fE, cs["B.2.4-7"].fD, cs["B.2.4-7"].fL) == (1.6, 1.0, 0.9, 0.0)
    assert (cs["B.2.4-2"].fH, cs["B.2.4-2"].fL, cs["B.2.4-2"].fD) == (1.6, 1.6, 1.2)


# ------------------------------------------------------------------ viga continua (soluciones cerradas)


@pytest.mark.parametrize("kinds,els,w,check", [
    ([S.PINNED, S.PINNED], [0, 4], 10.0, lambda st, R: max(s.M for s in st) == pytest.approx(20.0, rel=REL)),
    ([S.FIXED, S.FIXED], [0, 4], 10.0, lambda st, R: st[0].M == pytest.approx(-160 / 12, rel=REL)),
    ([S.FIXED, S.PINNED], [0, 4], 10.0, lambda st, R: st[0].M == pytest.approx(-20.0, rel=REL)
     and R[1][0] == pytest.approx(-15.0, rel=REL)),
    ([S.FIXED, S.FREE], [0, 3], 10.0, lambda st, R: st[0].M == pytest.approx(-45.0, rel=REL)),
    ([S.PINNED, S.PINNED, S.PINNED], [0, 4, 8], 10.0,
     lambda st, R: min(s.M for s in st) == pytest.approx(-20.0, rel=REL) and R[1][0] == pytest.approx(-50.0, rel=REL)),
])
def test_beam_closed_forms(kinds, els, w, check):
    # wL²/8, −wL²/12, −wL²/8 con R = 3wL/8, −wL²/2, dos tramos: −wL²/8 en el apoyo central y R = 1.25wL
    r = solve(geo(kinds, els), lambda y: w, 21538.0)
    assert check(r.stations, r.reactions)


def test_sign_convention_faces():
    # M > 0 ⇒ tracción en la cara libre (centro de vano); M < 0 ⇒ cara del terreno (apoyo continuo / empotramiento)
    r = solve(geo([S.PINNED, S.PINNED, S.PINNED], [0, 4, 8]), lambda y: 10.0, 21538.0)
    mid = min(r.stations, key=lambda s: abs(s.y - 1.5))
    sup = min(r.stations, key=lambda s: abs(s.y - 4.0))
    assert mid.M > 0 and sup.M < 0


def test_unstable_supports_raise():
    with pytest.raises(ValueError, match="inestable"):
        solve(geo([S.PINNED, S.FREE], [0, 3]), lambda y: 10.0, 21538.0)


# ------------------------------------------------------------------ cadena completa a mano


def test_single_span_hand_calc_envelope_and_reactions():
    # Apoyado-apoyado H = 3 m, terreno a 3 m, K0 = 0.5, γ = 18, L = 10 kPa, Wood a_max = 0.25 (kh = 0.20)
    # Tierras: triángulo 0.5·18·3 = 27 kPa en la base; L: 5 kPa uniforme; E: 0.2·18·3 = 10.8 kPa uniforme
    # B.2.4-2: w = 8 + 43.2(1 − y/3) ⇒ R_base = 8·1.5 + 43.2·3/3 = 55.2, R_top = 12 + 21.6 = 33.6
    # B.2.4-7: w = 10.8 + 43.2(1 − y/3) ⇒ R_base = 16.2 + 43.2 = 59.4, R_top = 16.2 + 21.6 = 37.8
    g = geo([S.PINNED, S.PINNED], [0, 3], 0.25)
    inp = BasementWallInput(g, SoilProfile(18, 3, phi_deg=30), M21, (Surcharge(10, SurchargeKind.LIVE),), None,
                            SeismicEarth(0.25, SeismicMethod.WOOD))
    an = analyze(inp, g)
    r2 = an.results["1.2D+1.6L+1.6H"].reactions
    r7 = an.results["0.9D+1.0E+1.6H"].reactions
    assert -r2[0][0] == pytest.approx(55.2, rel=REL) and -r2[1][0] == pytest.approx(33.6, rel=REL)
    assert -r7[0][0] == pytest.approx(59.4, rel=REL) and -r7[1][0] == pytest.approx(37.8, rel=REL)

    def m_analytic(w0, k, R0):  # w(y) = w0 + k·y; M(y) = R0·y − w0·y²/2 − k·y³/6
        return max(R0 * y - w0 * y**2 / 2 - k * y**3 / 6 for y in [i * 3 / 3000 for i in range(3001)])

    m2 = m_analytic(8 + 43.2, -43.2 / 3, 55.2)
    m7 = m_analytic(10.8 + 43.2, -43.2 / 3, 59.4)
    env = an.envelopes[0]
    assert env.M_pos == pytest.approx(max(m2, m7), rel=2e-3)
    assert env.M_pos_combo == "0.9D+1.0E+1.6H"  # D-12: el sísmico entra en la envolvente
    assert env.V == pytest.approx(59.4, rel=REL)
    assert env.M_neg == pytest.approx(0.0, abs=1e-6)


def test_equilibrium_reactions_equal_resultant():
    g = geo([S.FIXED, S.PINNED, S.PINNED], [0, 3, 6], 0.25)
    inp = BasementWallInput(g, SoilProfile(18, 5, phi_deg=32, gamma_sat_kN_m3=20), M21, (), 2.5,
                            SeismicEarth(0.3, SeismicMethod.SEED_WHITMAN))
    an = analyze(inp, g)
    lc = an.loads
    for c in an.combos:
        from engine.design.basement_wall.earth_pressure import combined

        p = combined(lc, c)
        n = 60000
        total = sum(p((i + 0.5) * 6 / n) for i in range(n)) * 6 / n
        assert -sum(R[0] for R in an.results[c.name].reactions) == pytest.approx(total, rel=1e-4)


def test_metodo_sismico_por_defecto_es_wood():
    """Decisión del ingeniero (2026-12-14): muro cortina (apoyado en losas, no cede) ⇒ Wood por
    defecto; Mononobe-Okabe queda solo para muros de contención en voladizo."""
    se = SeismicEarth(0.25)
    assert se.method == SeismicMethod.WOOD
    assert se.kh == pytest.approx(0.80 * 0.25)
