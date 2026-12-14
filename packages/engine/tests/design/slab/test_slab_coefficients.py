"""Método de coeficientes [EMPRESA] (ACI 318-63 M3) — tablas, interpolación y regresiones de ARCO."""

import pytest

from engine.design.slab.coefficients import M_ROWS, TABLES, coefficients, determine_case
from engine.design.slab.twoway import PanelGeometry, analyze_panel


def test_regresion_arco_ca_neg_caso4_m085_es_0066():
    # ARCO (Funciones_03_Losa.vb:12) tiene 0.66; la tabla ACI da 0.066 (serie 0.050…0.071).
    assert coefficients(4, 0.85).Ca_neg == pytest.approx(0.066)
    # m = 0.875: 0.066 + (0.875 − 0.85)/0.05·(0.060 − 0.066) = 0.063 (ARCO: 0.360)
    assert coefficients(4, 0.875).Ca_neg == pytest.approx(0.063)


def test_regresion_arco_m_050_exacto_no_devuelve_ceros():
    k = coefficients(2, 0.50)  # ARCO: intervalo abierto ⇒ ceros sin aviso
    assert (k.Ca_neg, k.Cb_neg, k.Ca_dl, k.Cb_dl, k.Ca_ll, k.Cb_ll, k.Wa) == pytest.approx(
        (0.086, 0.006, 0.037, 0.002, 0.066, 0.004, 0.94))


def test_m_menor_050_es_una_direccion_error_explicito():
    with pytest.raises(ValueError, match="UNA dirección"):
        coefficients(2, 0.49)


def test_borde_sin_definir_es_error_no_caso_cero():
    with pytest.raises(ValueError, match="no definida"):
        PanelGeometry(4.0, 5.0, "continuous", "continuous", "continuous", "")  # type: ignore[arg-type]


@pytest.mark.parametrize("pair", [(1, 1), (2, 2), (4, 4), (3, 5), (6, 7), (8, 9)])
def test_simetria_de_tablas_en_m_1(pair):
    # Con m = 1 el caso i en dirección a equivale al caso espejo j en dirección b.
    a, b = (coefficients(c, 1.0) for c in pair)
    assert (a.Ca_neg, a.Ca_dl, a.Ca_ll, a.Wa) == pytest.approx((b.Cb_neg, b.Cb_dl, b.Cb_ll, b.Wb))


def test_monotonia_de_todas_las_columnas():
    # Al disminuir m (La/Lb), la dirección corta toma más carga y la larga menos.
    for name, table in TABLES.items():
        for case, col in table.items():
            if col[0] is None:
                continue
            diffs = [col[i + 1] - col[i] for i in range(len(M_ROWS) - 1)]
            if name.startswith("Ca") or name == "Wa":
                assert all(d >= -1e-12 for d in diffs), (name, case)
            else:
                assert all(d <= 1e-12 for d in diffs), (name, case)


def test_casos_por_bordes_continuos():
    assert [determine_case(*k) for k in ((0, 0), (2, 2), (0, 2), (1, 1), (2, 0), (1, 0), (0, 1), (1, 2), (2, 1))] == list(range(1, 10))


def test_caso_S1_de_la_metodologia_por_metro():
    # §7.4: caso 2, m = 0.8, qD = 6.0333, qL = 1.8 ⇒ qu = 1.2·6.0333 + 1.6·1.8 = 10.120 kN/m²
    # Ma− = 0.065·10.12·4² = 10.525 kN·m/m (×0.6 m por nervio = 6.315, igual que ARCO)
    g = PanelGeometry(4.0, 5.0, "continuous", "continuous", "continuous", "continuous", alpha_f_x=2, alpha_f_y=2)
    an = analyze_panel(g, 6.0333, 1.8, "coefficients")
    ms = an.strip("x", "middle")
    assert an.qu == pytest.approx(10.12, rel=1e-4)
    assert ms.M_neg_start * 0.6 == pytest.approx(6.315, rel=1e-3)
    assert ms.M_pos * 0.6 == pytest.approx(2.941, rel=1e-3)
    assert an.strip("y", "middle").M_neg_end * 0.6 == pytest.approx(4.099, rel=1e-3)
    assert an.V_face["x"] * 0.6 == pytest.approx(8.622, rel=1e-3)
    # Franja de columna = 2/3 del valor central (de M a M/3 linealmente). ARCO usaba M/3.
    assert an.strip("x", "column").M_pos == pytest.approx(2 / 3 * ms.M_pos)


def test_borde_discontinuo_monolitico_un_tercio_del_positivo():
    g = PanelGeometry(4.0, 5.0, "discontinuous", "continuous", "continuous", "continuous", alpha_f_x=2, alpha_f_y=2)
    ms = analyze_panel(g, 6.0, 2.0, "coefficients").strip("x", "middle")
    assert ms.M_neg_start == pytest.approx(ms.M_pos / 3)
