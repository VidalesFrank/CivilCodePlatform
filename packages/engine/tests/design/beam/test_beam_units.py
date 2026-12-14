"""engine.design.beam — piezas puras. Valores esperados calculados a mano con NSR-10 (no con ARCO)."""

import pytest

from engine.design import Demand, DemandSet, Dissipation
from engine.design.beam import RULES, BeamSpan, FaceBars
from engine.design.beam import detailing as det
from engine.design.beam.envelope import build_envelope
from engine.design.beam.flexure import Arrangement, Layer, arrange, as_needed, mn_whitney, strength
from engine.design.beam.shear import capacity_end_shear, vc_effective_des, vn_required
from engine.design.common import Materials

M21 = Materials(fc_MPa=21.0, fy_MPa=420.0)
M28 = Materials(fc_MPa=28.0, fy_MPa=420.0)
REL = 0.01  # contrato: 1 % en capacidades


def _one_layer(area, y, n=4, db=19.1):
    return Arrangement((Layer(n, area, y, n * db, db),), 5, 50.0, 25.0, 2)


# ----------------------------------------------------------------- flexión


def test_strength_singly_equals_whitney_R1():
    # R1 (01_vigas.md §7): As = 1136 (4#6), α·fy = 1.25·420 = 525, f'c = 21, b = 300, d = 440 (h = 500, y = 60)
    # a = As·αfy/(0.85f'c·b) = 1136·525/(0.85·21·300) = 596 400/5355 = 111.37 mm
    # c = a/β1 = 131.0 mm; εs = 0.003·(440 − 131)/131 = 0.0071 > 525/200 000 ⇒ fluye
    # Mn = 596 400·(440 − 111.37/2)/1e6 = 229.205 kN·m
    s = strength(300, 500, _one_layer(1136, 60.0), None, M21, alpha=1.25)
    assert s.a_mm == pytest.approx(111.3725, rel=1e-4)
    assert s.Mn_kNm == pytest.approx(229.2047, rel=1e-4)
    assert mn_whitney(1136, 300, 440, M21, alpha=1.25) == pytest.approx(229.2047, rel=1e-6)


def test_strength_doubly_compression_steel_elastic():
    # b = 300, h = 500, f'c = 28, fy = 420 (α = 1). Tracción 4#7 = 1548 mm² a d = 500 − (40 + 9.5 + 22.2/2) = 439.4;
    # compresión 2#6 = 568 mm² a d' = 40 + 9.5 + 19.1/2 = 59.05 (elástica, dentro del bloque).
    # Equilibrio: 0.85f'c·b·β1·c + As'(600(c − d')/c − 0.85f'c) = As·fy
    #   ⇒ 6069·c² + [568·(600 − 23.8) − 1548·420]·c − 600·568·59.05 = 0
    #   ⇒ 6069c² − 322 878.4c − 20 124 240 = 0 ⇒ c = 90.03 mm; a = 0.85c = 76.53 mm (> d' ✓)
    # fs' = 600·(90.03 − 59.05)/90.03 = 206.5 MPa (< fy ✓)
    # Cc = 0.85·28·300·76.53 = 546.40 kN; Cs = 568·(206.5 − 23.8) = 103.76 kN
    # Mn = 546.40·(439.4 − 38.26) + 103.76·(439.4 − 59.05) = 258.65 kN·m; εt = 0.003(439.4 − 90.03)/90.03 = 0.01164
    t = _one_layer(1548, 60.6, db=22.2)
    c = _one_layer(568, 59.05, n=2)
    s = strength(300, 500, t, c, M28)
    assert s.c_mm == pytest.approx(90.03, rel=REL)
    assert s.Mn_kNm == pytest.approx(258.65, rel=REL)
    assert s.eps_t == pytest.approx(0.01164, rel=REL)
    assert s.phi == pytest.approx(0.90)


def test_arrange_one_and_two_layers():
    # b = 300, rec. libre 40, estribo #3 ⇒ borde = 49.5 mm; ancho libre w = 300 − 2·49.5 = 201 mm
    # s,min = max(25, 19.1, 4/3·19) = 25.33 mm; n,máx/capa = floor((201 + 25.33)/(19.1 + 25.33)) = floor(5.09) = 5
    a5 = arrange(FaceBars.of("#6", 5), 300, 49.5)
    assert a5.n_max_per_layer == 5 and len(a5.layers) == 1
    # s libre = (201 − 5·19.1)/4 = 26.375 mm ≥ 25.33 ✓; d = 500 − (49.5 + 9.55) = 440.95
    assert a5.clear_spacing_mm == pytest.approx(26.375)
    assert 500 - a5.centroid_mm == pytest.approx(440.95)
    # 6#6: 5 en capa 1 (y = 59.05) + 1 en capa 2 (y = 59.05 + 9.55 + 25 + 9.55 = 103.15)
    # centroide = (5·59.05 + 103.15)/6 = 66.40 ⇒ d = 433.60 mm
    a6 = arrange(FaceBars.of("#6", 6), 300, 49.5)
    assert [l.n for l in a6.layers] == [5, 1]
    assert 500 - a6.centroid_mm == pytest.approx(433.60, abs=0.01)
    # 11#6 no cabe en 2 capas
    assert not arrange(FaceBars.of("#6", 11), 300, 49.5).fits


@pytest.mark.parametrize(
    ("Mu", "expected"),
    [
        # R4: b = 300, d = 450, f'c = 21: Rn = 150e6/(0.9·300·450²) = 2.7435 MPa;
        # ρ = 0.0425·(1 − √(1 − 2·2.7435/17.85)) = 0.0071302 ⇒ As = 962.58 mm² (> As,min = 450)
        (150.0, 962.58),
        # Mu = 40: ρ = 0.0017791 ⇒ As = 240.18; As,min = 0.003333·300·450 = 450; 4/3·240.18 = 320.24 ⇒ 320.24
        (40.0, 320.24),
        # Mu = 10: As = 59.09; 4/3·59.09 = 78.79 < 450 ⇒ 78.79 (NSR C.10.5.3; ARCO daba 243 con su piso 0.0018)
        (10.0, 78.79),
        (0.0, 0.0),
    ],
)
def test_as_needed_133_rule(Mu, expected):
    assert as_needed(Mu, 300, 450, M21).value == pytest.approx(expected, rel=1e-3, abs=1e-6)


# ----------------------------------------------------------------- cortante


def test_capacity_shear_R2_des():
    # R2 (DES): Mpr⁻(1000 mm²) y Mpr⁺(600 mm²) con 1.25fy, b = 300, d = 450, f'c = 28:
    # a = 1000·525/(0.85·28·300) = 73.53 ⇒ Mpr⁻ = 525 000·(450 − 36.76)/1e6 = 216.949 kN·m
    # a = 600·525/7140 = 44.12 ⇒ Mpr⁺ = 315 000·(450 − 22.06)/1e6 = 134.801 kN·m
    mneg = mn_whitney(1000, 300, 450, M28, 1.25)
    mpos = mn_whitney(600, 300, 450, M28, 1.25)
    assert mneg == pytest.approx(216.949, rel=1e-4)
    assert mpos == pytest.approx(134.801, rel=1e-4)
    # Ve = (216.949 + 134.801)/5.0 = 70.35 kN; Vu = 70.35 + |−40| = 110.35 kN
    es = capacity_end_shear(mneg, mpos, 5.0, -40.0, label="t", clause="C.21.5.4.1")
    assert es.Ve_seismic_kN == pytest.approx(70.35, rel=1e-4)
    assert es.Vu_kN == pytest.approx(110.35, rel=1e-4)
    # C.21.5.4.2: 70.35 ≥ ½·110.35 = 55.18 y Pu = 0 < 300·500·28/20 = 210 kN ⇒ Vc = 0
    vc, _ = vc_effective_des(121.44, es.Ve_seismic_kN, es.Vu_kN, 0.0, 300 * 500, M28)
    assert vc == 0.0


@pytest.mark.parametrize(
    ("ve", "vu", "pu", "expected"),
    [
        (68.0, 128.0, 0.0, 0.0),  # R3: 68 ≥ 64 y Pu < Ag·f'c/20 = 150 000·21/20 = 157.5 kN ⇒ 0
        (68.0, 144.8, 0.0, 102.8),  # 68 < 72.4 ⇒ Vc íntegro
        (68.0, 128.0, 200.0, 102.8),  # Pu = 200 ≥ 157.5 ⇒ Vc íntegro
        (0.0, 0.0, 0.0, 102.8),  # sin demanda
    ],
)
def test_vc_effective_des_R3(ve, vu, pu, expected):
    vc, _ = vc_effective_des(102.8, ve, vu, pu, 150_000, M21)
    assert vc == pytest.approx(expected)


def test_phi_060_rule_c934a():
    # Vu = 90 ⇒ Vu/0.75 = 120 < V_mn = 150 ⇒ alternativas: llegar a V_mn = 150 (φ 0.75) o Vu/0.60 = 150 ⇒ 150, φ 0.75
    assert vn_required(90.0, 150.0) == (pytest.approx(150.0), 0.75)
    # V_mn = 160 > Vu/0.60 = 150 ⇒ basta Vn = 150 con φ = 0.60
    assert vn_required(90.0, 160.0) == (pytest.approx(150.0), 0.60)
    # Vu/0.75 = 120 ≥ V_mn = 100 ⇒ φ = 0.75
    assert vn_required(90.0, 100.0) == (pytest.approx(120.0), 0.75)


# ----------------------------------------------------------------- detallado


def test_s0_des_and_dmo():
    # DES (C.21.5.3.2, NSR-10): min(d/4, 8db, 24dbe, 300) con d = 440.95, db,long = 15.9, dbe = 9.5
    #   ⇒ min(110.24, 127.2, 228, 300) = 110.24 mm
    assert det.s0_max(RULES[Dissipation.DES], 440.95, 15.9, 9.5).value == pytest.approx(110.2375)
    # db,long = 9.5 (#3): DES min(110.24, 76.0, 228, 300) = 76.0 mm (gobierna 8db)
    assert det.s0_max(RULES[Dissipation.DES], 440.95, 9.5, 9.5).value == pytest.approx(76.0)
    # DMO: min(d/4, 8db, 24dbe, 300) con d = 450, db = 19.1, dbe = 9.5 ⇒ min(112.5, 152.8, 228, 300) = 112.5
    assert det.s0_max(RULES[Dissipation.DMO], 450.0, 19.1, 9.5).value == pytest.approx(112.5)


def test_confined_count_fixes_arco_bug_R10():
    # R10: h = 500, d = 450. ARCO: s0 = round(0.1125, 3) = 0.113, n0 = 9 ⇒ Lzc = 0.05 + 8·0.113 = 0.954 m < 2h.
    # Aquí: s0 = floor(112.5 a 10 mm) = 110; n0 = ceil((1000 − 50)/110) + 1 = ceil(8.64) + 1 = 10
    # cubierto = 50 + 9·110 = 1040 mm ≥ 2h = 1000 ✓
    s0 = det.floor_to(450 / 4, 10.0)
    assert s0 == 110.0
    n0 = det.end_zone_count(1000.0, s0)
    assert n0 == 10
    assert 50 + (n0 - 1) * s0 >= 1000.0


@pytest.mark.parametrize(
    ("n", "sc", "legs"),
    [(2, 100, 2), (3, 80, 2), (4, 41.5, 3), (5, 26.4, 3), (6, 20, 4), (3, 200, 3)],
)
def test_legs_lateral_support(n, sc, legs):
    # C.7.10.5.3: esquinas + alternas (s libre ≤ 150): ceil((n − 1)/2) + 1; si s libre > 150, todas.
    assert det.legs_for_lateral_support(n, sc) == legs


def test_cutoff_and_inflection_extensions():
    # C.12.10.3: max(d, 12db) = max(440, 12·19.1 = 229.2) = 440
    assert det.cutoff_extension(440, 19.1) == 440
    # C.12.12.3: max(d, 12db, ln/16) = max(440, 229.2, 8000/16 = 500) = 500
    assert det.negative_bar_extension(440, 19.1, 8.0) == 500


# ----------------------------------------------------------------- envolvente


def test_envelope_interpolates_faces_and_ignores_step_type():
    # Estaciones en ejes de columna (0 y 6 m); caras a 0.25 y 5.75 m. Combinaciones simples (sin MAX/MIN).
    d = DemandSet((
        Demand("G", 0.0, M3=-100.0, V2=-60.0), Demand("G", 3.0, M3=80.0, V2=0.0), Demand("G", 6.0, M3=-100.0, V2=60.0),
        Demand("S", 0.0, M3=50.0, V2=-20.0), Demand("S", 6.0, M3=-200.0, V2=-20.0),
    ))
    env = build_envelope(d, BeamSpan("V", 0.25, 5.75))
    # M⁻ en la cara i: G: −100 + 0.25/3·180 = −85; S: 50 − 0.25/6·250 = 39.58 ⇒ |M⁻| = 85
    assert env.at(env.m_neg, 0.0) == pytest.approx(85.0)
    # M⁺ en la cara i: S = 39.58
    assert env.at(env.m_pos, 0.0) == pytest.approx(50 - 250 * 0.25 / 6)
    # M⁻ en la cara j: S: 50 − 5.75/6·250 = −189.58
    assert env.at(env.m_neg, env.Ln_m) == pytest.approx(250 * 5.75 / 6 - 50)
    # |V| en la cara i: G = 60 − 0.25/3·60 = 55
    assert env.at(env.v, 0.0) == pytest.approx(55.0)
