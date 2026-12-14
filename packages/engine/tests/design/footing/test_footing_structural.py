"""Zapatas — punzonamiento, cortante en una dirección y flexión (cálculo a mano NSR-10 C.11, C.15)."""

import math

import pytest

from engine.design.common import Materials
from engine.design.footing import Column, FootingGeometry, solve_pressure
from engine.design.footing.flexure import band_factor, face_moments
from engine.design.footing.punching import critical_section, punching_check, vc_two_way_MPa
from engine.design.footing.shear import one_way_shears

M21 = Materials(21, 420)
SQ = math.sqrt(21)  # 4.5826
REL = 1e-3


# ----------------------------------------------------------------- punzonamiento


@pytest.mark.parametrize(
    ("col_x", "col_y", "b0", "alpha", "phivc_kN"),
    [
        # Z-PUNCH (06_cimentaciones §7.1, coincide con la norma): pedestal 0.40, d = 0.45, f'c = 21
        # interior: b0 = 4(0.40 + 0.45) = 3.40; (c) gobierna: φVc = 0.75·0.33·√21·3.40·0.45 = 1735.3 kN
        (0.0, 0.0, 3.40, 40, 1735.3),
        # borde (cara de la columna en el borde −x): b0 = (0.40 + 0.45) + 2(0.40 + 0.225) = 2.10 → 1071.8
        (-0.8, 0.0, 2.10, 30, 1071.8),
        # esquina: b0 = 2(0.40 + 0.225) = 1.25 → 638.0
        (-0.8, -0.8, 1.25, 20, 638.0),
    ],
)
def test_perimetro_y_capacidad_por_posicion(col_x, col_y, b0, alpha, phivc_kN):
    g = FootingGeometry(2.0, 2.0, 0.55, col_x, col_y)
    cs = critical_section(g, Column(0.4), 0.45)
    assert cs.b0 == pytest.approx(b0, rel=1e-6)
    assert cs.alpha_s == alpha
    vc, _ = vc_two_way_MPa(cs, Column(0.4), M21)
    assert 0.75 * vc * cs.b0 * cs.d * 1e3 == pytest.approx(phivc_kN, rel=REL)


def test_expresion_b_con_alpha_s_gobierna_columna_grande():
    # Columna 1.50×1.50, d = 0.25: b0 = 4·1.75 = 7.0; αs·d/b0 = 40·0.25/7 = 1.4286
    # (b) 0.083(1.4286 + 2)√21 = 1.3040 MPa < (c) 0.33√21 = 1.5123 ⇒ gobierna (b)
    # (CivilCode omitía (b): sobreestimaba vc en 16 %, no conservador)
    cs = critical_section(FootingGeometry(5.0, 5.0, 0.4), Column(1.5), 0.25)
    vc, _ = vc_two_way_MPa(cs, Column(1.5), M21)
    assert vc == pytest.approx(0.083 * (40 * 0.25 / 7.0 + 2) * SQ, rel=1e-6)
    assert vc < 0.33 * SQ


def test_beta_columna_alargada_expresion_a():
    # Columna 0.30×0.90: β = 3 ⇒ (a) 0.17(1 + 2/3)√21 = 1.2984 < 0.33√21 = 1.5123
    col = Column(0.3, 0.9)
    cs = critical_section(FootingGeometry(3.0, 3.0, 0.5), col, 0.40)
    vc, _ = vc_two_way_MPa(cs, col, M21)
    assert vc == pytest.approx(0.17 * (1 + 2 / 3) * SQ, rel=1e-6)


def test_punzonamiento_con_transferencia_de_momento():
    # Zapata 3×3, columna 0.40 interior, d = 0.45; Pu = 1500, Mu,y = 300 (ex = 0.2, contacto total)
    # q = 166.67 + b·x, b = 12·300/(3·27) = 44.444 kPa/m
    # Vu = 1500 − 166.67·0.85² = 1379.58 kN
    # Msc = 300 − b·∫x²dA(crítica) = 300 − 44.444·0.85⁴/12 = 298.07 kN·m
    # γv = 1 − 1/(1 + 2/3) = 0.40; Jc = d·b1³/6 + b1·d³/6 + d·b2·b1²/2 = 0.197175 m⁴
    # vu = 1379.58/(3.40·0.45) + 0.40·298.07·0.425/0.197175 = 901.69 + 256.99 = 1158.7 kPa
    # φvc = 0.75·0.33·√21 = 1.1342 MPa ⇒ C/D = 0.979 (sin el momento sería 1.258)
    g = FootingGeometry(3.0, 3.0, 0.55)
    fld = solve_pressure(1500.0, 0.2, 0.0, 3.0, 3.0)
    ck = punching_check(fld, g, Column(0.4), M21, 0.45, "U", 0.895)
    assert ck.demand == pytest.approx(1.1587, rel=REL)
    assert ck.capacity == pytest.approx(1.1342, rel=REL)
    assert ck.value == pytest.approx(0.979, rel=REL)


# ----------------------------------------------------------------- cortante y flexión


def _trapezoid():
    # 2×2, columna 0.40 centrada, Pu = 1000, Mu,y = 150 ⇒ q = 250 + 112.5·x (kPa), contacto total
    return FootingGeometry(2.0, 2.0, 0.5), solve_pressure(1000.0, 0.15, 0.0, 2.0, 2.0)


def test_cortante_una_direccion_ambos_lados_y_ambas_direcciones():
    g, fld = _trapezoid()
    d = 0.417
    xs = 0.2 + d
    # Vu+ = L·∫[xs,1] (250 + 112.5x)dx = 2·(250(1 − xs) + 56.25(1 − xs²))
    vp = 2 * (250 * (1 - xs) + 56.25 * (1 - xs**2))
    vn = 2 * (250 * (1 - xs) - 56.25 * (1 - xs**2))
    vn_, vp_ = one_way_shears(fld, g, Column(0.4), d, "x")
    assert vp_ == pytest.approx(vp, rel=1e-6)  # 261.1 kN
    assert vn_ == pytest.approx(vn, rel=1e-6)
    # dirección y: presión media 250 en todo el ancho B: Vu = 250·2·(1 − 0.2 − d)
    vy = one_way_shears(fld, g, Column(0.4), d, "y")
    assert vy[1] == pytest.approx(250 * 2 * (0.8 - d), rel=1e-6)


def test_momento_en_la_cara_con_presion_trapezoidal():
    # Mu+ = L·∫[0.2,1](250 + 112.5x)(x − 0.2)dx = 2·(250·0.32 + 112.5·0.234667) = 212.8 kN·m
    # Mu− = 2·(250·0.32 − 112.5·0.234667) = 107.2 kN·m ; dirección y: 250·2·0.8²/2 = 160 kN·m
    g, fld = _trapezoid()
    mn, mp = face_moments(fld, g, Column(0.4), "x")
    assert mp == pytest.approx(212.8, rel=1e-6)
    assert mn == pytest.approx(107.2, rel=1e-6)
    assert max(face_moments(fld, g, Column(0.4), "y")) == pytest.approx(160.0, rel=1e-6)


def test_momento_columna_circular_usa_cuadrado_equivalente():
    # C.15.3: D = 0.50 ⇒ lado = 0.5·√π/2 = 0.4431 m; q = 1000/4 = 250; Mu = 250·2·(1 − 0.2216)²/2
    g = FootingGeometry(2.0, 2.0, 0.5)
    fld = solve_pressure(1000.0, 0.0, 0.0, 2.0, 2.0)
    col = Column(0.5, shape="circular")
    s = 0.5 * math.sqrt(math.pi) / 2
    assert max(face_moments(fld, g, col, "x")) == pytest.approx(250 * 2 * (1 - s / 2) ** 2 / 2, rel=1e-6)


def test_factor_de_banda():
    # C.15.4.4.2: β = 3.0/2.0 = 1.5 ⇒ γs = 2/2.5 = 0.80
    assert band_factor(FootingGeometry(2.0, 3.0, 0.5)) == pytest.approx(0.8)
