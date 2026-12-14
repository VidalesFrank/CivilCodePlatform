"""Base común de diseño: valores esperados calculados a mano con NSR-10 (no con ARCO)."""

import math

import pytest

from engine.design import DesignResult, ElementType
from engine.design.common import UMBRAL_CD, Materials, bar, beta1, cd_check, ratio_check
from engine.design.common.combos import nsr10_strength_combos
from engine.design.common.cover import effective_depth_mm, min_clear_spacing_mm
from engine.design.common.development import (
    SpliceClass,
    ld_simplified,
    ldc,
    ldh,
    ldh_seismic,
    splice_class,
    splice_compression,
    splice_tension,
)
from engine.design.common.flexure import (
    as_min_flexure,
    as_required_rect,
    phi_mn_rect,
    rho_max_flexure,
    rho_temperature,
)
from engine.design.common.hooks import HookKind, standard_hook
from engine.design.common.phi import phi_flexure_axial
from engine.design.common.shear import av_min, s_max_shear, vc_simple, vc_with_axial, vs_max

M28 = Materials(fc_MPa=28.0, fy_MPa=420.0)


# ----------------------------------------------------------------- barras


def test_catalogo_nsr_incluye_9_11_14():
    assert bar("#9").area_mm2 == 645  # ARCO devolvía 0 (bug A2)
    assert bar("#11").area_mm2 == 1006
    assert bar("#14").area_mm2 == 1452
    assert bar("#4").area_mm2 == 129 and bar("#5").area_mm2 == 199  # no 127/200


@pytest.mark.parametrize("label", ["#5", "5", 5, "N5", " #5 "])
def test_designaciones_equivalentes(label):
    assert bar(label).number == 5


@pytest.mark.parametrize("label", ["#12", "#1", "None", "", "abc"])
def test_barra_desconocida_lanza_error(label):
    with pytest.raises(KeyError):
        bar(label)


# ----------------------------------------------------------------- materiales y φ


@pytest.mark.parametrize(("fc", "b1"), [(21, 0.85), (28, 0.85), (35, 0.80), (42, 0.75), (56, 0.65), (70, 0.65)])
def test_beta1(fc, b1):
    assert beta1(fc) == pytest.approx(b1)


def test_phi_transicion():
    ey = 420 / 200_000
    assert phi_flexure_axial(ey, ey) == pytest.approx(0.65)
    assert phi_flexure_axial(0.005, ey) == pytest.approx(0.90)
    mid = (ey + 0.005) / 2
    assert phi_flexure_axial(mid, ey) == pytest.approx(0.775)
    assert phi_flexure_axial(0.0, ey, spiral=True) == pytest.approx(0.75)


def test_sqrt_fc_con_tope():
    assert Materials(fc_MPa=80).sqrt_fc == pytest.approx(25 / 3)


# ----------------------------------------------------------------- desarrollo (tabla 00_bases §3.3)


@pytest.mark.parametrize(
    ("label", "fc", "expected"),
    [("#3", 21, 415), ("#4", 28, 480), ("#6", 28, 722), ("#7", 28, 1037), ("#8", 28, 1186), ("#10", 35, 1349)],
)
def test_ld_simplificado(label, fc, expected):
    ld = ld_simplified(bar(label), Materials(fc_MPa=fc))
    assert ld.value == pytest.approx(expected, rel=0.003)
    assert ld.clause == "C.12.2.2"


def test_ld_barra_superior_y_minimo():
    base = ld_simplified(bar("#4"), M28).value
    assert ld_simplified(bar("#4"), M28, top=True).value == pytest.approx(1.3 * base)
    assert ld_simplified(bar("#2"), Materials(fc_MPa=56)).value == 300.0  # mínimo 300 mm


def test_ld_no_es_el_de_arco_en_dados():
    """ARCO (dados) usa 0.055·fy·db/√f'c → #8 = 0.151 m. Lo correcto es ~1.19 m."""
    assert ld_simplified(bar("#8"), M28).value > 1100


def test_ldh_y_ldh_sismico():
    assert ldh(bar("#4"), M28).value == pytest.approx(241.9, abs=0.5)
    assert ldh(bar("#8"), Materials(fc_MPa=21)).value == pytest.approx(559, rel=0.003)
    # 420·25.4/(5.4·√28) = 373.4
    assert ldh_seismic(bar("#8"), M28).value == pytest.approx(373.4, abs=0.5)
    assert ldh(bar("#3"), Materials(fc_MPa=56)).value == 150.0  # mínimo 150 mm


def test_ldc_y_traslapos():
    # max(0.24·420/√28, 0.043·420)·15.9 = 19.05·15.9
    assert ldc(bar("#5"), M28).value == pytest.approx(302.9, abs=0.5)
    assert splice_compression(bar("#6"), M28).value == pytest.approx(0.071 * 420 * 19.1)
    assert splice_tension(1000.0, SpliceClass.B).value == 1300.0
    assert splice_tension(200.0, SpliceClass.A).value == 300.0
    assert splice_class(2.1, 0.5) == SpliceClass.A
    assert splice_class(2.1, 0.75) == SpliceClass.B
    assert splice_class(1.5, 0.25) == SpliceClass.B


def test_ganchos():
    h = standard_hook(bar("#4"), HookKind.LONG_180)
    assert h.extension_mm == 65.0 and h.bend_inner_diameter_mm == pytest.approx(6 * 12.7)
    assert standard_hook(bar("#9"), HookKind.LONG_90).bend_inner_diameter_mm == pytest.approx(8 * 28.7)
    assert standard_hook(bar("#3"), HookKind.SEISMIC).extension_mm == 75.0
    with pytest.raises(ValueError):
        standard_hook(bar("#9"), HookKind.TIE_135)


# ----------------------------------------------------------------- flexión y cortante


def test_as_requerido_mano():
    # Rn = 150e6/(0.9·300·450²) = 2.7435; ρ = 0.85·28/420·(1−√(1−2·2.7435/23.8)) = 0.006960
    As = as_required_rect(150.0, 300, 450, M28)
    assert As.value == pytest.approx(0.006960 * 300 * 450, rel=0.002)


def test_as_requerido_ida_y_vuelta():
    As = as_required_rect(150.0, 300, 450, M28).value
    assert phi_mn_rect(As, 300, 450, M28).value == pytest.approx(150.0, rel=1e-6)


def test_seccion_insuficiente_devuelve_inf():
    assert math.isinf(as_required_rect(2000.0, 200, 300, M28).value)


def test_cuantias():
    assert as_min_flexure(300, 450, M28).value == pytest.approx(1.4 / 420 * 300 * 450)
    assert as_min_flexure(300, 450, Materials(fc_MPa=35)).value == pytest.approx(
        max(0.25 * math.sqrt(35) / 420, 1.4 / 420) * 300 * 450
    )
    assert rho_max_flexure(M28).value == pytest.approx(0.85 * 0.85 * 28 / 420 * 3 / 7)
    assert rho_temperature(420) == 0.0018 and rho_temperature(280) == 0.0020


def test_cortante():
    assert vc_simple(300, 450, M28).value == pytest.approx(0.17 * math.sqrt(28) * 300 * 450 / 1e3)
    assert vc_with_axial(300, 450, 300 * 500, 0, M28).value == pytest.approx(vc_simple(300, 450, M28).value)
    assert vc_with_axial(300, 450, 300 * 500, -1e4, M28).value == 0.0  # tracción grande
    assert vs_max(300, 450, M28).value == pytest.approx(0.66 * math.sqrt(28) * 300 * 450 / 1e3)
    assert av_min(300, 150, M28).value == pytest.approx(0.35 * 300 * 150 / 420)
    assert s_max_shear(450, 50, 300, M28).value == 225
    assert s_max_shear(450, 500, 300, M28).value == pytest.approx(112.5)


def test_cover_y_separacion():
    assert effective_depth_mm(500, 40, bar("#6"), bar("#3")) == pytest.approx(500 - 40 - 9.5 - 9.55)
    assert min_clear_spacing_mm(bar("#8"), 19) == pytest.approx(25.4)
    assert min_clear_spacing_mm(bar("#4"), 25) == pytest.approx(33.33, abs=0.01)


# ----------------------------------------------------------------- C/D y contrato


def test_umbral_redondeo():
    assert UMBRAL_CD == 0.895
    assert cd_check("x", "C", "d", 0.898, 1.0).passes  # se muestra "0.90" ⇒ cumple
    assert not cd_check("x", "C", "d", 0.894, 1.0).passes
    assert math.isinf(cd_check("x", "C", "d", 10.0, 0.0).value)
    assert ratio_check("alr", "C", "ALR", 0.30, 0.30).passes
    assert not ratio_check("alr", "C", "ALR", 0.31, 0.30).passes


def test_resultado_estado_y_gobernante():
    a = cd_check("flex", "C.10", "flexión", 120, 100)
    b = cd_check("cort", "C.11", "cortante", 95, 100)
    r = DesignResult(ElementType.BEAM, "0.1.0", DesignResult.status_from((a, b)), (a, b))
    assert r.status == "ok"
    assert r.governing.id == "cort"
    c = cd_check("x", "C", "d", 50, 100)
    assert DesignResult.status_from((a, c)) == "fail"


def test_combinaciones_100_30():
    combos = nsr10_strength_combos()
    seismic = [c for c in combos if c.seismic]
    assert len(seismic) == 16  # 8 pares 100/30 × (1.2D+L, 0.9D)
    c = next(c for c in seismic if c.factors.get("Ex") == 1.0 and c.factors.get("Ey") == -0.3 and c.factors["D"] == 0.9)
    assert c.apply({"D": 100, "Ex": 10, "Ey": 10}) == pytest.approx(90 + 10 - 3)
    assert {c.name for c in combos if not c.seismic} == {"1.4D", "1.2D+1.6L"}
