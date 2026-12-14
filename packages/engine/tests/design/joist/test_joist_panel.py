"""Losa nervada en dos direcciones — DDM (C.13.6, por defecto) y coeficientes [EMPRESA].

Regresiones de bugs de ARCO: H_Nervio con doble significado, Ca− = 0.66 (caso 4, m = 0.85)
y m = 0.50 que devolvía ceros.
"""

import pytest

from engine.design import DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.joist import RibbedPanelInput, panel_self_weight
from engine.design.slab.twoway import PanelGeometry

M21 = Materials(21, 420)
DMI = DesignOptions(dissipation=Dissipation.DMI)
REL = 1e-3


def ids(res):
    return {c.id: c for c in res.checks}


def panel_inp(panel, method="coefficients", **kw):
    base = dict(bw_m=0.10, h_m=0.35, tf_m=0.05, spacing_x_m=0.60, spacing_y_m=0.60, materials=M21,
                qD_super=2.0, qL=2.0, method=method)
    base.update(kw)
    return RibbedPanelInput(panel, **base)


def test_peso_propio_con_la_misma_h_que_el_diseno_regresion_H_nervio():
    # h TOTAL = 0.35 (loseta incluida). w = 24·[0.05·0.36 + 0.10·0.30·(1.2 − 0.10)]/0.36
    #   = 24·(0.018 + 0.033)/0.36 = 3.400 kN/m².
    # ARCO (S-1) usaba H_Nervio − e = 0.25 en el peso (3.0333) pero h = H_Nervio + e = 0.35 en el diseño.
    p = PanelGeometry(4.0, 5.0, "continuous", "continuous", "continuous", "continuous", alpha_f_x=5, alpha_f_y=5)
    w, _ = panel_self_weight(panel_inp(p))
    assert w == pytest.approx(3.400, rel=REL)
    assert abs(w - 3.0333) > 0.3


def test_coeficientes_caso4_m0875_usa_0_063_no_arco():
    # Caso 4 (un borde largo y uno corto continuos), La = 3.5, Lb = 4.0 ⇒ m = 0.875.
    # Tabla: Ca− = 0.066 (m = 0.85) y 0.060 (m = 0.90) ⇒ 0.063. ARCO: 0.66 ⇒ 0.360 (5.7×).
    # qD = 3.40 + 2.0 = 5.40; qu = max(1.4·5.40, 1.2·5.40 + 1.6·2.0) = 9.68 kN/m²
    # M− por nervio (franja central x) = 0.063·9.68·3.5²·0.60 = 4.482 kN·m
    p = PanelGeometry(3.5, 4.0, "continuous", "discontinuous", "continuous", "discontinuous",
                      alpha_f_x=5, alpha_f_y=5)
    res = get("joist").design(panel_inp(p), None, DMI)
    c = ids(res)
    assert c["joist.panel.x.middle.flex.neg.i"].demand == pytest.approx(0.063 * 9.68 * 3.5**2 * 0.6, rel=REL)
    # Borde discontinuo: M− = M+/3 (ACI 318-63 M3)
    pos = c["joist.panel.x.middle.flex.pos"].demand
    assert c["joist.panel.x.middle.flex.neg.j"].demand == pytest.approx(pos / 3, rel=REL)


def test_coeficientes_m_0_50_exacto_no_devuelve_ceros():
    # Caso 2, m = 2/4 = 0.50 exacto: Ca− = 0.086 (ARCO: 0 sin aviso)
    p = PanelGeometry(2.0, 4.0, "continuous", "continuous", "continuous", "continuous", alpha_f_x=5, alpha_f_y=5)
    res = get("joist").design(panel_inp(p), None, DMI)
    qu = 1.2 * 5.40 + 1.6 * 2.0
    assert ids(res)["joist.panel.x.middle.flex.neg.i"].demand == pytest.approx(0.086 * qu * 4.0 * 0.6, rel=REL)
    assert ids(res)["joist.panel.y.middle.flex.neg.i"].demand > 0  # Cb− = 0.006


def test_coeficientes_m_menor_0_5_es_error():
    p = PanelGeometry(1.9, 4.0, "continuous", "continuous", "continuous", "continuous", alpha_f_x=5, alpha_f_y=5)
    with pytest.raises(ValueError, match="UNA dirección"):
        get("joist").design(panel_inp(p), None, DMI)


def test_ddm_reticular_por_defecto():
    # Panel interior 6×6 sin vigas, columnas 0.5 m, 4 vanos por dirección. h = 0.45, tf = 0.06,
    # bw = 0.12, s = 0.80. w = 24·[0.06·0.64 + 0.12·0.39·1.48]/0.64 = 24·(0.0384 + 0.069264)/0.64 = 4.0374
    # qD = 7.0374, qL = 2.0 ≤ 2D; qu = 1.2·7.0374 + 1.6·2 = 11.645 kN/m²
    # Mo = qu·6·5.5²/8 = 264.20 kN·m; franja de columna M− = 0.65·0.75·Mo/3.0 m = 42.93 kN·m/m
    # por nervio: ×0.80 = 34.34 kN·m
    p = PanelGeometry(6.0, 6.0, "continuous", "continuous", "continuous", "continuous", cx_m=0.5, cy_m=0.5,
                      n_spans_x=4, n_spans_y=4, max_adjacent_span_diff=0.0)
    inp = panel_inp(p, method="ddm", bw_m=0.12, h_m=0.45, tf_m=0.06, spacing_x_m=0.80, spacing_y_m=0.80,
                    qD_super=3.0)
    res = get("joist").design(inp, None, DMI)
    w = 24 * (0.06 * 0.64 + 0.12 * 0.39 * 1.48) / 0.64
    qu = 1.2 * (w + 3.0) + 1.6 * 2.0
    Mo = qu * 6 * 5.5**2 / 8
    c = ids(res)
    assert c["joist.panel.x.column.flex.neg.i"].demand == pytest.approx(0.65 * 0.75 * Mo / 3.0 * 0.8, rel=REL)
    assert c["joist.panel.y.middle.flex.pos"].demand == pytest.approx(0.35 * 0.40 * Mo / 3.0 * 0.8, rel=REL)
    assert c["joist.h_min"].passes  # ln/33 = 167 mm ≤ h_eq
    assert all(x.passes for x in res.checks), [x.id for x in res.checks if not x.passes]


def test_ddm_no_aplicable_es_error_explicito():
    p = PanelGeometry(6.0, 6.0, "continuous", "continuous", "continuous", "continuous")  # sin nº de vanos
    with pytest.raises(ValueError, match="C.13.6.1.1"):
        get("joist").design(panel_inp(p, method="ddm"), None, DMI)


@pytest.mark.parametrize("level", [Dissipation.DES, Dissipation.DMO, Dissipation.DMI])
def test_panel_diafragma_por_nivel(level):
    p = PanelGeometry(4.0, 5.0, "continuous", "continuous", "continuous", "continuous", alpha_f_x=5, alpha_f_y=5)
    res = get("joist").design(panel_inp(p, forms="permanent", tf_m=0.045), None, DesignOptions(dissipation=level))
    c = ids(res)
    if level == Dissipation.DES:
        assert not c["joist.des.diaphragm.thickness"].passes
    else:
        assert "joist.des.diaphragm.thickness" not in c
