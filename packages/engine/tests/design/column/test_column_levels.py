"""Matriz requisito × nivel de disipación (02_columnas.md §12): un test por fila y nivel.

Todos los valores esperados son cálculos a mano. Secciones base:
- S1: 400(t2)×600(t3), 10#6 (n_x = 3, n_y = 4), estribo #3, rec. libre 40 ⇒ eje de barra 59.05 mm.
- S2: 400×600, 6#8 (n_x = 3, n_y = 2) a 60 mm del borde (rec. libre 37.8), ln = 3.0 m.
"""

import pytest

import engine.design.column  # noqa: F401
from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.column import (
    ColumnGeometry,
    ColumnInput,
    ColumnReinforcement,
    LongitudinalBars,
    TransverseBars,
    TransverseType,
)
from engine.design.common import Materials
from engine.design.common.hooks import HookKind

M28 = Materials(fc_MPa=28.0)
DES, DMO, DMI = Dissipation.DES, Dissipation.DMO, Dissipation.DMI
LEVELS = (DES, DMO, DMI)
S1 = LongitudinalBars("#6", n_x=3, n_y=4)
G = DemandSet((Demand("G", 0, 1200, V2=50, V3=30, M3=60, M2=30),))


def _ids(res):
    return {c.id: c for c in res.checks}


def _check(level, geom=None, lb=S1, tb=None, ds=G, cover=None, company=None, **inp_kw):
    geom = geom or ColumnGeometry.rect(400, 600, 3000)
    tb = tb or TransverseBars("#3", 100, 100, legs_x=3, legs_y=2)
    opts = DesignOptions(dissipation=level, clear_cover_mm=cover, company=company or {})
    return get("column").check(ColumnInput(geom, M28, **inp_kw), ColumnReinforcement(lb, tb), ds, opts)


# ------------------------------------------------------------------ dimensiones mínimas
@pytest.mark.parametrize("level,expect", [
    (DES, {"col.dims.min": (280 / 300, False), "col.dims.aspect": ((280 / 600) / 0.4, True)}),  # C.21.6.1.1-2
    (DMO, {"col.dims.min": (280 / 250, True)}),  # C.21.3.5.1
    (DMI, {}),  # sin requisito
])
def test_dimensiones_por_nivel(level, expect):
    """280×600: DES b ≥ 300 falla, 280/600 = 0.467 ≥ 0.4; DMO b ≥ 250 cumple; DMI no aplica."""
    c = _ids(_check(level, geom=ColumnGeometry.rect(280, 600, 3000), lb=LongitudinalBars("#6", n_x=2, n_y=4)))
    got = {k: v for k, v in c.items() if k.startswith("col.dims")}
    assert set(got) == set(expect)
    for k, (val, ok) in expect.items():
        assert got[k].value == pytest.approx(val, rel=1e-6)
        assert got[k].passes is ok


# ------------------------------------------------------------------ cuantía (mismo valor, artículo distinto)
@pytest.mark.parametrize("level,clause", [(DES, "C.21.6.3.1"), (DMO, "C.21.3.5.2"), (DMI, "C.10.9.1")])
def test_cuantia_por_nivel(level, clause):
    """ρ = 2 840/240 000 = 0.011833 ∈ [0.01, 0.04] en los tres niveles."""
    c = _ids(_check(level))["col.rho.max"]
    assert c.clause == clause
    assert c.value == pytest.approx(0.0118333, rel=1e-5)


# ------------------------------------------------------------------ lo
@pytest.mark.parametrize("level,lo", [(DES, 450.0), (DMO, 500.0), (DMI, None)])
def test_lo_por_nivel(level, lo):
    """300×300, ln = 2 400: DES max(300, 400, 450) = 450 (C.21.6.4.1);
    DMO max(300, 400, 500) = 500 (C.21.3.5.6(e)-(g)); DMI no hay lo."""
    res = _check(level, geom=ColumnGeometry.rect(300, 300, 2400), lb=LongitudinalBars("#5", n_x=3, n_y=3),
                 tb=TransverseBars("#3", 75, 75, 3, 3))
    c = _ids(res).get("col.conf.lo")
    if lo is None:
        assert c is None
        assert res.reinforcement.transverse.lo_mm == 0.0
    else:
        assert c.demand == pytest.approx(lo)


# ------------------------------------------------------------------ so (en lo) y s fuera de lo
@pytest.mark.parametrize("level,so,smid", [
    (DES, 100.0, 114.6),  # so = min(400/4, 6·19.1 = 114.6, 100 + (350 − 321.3)/3 = 109.6); fuera min(6db, 150)
    # DMO so = min(8·19.1 = 152.8, 16·9.5 = 152, 400/3, 150) (C.21.3.5.6);
    # fuera de lo min(2·s(lo) = 200, C.7.10.5.2 = 305.6) = 200 (C.21.3.5.11)
    (DMO, 400 / 3, 200.0),
    (DMI, 305.6, 305.6),  # C.7.10.5.2: min(16·19.1 = 305.6, 48·9.5 = 456, 400)
])
def test_separaciones_por_nivel(level, so, smid):
    c = _ids(_check(level, tb=TransverseBars("#3", 100, 100, legs_x=3, legs_y=2)))
    assert c["col.conf.s_lo"].value == pytest.approx(100 / so, rel=1e-4)
    assert c["col.conf.s_mid"].value == pytest.approx(100 / smid, rel=1e-4)


# ------------------------------------------------------------------ Ash
@pytest.mark.parametrize("level,ash_x,ash_y", [
    # Ag/Ach − 1 = 240 000/(320·520) − 1 = 0.44231; s = 100; f'c/fyt = 1/15
    (DES, 283.08, 460.00),  # max(0.3·s·bc/15·0.44231, 0.09·s·bc/15): bc = 320 → 283.08; 520 → 460.0
    (DMO, 188.72, 306.67),  # max(0.20·…·0.44231, 0.06·…): 320 → 188.72 (vs 128); 520 → 306.67 (vs 208)
    (DMI, None, None),  # no aplica (C.7.10)
])
def test_ash_por_nivel(level, ash_x, ash_y):
    c = _ids(_check(level))
    if ash_x is None:
        assert "col.conf.ash_x" not in c and "col.conf.ash_y" not in c
        return
    assert c["col.conf.ash_x"].demand == pytest.approx(ash_x, rel=1e-4)
    assert c["col.conf.ash_y"].demand == pytest.approx(ash_y, rel=1e-4)


# ------------------------------------------------------------------ ρs de aros circulares y espiral
@pytest.mark.parametrize("level,ttype,rho", [
    # D = 500, Dc = 420: C.10-5 = 0.45·((500/420)² − 1)·28/420 = 0.012517
    (DES, TransverseType.TIES, 0.012517),  # aro: max(C.10-5, 0.12·28/420 = 0.008)
    (DMO, TransverseType.TIES, 0.012517),  # aro: max(0.08·28/420 = 0.00533 (C.21-1), C.10-5) — C.21.3.5.5
    (DMI, TransverseType.TIES, None),  # aro en DMI: solo C.7.10
    (DMO, TransverseType.SPIRAL, 0.012517),  # espiral: max(C.10-5, 0.08·f'c/fyt) — C.21.3.5.5
    (DMI, TransverseType.SPIRAL, 0.012517),  # espiral: C.10-5 (C.10.9.3)
])
def test_rho_s_por_nivel(level, ttype, rho):
    res = _check(level, geom=ColumnGeometry.circ(500, 3000), lb=LongitudinalBars("#6", n_circ=8),
                 tb=TransverseBars("#3", 60, 60), transverse_type=ttype)
    c = _ids(res).get("col.conf.spiral")
    if rho is None:
        assert c is None
    else:
        assert c.demand == pytest.approx(rho, rel=1e-3)


# ------------------------------------------------------------------ hx y ramas
@pytest.mark.parametrize("level,legs_req,has_hx", [(DES, 4, True), (DMO, 4, True), (DMI, 3, False)])
def test_hx_y_ramas_por_nivel(level, legs_req, has_hx):
    """400×672, 4#10 por cara y (n_y = 4): eje a 40 + 9.5 + 16.15 = 65.65 mm ⇒ paso = 540.7/3 = 180.2 mm,
    libre 147.9 ≤ 150 (barras alternas bastan por C.7.10.5.3 ⇒ 3 ramas), pero en DES y DMO
    2·180.2 = 360.5 > 350 (hx: DES C.21.6.4.2, DMO C.21.3.5.8) ⇒ todas soportadas: 4 ramas. DMI: 3."""
    res = _check(level, geom=ColumnGeometry.rect(400, 672, 3000), lb=LongitudinalBars("#10", n_x=2, n_y=4),
                 tb=TransverseBars("#3", 100, 100, legs_x=3, legs_y=2))
    c = _ids(res)
    assert c["col.ties.support_y"].demand == legs_req
    assert c["col.ties.support_y"].passes is (legs_req <= 3)
    assert ("col.conf.hx" in c) is has_hx


# ------------------------------------------------------------------ ganchos
@pytest.mark.parametrize("level,ok", [(DES, False), (DMO, False), (DMI, True)])
def test_gancho_90_por_nivel(level, ok):
    """Gancho de 90°: DES/DMO exigen estribos cerrados de confinamiento, que por definición llevan
    gancho sísmico 135° (C.2; DES C.21.6.4.2, DMO C.21.3.5.8); DMI acepta 90° (C.7.1.3)."""
    tb = TransverseBars("#3", 100, 100, legs_x=3, legs_y=2, hook=HookKind.TIE_90)
    assert _ids(_check(level, tb=tb))["col.ties.hook"].passes is ok


# ------------------------------------------------------------------ cortante por capacidad, Vc en lo
S2 = LongitudinalBars("#8", n_x=3, n_y=2)
S2_DS = DemandSet((Demand("E", 0.0, 0.0, V2=100, M3=150, seismic=True),
                   Demand("E", 3.0, 0.0, V2=100, M3=-150, seismic=True)))


def _s2(level, tb=None, company=None, **kw):
    return _check(level, lb=S2, tb=tb or TransverseBars("#3", 100, 150, 2, 3), ds=S2_DS, cover=37.8,
                  company=company, **kw)


def test_capacidad_des_mpr():
    """Ve = 2·Mpr/ln = 2·402.5/3.0 = 268.3 kN (Mpr a mano en test_column_shear); Vc = 0 en lo."""
    lo = _ids(_s2(DES))["col.shear.capacity_lo.2"]
    assert lo.demand == pytest.approx(268.34, rel=0.01)
    assert "Vc = 0.0 kN" in lo.equation


def test_capacidad_dmo_mn():
    """DMO C.21.3.3(a): Mn con fy = 420 a P = 0 (a mano): c = 67.22 mm, a = 57.14 mm < 60
    (barra comprimida fuera del bloque, sin descuento), f's = 600·7.22/67.22 = 64.5 MPa;
    Mn = 0.85·28·400·57.14·(300 − 28.57) + 1530·64.5·240 + 1530·420·240 = 325.5 kN·m;
    Ve = 2·325.5/3.0 = 217.0 kN. Vc NO es 0: Vc = 0.17·√28·400·540 = 194.29 kN;
    Vs = 3·71·420·540/100 = 483.08 kN; φ = 0.75 ⇒ φVn = 508.03 ⇒ C/D = 2.341."""
    lo = _ids(_s2(DMO))["col.shear.capacity_lo.2"]
    assert lo.demand == pytest.approx(217.03, rel=0.01)
    assert lo.capacity == pytest.approx(0.75 * (194.29 + 483.08), rel=1e-3)


def test_capacidad_dmo_e_amplificado_menor():
    """C.21.3.3: Ve = menor de (a) 217.0 y (b) 150 kN (E amplificado entregado) = 150 kN."""
    lo = _ids(_s2(DMO, shear_amplified_e_v2_kN=150.0))["col.shear.capacity_lo.2"]
    assert lo.demand == pytest.approx(150.0)


@pytest.mark.parametrize("level,ln,cap2", [
    (DES, 3000.0, True), (DES, 3100.0, True),  # C.21.6.5.1 siempre
    (DMO, 3000.0, True), (DMO, 3100.0, True),  # C.21.3.3 siempre
    (DMI, 3000.0, True), (DMI, 3100.0, False),  # C.21.2.3: solo si ln ≤ 5·c1
])
def test_capacidad_columna_corta_por_nivel(level, ln, cap2):
    """400(t2)×600(t3): para V2 (luz en y) c1 = t3 = 600 ⇒ 5·c1 = 3 000 mm; para V3 c1 = 400 ⇒ 2 000.
    DMI con ln = 3 000 ≤ 3 000 ⇒ C.21.2.3 → C.21.3.3 en el eje 2 (no en el 3: 3 000 > 2 000);
    con ln = 3 100 > 3 000 solo el cortante del análisis (C.11). DES y DMO lo exigen siempre."""
    geom = ColumnGeometry.rect(400, 600, ln)
    c = _ids(_check(level, geom=geom, lb=S2, tb=TransverseBars("#3", 100, 150, 2, 3), ds=S2_DS, cover=37.8))
    assert ("col.shear.capacity_lo.2" in c) is cap2
    assert ("col.shear.capacity_lo.3" in c) is (level != DMI)
    assert "col.shear.2" in c


def test_capacidad_dmi_columna_corta_valores():
    """DMI, ln = 3 000 = 5·c1: Ve = (a) 2·Mn/ln = 2·325.5/3.0 = 217.0 kN (mismo Mn a mano que en DMO);
    Vc = 194.29 kN (no es 0), Vs = 3·71·420·540/100 = 483.08 kN, φ = 0.75 (C.9.3.4 no rige DMI)
    ⇒ φVn = 508.03 kN. Con (b) = 150 kN entregado, Ve = min(217.0, 150) = 150 kN."""
    lo = _ids(_s2(DMI))["col.shear.capacity_lo.2"]
    assert lo.demand == pytest.approx(217.03, rel=0.01)
    assert lo.capacity == pytest.approx(0.75 * (194.29 + 483.08), rel=1e-3)
    assert "C.21.2.3" in lo.clause and "C.21.2.3" in lo.equation
    assert _ids(_s2(DMI, shear_amplified_e_v2_kN=150.0))["col.shear.capacity_lo.2"].demand == pytest.approx(150.0)


# ------------------------------------------------------------------ alcance DMO C.21.3.2
@pytest.mark.parametrize("level,P,expect", [
    # S1 400×600, Ag·f'c/10 = 240 000·28/10 = 672 kN.
    (DES, 600.0, {"lo": 600.0, "so": 100.0, "smid": 114.6, "dims": 300.0, "ash": True}),  # C.21.6 siempre
    # DMO Pu = 600 ≤ 672 ⇒ C.21.3.4: lo = 2h = 1 200; d = 400 − 59.05 = 340.95;
    # so = min(d/4 = 85.24, 8·19.1 = 152.8, 24·9.5 = 228, 300) = 85.24; fuera s = min(d/2 = 170.48, 305.6)
    (DMO, 600.0, {"lo": 1200.0, "so": 85.2375, "smid": 170.475, "dims": 200.0, "ash": False}),
    # DMO Pu = 700 > 672 ⇒ C.21.3.5: lo = max(600, 500, 500) = 600; so = 400/3; fuera 2·s(lo) = 200
    (DMO, 700.0, {"lo": 600.0, "so": 400 / 3, "smid": 200.0, "dims": 250.0, "ash": True}),
    (DMI, 600.0, {"lo": None, "so": 305.6, "smid": 305.6, "dims": None, "ash": False}),  # C.7.10.5.2
])
def test_alcance_c2132_por_nivel(level, P, expect):
    ds = DemandSet((Demand("G", 0, P, V2=50, V3=30, M3=60, M2=30),))
    res = _check(level, ds=ds)
    c = _ids(res)
    if expect["lo"] is None:
        assert "col.conf.lo" not in c
    else:
        assert c["col.conf.lo"].demand == pytest.approx(expect["lo"])
    assert c["col.conf.s_lo"].value == pytest.approx(100 / expect["so"], rel=1e-4)
    assert c["col.conf.s_mid"].value == pytest.approx(100 / expect["smid"], rel=1e-4)
    if expect["dims"] is None:
        assert "col.dims.min" not in c
    else:
        assert c["col.dims.min"].demand == pytest.approx(expect["dims"])
    assert ("col.conf.ash_x" in c) is expect["ash"]
    if level == DMO:
        step = next(t for t in res.trace if t.clause == "C.21.3.2")
        assert ("C.21.3.4" if P <= 672 else "C.21.3.5") in step.result
        sp = res.reinforcement.splice
        assert (sp.zone_start_mm, sp.zone_end_mm) == ((0.0, 3000.0) if P <= 672 else (750.0, 2250.0))
        assert ("col.conf.hx" in c) is (P > 672)  # C.21.3.5.8 sí; C.21.3.4.7 → C.7.10.5.3 no


@pytest.mark.parametrize("P,variant", [(672.0, "C.21.3.4"), (672.01, "C.21.3.5")])
def test_umbral_c2132_dmo(P, variant):
    """C.21.3.2: C.21.3.4 cuando Pu NO excede Ag·f'c/10 = 672 kN (igualdad incluida)."""
    from engine.design.column.levels import frame_rules
    assert variant in frame_rules(DMO, P, 240_000.0, 28.0).variant
    for lv in (DES, DMI):  # en DES y DMI el umbral no cambia las reglas
        assert frame_rules(lv, P, 240_000.0, 28.0).variant == ""


# ------------------------------------------------------------------ φ = 0.60 (C.9.3.4)
@pytest.mark.parametrize("level,phi", [(DES, "0.60"), (DMO, "0.75"), (DMI, "0.75")])
def test_phi_060_por_nivel(level, phi):
    """#3, 2 ramas @ 150: Vs = 2·71·420·540/150 = 214.7 kN < V@Mn = 217.0 kN. DES: Vc = 0 en lo ⇒
    Vn = 214.7 < 217 ⇒ φ = 0.60. DMO/DMI: el Vn del análisis = 194.3 + 214.7 = 409 > 217 ⇒ 0.75."""
    tb = TransverseBars("#3", 150, 150, 2, 2)
    c = _ids(_s2(level, tb=tb))
    key = "col.shear.capacity_lo.2" if level == DES else "col.shear.2"
    assert f"φ = {phi}" in c[key].equation


@pytest.mark.parametrize("level,phi", [(DES, 0.60), (DMO, 0.60), (DMI, 0.75)])
def test_phi_060_regla_por_nivel(level, phi):
    """C.9.3.4 rige estructuras DMO y DES (no DMI): con Vn = 214.7 < V@Mn = 217.0 kN en una
    combinación sísmica, φ = 0.60 en DES y DMO, 0.75 en DMI; con Vn = 409 > 217, 0.75 en todos."""
    from engine.design.column.shear import CapacityShear, phi_for
    cap = CapacityShear("2", True, 0, 0, 0, 0, 0, 0, 217.0, False, 0, "", "")
    assert phi_for(214.7, cap, True, level, {}) == phi
    assert phi_for(409.0, cap, True, level, {}) == 0.75
    assert phi_for(214.7, cap, False, level, {}) == 0.75  # solo combinaciones con E


# ------------------------------------------------------------------ traslapo
@pytest.mark.parametrize("level,zone", [(DES, (650.0, 1950.0)), (DMO, (650.0, 1950.0)), (DMI, (0.0, 2600.0))])
def test_zona_de_traslapo_por_nivel(level, zone):
    """ln = 2 600: DES (C.21.6.3.2) y DMO (C.21.3.5.3) mitad central [ln/4, 3ln/4] = [650, 1 950];
    DMI toda la luz. ls = 573.3 mm en los tres (C.12.2.3 con s = 100 en el traslapo, ver test_column_detailing)."""
    sp = _check(level, geom=ColumnGeometry.rect(400, 600, 2600)).reinforcement.splice
    assert (sp.zone_start_mm, sp.zone_end_mm) == zone
    assert sp.length_mm == pytest.approx(573.33, rel=1e-4)


# ------------------------------------------------------------------ columna fuerte – viga débil
@pytest.mark.parametrize("level", LEVELS)
def test_scwb_por_nivel(level):
    """DES (C.21.6.2.2) y DMO (C.21.3.6.2), misma ec. C.21-4: ΣMnc = 2·325.5 = 651.1 ≥ 1.2·250 = 300
    ⇒ C/D = 2.170 (Mn a mano, ver arriba). DMI: no se exige."""
    c = _ids(_s2(level, scwb_sum_mnb_m3_kNm=250.0))
    if level in (DES, DMO):
        assert c["col.scwb.3"].value == pytest.approx(2.1703, rel=0.01)
        assert c["col.scwb.3"].clause == ("C.21.6.2.2 (C.21-4)" if level == DES else "C.21.3.6.2 (C.21-4)")
    else:
        assert "col.scwb.3" not in c


# ------------------------------------------------------------------ ALR (criterio de empresa por nivel)
@pytest.mark.parametrize("level", LEVELS)
def test_alr_limite_por_nivel(level):
    """ALR = 1 200e3/(28·240 000) = 0.1786; límite por nivel con company["alr_limit_<nivel>"]."""
    company = {"alr_limit": 0.30, f"alr_limit_{level.value}": 0.15}
    c = _ids(_check(level, company=company))["col.alr"]
    assert c.value == pytest.approx(0.178571, rel=1e-5)
    assert c.limit == 0.15 and not c.passes


# ------------------------------------------------------------------ extremo a extremo
E2E_DS = DemandSet((
    Demand("1.2D+1.6L", 0.0, 1800, 20, 10, 0, 15, 40), Demand("1.2D+1.6L", 2.6, 1780, 20, 10, 0, -13, -36),
    Demand("1.2D+L+Ex", 0.0, 1500, 120, 40, 0, 60, 220, True), Demand("1.2D+L+Ex", 2.6, 1480, 120, 40, 0, -54, -198, True),
    Demand("0.9D+Ey", 0.0, 600, 60, 110, 0, 160, 80, True), Demand("0.9D+Ey", 2.6, 580, 60, 110, 0, -144, -72, True),
))


@pytest.fixture(scope="module")
def e2e():
    out = {}
    for level in LEVELS:
        inp = ColumnInput(ColumnGeometry.rect(400, 600, 2600), M28, scwb_sum_mnb_m3_kNm=200.0,
                          scwb_sum_mnb_m2_kNm=150.0, shear_amplified_e_v2_kN=300.0, shear_amplified_e_v3_kN=250.0)
        opts = DesignOptions(dissipation=level)
        d = get("column").design(inp, E2E_DS, opts)
        c = get("column").check(inp, d.reinforcement, E2E_DS, opts)
        out[level] = (d, c)
    return out


@pytest.mark.parametrize("level", LEVELS)
def test_e2e_design_y_check_coinciden(e2e, level):
    d, c = e2e[level]
    assert d.status == "ok", [x.id for x in d.checks if not x.passes]
    assert c.checks == d.checks  # check() del armado propuesto reproduce el resultado de design()


def test_e2e_diferencias_entre_niveles(e2e):
    des, dmo, dmi = (e2e[lv][0] for lv in LEVELS)
    t = {lv: e2e[lv][0].reinforcement.transverse for lv in LEVELS}
    # Límite so en lo: DES (b/4, 6db, so(hx)) < DMO (8db, 16dbe, b/3, 150) < DMI (16db, 48dbe, b).
    # La separación real puede empatar (p. ej. Ash gobierna en DMO con 4#9 y solo 2 ramas posibles).
    so = {lv: t[lv].s_lo_mm / next(x for x in e2e[lv][0].checks if x.id == "col.conf.s_lo").value for lv in LEVELS}
    assert so[DES] < so[DMO] < so[DMI]
    assert t[DES].s_lo_mm <= t[DMO].s_lo_mm < t[DMI].s_lo_mm
    assert t[DMI].s_lo_mm == t[DMI].s_mid_mm and t[DMI].lo_mm == 0.0
    assert t[DES].lo_mm == 600.0 and t[DMO].lo_mm == 600.0  # max(600, 433, 450 | 500)
    assert t[DES].hook == HookKind.SEISMIC and t[DMO].hook == HookKind.SEISMIC and t[DMI].hook == HookKind.TIE_90
    ids = {lv: {x.id for x in e2e[lv][0].checks} for lv in LEVELS}
    assert {"col.conf.hx", "col.scwb.3", "col.dims.aspect"} <= ids[DES]
    assert "col.shear.capacity_lo.2" in ids[DES] and "col.shear.capacity_lo.2" in ids[DMO]
    assert {"col.conf.hx", "col.scwb.3"} <= ids[DMO]  # C.21.3.5.8, C.21.3.6.2
    assert "col.dims.aspect" not in ids[DMO]
    assert not ({"col.conf.hx", "col.scwb.3"} & ids[DMI])
    assert t[DMO].s_mid_mm <= 2 * t[DMO].s_lo_mm  # C.21.3.5.11
    assert not any(i.startswith(("col.conf.ash", "col.conf.lo", "col.dims")) for i in ids[DMI])
    # C.21.2.3: ln = 2 600 ≤ 5·c1 = 5·600 (V2) ⇒ C.21.3.3 en el eje 2; 2 600 > 5·400 (V3) ⇒ no
    assert "col.shear.capacity_mid.2" in ids[DMI] and "col.shear.capacity_mid.3" not in ids[DMI]
    assert {"col.conf.ash_x", "col.conf.lo", "col.dims.min"} <= ids[DMO]
    assert des.reinforcement.splice.zone_start_mm == 650.0
    assert dmo.reinforcement.splice.zone_start_mm == 650.0  # mitad central, C.21.3.5.3
    assert dmi.reinforcement.splice.zone_start_mm == 0.0


def test_design_dmo_carga_axial_baja_c2134():
    """design() en DMO con Pu,max = 400 ≤ Ag·f'c/10 = 672 kN usa C.21.3.4: lo = 2h = 2·600 = 1 200 mm
    (redondeado a 50), gancho sísmico (C.21.3.4.8), sin Ash ni hx, traslapo en toda ln; check() lo reproduce."""
    ds = DemandSet((Demand("1.2D+L+Ex", 0.0, 400, 80, 20, 0, 30, 120, True),
                    Demand("1.2D+L+Ex", 2.6, 390, 80, 20, 0, -27, -108, True)))
    inp = ColumnInput(ColumnGeometry.rect(400, 600, 2600), M28, shear_amplified_e_v2_kN=200.0,
                      shear_amplified_e_v3_kN=100.0, scwb_sum_mnb_m3_kNm=100.0, scwb_sum_mnb_m2_kNm=80.0)
    opts = DesignOptions(dissipation=DMO)
    d = get("column").design(inp, ds, opts)
    assert d.status == "ok", [x.id for x in d.checks if not x.passes]
    t = d.reinforcement.transverse
    assert t.lo_mm == 1200.0 and t.hook == HookKind.SEISMIC
    ids = {x.id for x in d.checks}
    assert not ({"col.conf.ash_x", "col.conf.hx"} & ids)
    assert d.reinforcement.splice.zone_start_mm == 0.0
    assert get("column").check(inp, d.reinforcement, ds, opts).checks == d.checks
