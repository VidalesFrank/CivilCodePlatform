"""design() de extremo a extremo: DES rectangular, búsqueda mínima, circular con espiral, DMO."""

import pytest

import engine.design.column  # noqa: F401
from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.column import (
    ColumnGeometry,
    ColumnInput,
    LongitudinalBars,
    TransverseType,
)
from engine.design.column.designer import candidates
from engine.design.column.flexure_axial import BiaxialEvaluator, build_section, governing_pm
from engine.design.column.slenderness import evaluate
from engine.design.common import Materials, bar

M28 = Materials(fc_MPa=28.0)
DES = DesignOptions(dissipation=Dissipation.DES)
DES_MIN_AS = DesignOptions(dissipation=Dissipation.DES, company={"long_bar_preference": "min_as"})


def _inp(**kw):
    """400×600, ln = 2.6 m, vigas con ΣMnb = 200 kN·m (M3) y 150 kN·m (M2) en el nudo superior."""
    return ColumnInput(ColumnGeometry.rect(400, 600, 2600), M28, scwb_sum_mnb_m3_kNm=200.0,
                       scwb_sum_mnb_m2_kNm=150.0, **kw)


def _two_ends(combo, P, V2, V3, M3, M2, seismic, ln=2.6):
    # momentos internos de signo opuesto en los extremos ⇒ doble curvatura (pórtico sísmico)
    return (Demand(combo, 0.0, P, V2, V3, 0, M2, M3, seismic),
            Demand(combo, ln, P - 20, V2, V3, 0, -0.9 * M2, -0.9 * M3, seismic))


def _demands(scale=1.0):
    return DemandSet(
        _two_ends("1.2D+1.6L", 1800, 20, 10, 40, 15, False)
        + _two_ends("1.2D+L+Ex", 1500, 120, 40, 220 * scale, 60 * scale, True)
        + _two_ends("0.9D+Ey", 600, 60, 110, 80 * scale, 160 * scale, True)
    )


def test_des_extremo_a_extremo_rho_minima():
    """400×600, f'c 28, DES, ln = 2.6 m. Las demandas son bajas: gobierna ρmin = 1 %
    ⇒ Ast ≥ 2 400 mm². Armados simétricos con esquinas (número par de barras) en orden de Ast:
    12#5 = 2 388 (< 1 %), 8#6 = 2 272 (< 1 %), 4#9 = 2 580 (paso 472 mm > 350, DES no puede cumplir hx),
    14#5 = 2 786 ⇒ primer candidato factible y cumple P-M. Todas las verificaciones pasan."""
    res = get("column").design(_inp(), _demands(), DES)
    assert res.status == "ok", [c.id for c in res.checks if not c.passes]
    r = res.reinforcement
    assert r.longitudinal == LongitudinalBars("#5", n_x=4, n_y=5)
    assert all(c.passes for c in res.checks)
    ids = {c.id for c in res.checks}
    for cid in ("col.pm.biaxial", "col.shear.capacity_lo.2", "col.shear.capacity_lo.3", "col.conf.ash_x",
                "col.conf.ash_y", "col.conf.hx", "col.conf.lo", "col.splice.fit", "col.alr", "col.rho.min"):
        assert cid in ids
    assert r.transverse.lo_mm == 600.0  # lo = max(600, 2600/6, 450) = 600
    assert r.transverse.s_lo_mm <= 95.4  # so = 6·15.9 = 95.4 mm
    assert r.splice is not None


def test_des_gobierna_pm_y_es_minimo():
    """Momentos ×2.2: ρmin ya no basta. El armado elegido cumple y TODOS los candidatos con menor
    Ast fallan P-M (o el límite axial): la búsqueda devuelve el mínimo factible."""
    inp = _inp()
    ds = _demands(2.2)
    module = get("column")
    res = module.design(inp, ds, DES_MIN_AS)
    assert res.status == "ok", [c.id for c in res.checks if not c.passes]
    lb = res.reinforcement.longitudinal
    assert next(c for c in res.checks if c.id == "col.pm.biaxial").passes
    As = lb.area_mm2(inp.geometry.shape)
    assert As > 0.01 * 240_000 * 1.05
    cheaper = [c for c in candidates(inp, DES) if c.As < As - 1e-6]
    assert cheaper
    points = evaluate(inp.geometry, M28, ds, inp.slenderness).points
    tie = bar(res.reinforcement.transverse.bar)
    for c in cheaper:
        ev = BiaxialEvaluator(build_section(inp.geometry, c.lb, tie, 40.0, TransverseType.TIES), M28)
        g = governing_pm(ev, points, stop_below=DES.umbral_cd)
        assert g.result.cd < DES.umbral_cd, c.lb


def test_circular_espiral_des():
    inp = ColumnInput(ColumnGeometry.circ(500, 3000), M28, transverse_type=TransverseType.SPIRAL,
                      scwb_sum_mnb_m3_kNm=150.0, scwb_sum_mnb_m2_kNm=150.0)
    ds = DemandSet(_two_ends("E", 1200, 150, 100, 150, 120, True, 3.0))
    res = get("column").design(inp, ds, DES)
    assert res.status == "ok", [c.id for c in res.checks if not c.passes]
    assert res.reinforcement.longitudinal.n_circ >= 6
    t = res.reinforcement.transverse
    assert 25.0 <= t.s_lo_mm - 9.5 <= 75.0  # paso libre C.7.10.4.3
    assert next(c for c in res.checks if c.id == "col.conf.spiral").passes


def test_dmo_disena_y_advierte_sin_e_amplificado():
    inp = ColumnInput(ColumnGeometry.rect(350, 350, 2500), M28)
    ds = DemandSet(_two_ends("E", 700, 80, 60, 90, 70, True, 2.5))
    res = get("column").design(inp, ds, DesignOptions(dissipation=Dissipation.DMO))
    assert all(c.passes for c in res.checks), [c.id for c in res.checks if not c.passes]
    assert res.status == "warn"
    assert any("C.21.3.3(b)" in w for w in res.warnings)
    assert any(c.id == "col.conf.hx" for c in res.checks)  # C.21.3.5.8: hx ≤ 350 mm también en DMO
    t = res.reinforcement.transverse
    assert t.s_mid_mm <= 2 * t.s_lo_mm  # C.21.3.5.11


def test_design_respeta_calibres_permitidos():
    opts = DesignOptions(dissipation=Dissipation.DES, allowed_bars=("#3", "#4", "#7", "#8"))
    res = get("column").design(ColumnInput(ColumnGeometry.rect(400, 600, 2600), M28), _demands(), opts)
    assert res.reinforcement.longitudinal.bar in ("#7", "#8")
    assert res.reinforcement.transverse.bar in ("#3", "#4")


@pytest.mark.parametrize("dis", [Dissipation.DES, Dissipation.DMO, Dissipation.DMI])
def test_determinismo(dis):
    inp = ColumnInput(ColumnGeometry.rect(400, 500, 2800), M28)
    ds = DemandSet(_two_ends("E", 900, 90, 70, 120, 90, True, 2.8))
    a = get("column").design(inp, ds, DesignOptions(dissipation=dis))
    b = get("column").design(inp, ds, DesignOptions(dissipation=dis))
    assert a == b


def _pref(res):
    return [t for t in res.trace if t.title == "Preferencia de armado"]


@pytest.mark.parametrize("dis", [Dissipation.DES, Dissipation.DMO, Dissipation.DMI])
def test_preferencia_barras_delgadas_por_nivel(dis):
    """[EMPRESA] long_bar_preference = thin (defecto): momentos ×2.2. El mínimo Ast que cumple es
    16#7 (5×5) = 6 192 mm². Con tolerancia 15 % (≤ 7 121 mm²) el primer calibre menor que cumple
    es 24#6 (5×9) = 6 816 mm² (+10.1 %): 22#6 (6 248) no cumple P-M. Con min_as se queda 16#7.
    La regla de preferencia es independiente del nivel de disipación."""
    kw = {"scwb_sum_mnb_m3_kNm": 200.0, "scwb_sum_mnb_m2_kNm": 150.0} if dis != Dissipation.DMI else {}
    inp = ColumnInput(ColumnGeometry.rect(400, 600, 2600), M28, **kw)
    thin = get("column").design(inp, _demands(2.2), DesignOptions(
        dissipation=dis, company={"long_bar_as_tolerance": 0.15}))
    mins = get("column").design(inp, _demands(2.2), DesignOptions(
        dissipation=dis, company={"long_bar_preference": "min_as"}))
    lt, lm = thin.reinforcement.longitudinal, mins.reinforcement.longitudinal
    assert lm.bar == "#7" and lm.area_mm2(inp.geometry.shape) == pytest.approx(6192, abs=1)
    assert lt.bar == "#6" and lt.area_mm2(inp.geometry.shape) == pytest.approx(6816, abs=1)
    assert lt.area_mm2(inp.geometry.shape) <= 1.15 * 6192
    assert next(c for c in thin.checks if c.id == "col.pm.biaxial").passes
    assert len(_pref(thin)) == 1 and not _pref(mins)


def test_preferencia_tolerancia_por_defecto_no_cambia_si_el_delgado_no_cumple():
    """Tolerancia 5 % por defecto: el único #6 en rango (22#6 = 6 248 mm², +0.9 %) no cumple P-M
    ⇒ se conserva el mínimo 16#7 y no se registra preferencia."""
    res = get("column").design(_inp(), _demands(2.2), DES)
    assert res.reinforcement.longitudinal.bar == "#7"
    assert not _pref(res)
