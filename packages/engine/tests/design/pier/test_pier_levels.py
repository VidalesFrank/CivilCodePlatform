"""Pilas — requisitos por nivel de disipación (matriz §12.1 de 04_pilas_pilotes.md).

Fuente: Tabla C.15.11-1 (pilotes y cajones vaciados en sitio, columnas DMI y DES/DMO),
C.21.12.4 (solo DES) y la Nota de la Tabla (rótula en la cabeza ⇒ requisitos del C.21).
"""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation
from engine.design.common import Materials, bar
from engine.design.common.hooks import HookKind
from engine.design.pier import MODULE, PierGeometry, PierInput, PierReinforcement, TransverseKind
from engine.design.pier.detailing import (
    confinement_checks,
    conf_zone_required_m,
    long_length_required,
    longitudinal_checks,
    min_bars,
    pitch_max_general,
    pitch_max_zone,
    rho_s_required,
    tie_bar_min,
)
from engine.design.pier.levels import RULES, hinge_rules, required_hook

DES, DMO, DMI = Dissipation.DES, Dissipation.DMO, Dissipation.DMI
M28 = Materials(28, 420)
M21 = Materials(21, 420)
HOOPS, SPIRAL = TransverseKind.HOOPS, TransverseKind.SPIRAL


def test_matriz_tiene_una_fila_explicita_por_nivel():
    assert set(RULES) == {DES, DMO, DMI}
    # la Nota de la Tabla C.15.11-1 solo figura en la columna DES/DMO
    assert RULES[DES].hinge is not None and RULES[DMO].hinge is not None and RULES[DMI].hinge is None
    # C.21.12.4.4 solo DES (C.21.12.1.1)
    assert RULES[DES].seismic_zone_k_D == 5.0
    assert RULES[DMO].seismic_zone_k_D is None and RULES[DMI].seismic_zone_k_D is None


@pytest.mark.parametrize(("lv", "rho_min", "fc_min"), [(DES, 0.005, 17.5), (DMO, 0.005, 17.5), (DMI, 0.0025, 17.5)])
def test_r1_cuantia_minima_tabla_c15111(lv, rho_min, fc_min):
    """D = 0.6 m: Ag = π·600²/4 = 282 743 mm²; 8#4 ⇒ Ast = 8·129 = 1032 ⇒ ρ = 0.00365.
    Tabla C.15.11-1: ρmin = 0.0050 (DES, DMO) ⇒ no cumple; 0.0025 (DMI) ⇒ cumple.
    (Antes: 0.005 en los tres niveles por C.10.8.4, sin base para pilotes.)"""
    assert RULES[lv].rho_min == rho_min and RULES[lv].fc_min_MPa == fc_min
    g = PierGeometry(0.6, 12.0)
    r = PierReinforcement(8, "#4", "#3", 75, 200)
    c = {c.id: c for c in longitudinal_checks(g, r, lv, 75, 19, {}, kind=HOOPS)}["pier.long.rho_min"]
    assert c.value == pytest.approx((1032 / 282743.3) / rho_min, rel=1e-4)  # C/D = ρ/ρmin
    assert c.passes is (lv == DMI)
    assert "Tabla C.15.11-1" in c.clause


@pytest.mark.parametrize("lv", [DES, DMO, DMI])
def test_r2_numero_minimo_de_barras(lv):
    """Tabla C.15.11-1: 4 barras en los tres niveles; con espiral 6 (C.10.9.2). Antes: 6 siempre."""
    assert min_bars(lv, HOOPS)[0] == 4
    assert min_bars(lv, SPIRAL)[0] == 6
    g = PierGeometry(0.6, 12.0)
    r = PierReinforcement(4, "#8", "#3", 75, 200)  # ρ = 4·510/282743 = 0.0072
    cs = {c.id: c for c in longitudinal_checks(g, r, lv, 75, 19, {}, kind=HOOPS)}
    assert cs["pier.long.min_bars"].passes
    cs = {c.id: c for c in longitudinal_checks(g, r, lv, 75, 19, {}, kind=SPIRAL)}
    assert not cs["pier.long.min_bars"].passes


@pytest.mark.parametrize(("D", "free", "lv", "hinge", "L"), [
    (1.0, 0.0, DES, None, 5.0),   # max(Tabla 1.20; 5·1.0 = 5.0, 1.8) = 5.0 m (C.21.12.4.4(a))
    (0.3, 0.0, DES, None, 1.8),   # max(1.20; 1.5, 1.8) = 1.8 m
    (0.3, 2.0, DES, None, 3.8),   # + tramo sin soporte lateral 2.0 (C.21.12.4.4(b))
    (1.0, 0.0, DES, False, 5.0),  # sin rótula la zona C.21.12.4.4 sigue siendo exigible en DES
    (1.0, 0.0, DMO, None, 1.2),   # Tabla: 1.20 m superiores (antes 5.0 m por analogía)
    (1.0, 0.0, DMO, True, 5.0),   # rótula (Nota) ⇒ zona C.21.12.4.4 por analogía
    (1.0, 0.0, DMI, None, 0.6),   # Tabla: 600 mm superiores (antes: sin zona)
    (1.0, 0.0, DMI, True, 0.6),   # la Nota no aplica en DMI
])
def test_r3_r4_zona_superior(D, free, lv, hinge, L):
    z = conf_zone_required_m(PierGeometry(D, 20.0, unsupported_length_m=free), lv, hinge)
    assert z.value == pytest.approx(L)


@pytest.mark.parametrize(("lv", "hinge", "expected"), [
    (DES, None, 75.0),   # min(Tabla 75; so = min(D/4 = 250, 6·19.1 = 114.6, 150)) = 75
    (DES, False, 75.0),
    (DMO, None, 75.0),   # Tabla 75 mm en los 1.20 m (antes min(8db, 16dbe, D/3, 150) = 150)
    (DMO, True, 75.0),   # min(75; so DMO = min(152.8, 152, 333, 150) = 150) = 75
    (DMI, None, 100.0),  # Tabla 100 mm en los 600 mm (antes: sin requisito)
])
def test_r3_separacion_en_la_zona_superior(lv, hinge, expected):
    g = PierGeometry(1.0, 20.0)
    assert pitch_max_zone(g, lv, bar("#6"), bar("#3"), 16, 75, hinge).value == pytest.approx(expected)


def test_r5_so_des_gobierna_en_pilotes_pequenos():
    """D = 280 mm, #5: so = min(D/4 = 70, 6·15.9 = 95.4, so(hx) ≤ 150) = 70 < 75 de la Tabla (DES con
    rótula, C.21.6.4.3); sin rótula queda la Tabla (75)."""
    g = PierGeometry(0.28, 10.0)
    assert pitch_max_zone(g, DES, bar("#5"), bar("#3"), 6, 75, None).value == pytest.approx(70.0)
    assert pitch_max_zone(g, DES, bar("#5"), bar("#3"), 6, 75, False).value == pytest.approx(75.0)


@pytest.mark.parametrize(("lv", "hinge", "expected"), [
    # D = 1.0, rec 75 ⇒ Dc = 850; Ag/Ach = 1/0.7225 = 1.38408
    # C.10-5: 0.45·0.38408·28/420 = 0.011522; 0.12·28/420 = 0.0080; 0.08·28/420 = 0.005333
    (DES, None, 0.011522),  # rótula por defecto en DES: C.21.6.4.4(a) = max(0.0080, C.10-5)
    (DES, False, None),     # sin rótula: C.21.12.4.4 → C.21.6.4.2 es solo configuración
    (DMO, None, None),      # Tabla C.15.11-1: sin ρs (antes 0.08f'c/fyt por analogía)
    (DMO, True, 0.011522),  # Nota → C.21.3.5.5: max(0.08f'c/fyt = 0.00533, C.10-5)
    (DMI, None, None),
    (DMI, True, None),      # la Nota no aplica en DMI
])
def test_r5_rho_s_de_aros_en_la_zona(lv, hinge, expected):
    r = rho_s_required(PierGeometry(1.0, 20.0), M28, lv, HOOPS, 75, in_zone=True, hinge=hinge)
    if expected is None:
        assert r is None
    else:
        assert r.value == pytest.approx(expected, rel=1e-3)


@pytest.mark.parametrize("lv", [DES, DMO, DMI])
def test_espiral_c105_en_toda_la_pila(lv):
    """Espiral en cualquier nivel: ρs ≥ C.10-5 = 0.011522 (C.10.9.3), dentro y fuera de la zona."""
    g = PierGeometry(1.0, 20.0)
    assert rho_s_required(g, M28, lv, SPIRAL, 75, in_zone=False).value == pytest.approx(0.011522, rel=1e-3)
    assert rho_s_required(g, M28, lv, HOOPS, 75, in_zone=False) is None


@pytest.mark.parametrize("lv", [DES, DMO, DMI])
def test_r9_separacion_en_el_resto_16db(lv):
    """Tabla C.15.11-1: 16 db = 16·19.1 = 305.6 mm (#6) en la zona armada; espiral además paso libre
    ≤ 75 ⇒ s ≤ 75 + 9.5 = 84.5. Antes (aros): min(16db, 48dbe, D) de C.7.10.5.2."""
    g = PierGeometry(1.0, 20.0)
    assert pitch_max_general(g, lv, HOOPS, bar("#6"), bar("#3")).value == pytest.approx(305.6)
    assert pitch_max_general(g, lv, SPIRAL, bar("#6"), bar("#3")).value == pytest.approx(84.5)


@pytest.mark.parametrize(("lv", "D", "kind", "n"), [
    (DMI, 0.50, HOOPS, 2),   # Nº2 hasta 500 mm
    (DMI, 0.50, SPIRAL, 3),  # espiral vaciada en obra ≥ 10 mm (C.7.10.4.2)
    (DMI, 0.60, HOOPS, 3),   # Nº3 para D > 500 mm
    (DMO, 0.75, HOOPS, 3),   # Nº3 hasta 750 mm
    (DMO, 0.80, HOOPS, 4),   # Nº4 para D > 750 mm
    (DES, 0.75, HOOPS, 3),
    (DES, 1.00, SPIRAL, 4),
])
def test_r8_calibre_minimo_de_estribos(lv, D, kind, n):
    """Tabla C.15.11-1 (antes C.7.10.5.1 por calibre longitudinal, sin depender de D ni del nivel)."""
    assert tie_bar_min(PierGeometry(D, 12.0), lv, kind)[0] == n


@pytest.mark.parametrize(("lv", "L", "kw", "expected"), [
    # Tabla C.15.11-1: DES/DMO max(L/2, 6 m); DMI max(L/3, 4 m)
    (DES, 20.0, {}, 10.0),
    (DMO, 20.0, {}, 10.0),
    (DMI, 20.0, {}, 20.0 / 3.0),
    (DES, 9.0, {}, 6.0),    # max(4.5, 6)
    (DMO, 9.0, {}, 6.0),
    (DMI, 9.0, {}, 4.0),    # max(3, 4)
    # ld(#6, f'c 21) = 420/(2.1·√21)·19.1 = 833.6 mm ⇒ z(M=0) = 12 ⇒ 12.834 (C.12.10.3)
    (DES, 20.0, {"fixity_depth_m": 12.0}, 12.8336),
    (DMI, 20.0, {"fixity_depth_m": 12.0}, 12.8336),
    # estudio geotécnico indica una longitud mayor
    (DMO, 20.0, {"geotech_long_length_m": 15.0}, 15.0),
])
def test_r7_longitud_armada(lv, L, kw, expected):
    """Antes: sin z(M=0) declarada ⇒ toda la pila; con z ⇒ z + ld (DMI) o max(z + ld, 5D) (DES/DMO)."""
    g = PierGeometry(1.0, L, **kw)
    conf = conf_zone_required_m(g, lv).value
    assert long_length_required(g, M21, bar("#6"), lv, False, conf).value == pytest.approx(expected, rel=1e-4)


@pytest.mark.parametrize("lv", [DES, DMO, DMI])
def test_r7_estacion_con_momento_profunda(lv):
    """Momento mayorado a 8 m: la longitud cubre 8 + ld = 8.834 m (C.15.11.4, C.12.10.3) > Tabla DMI 6.67."""
    g = PierGeometry(1.0, 20.0)
    v = long_length_required(g, M21, bar("#6"), lv, False, 1.0, moment_depth_m=8.0).value
    assert v == pytest.approx(max(8.8336, 10.0 if lv != DMI else 0.0), rel=1e-4)


@pytest.mark.parametrize("lv", [DES, DMO, DMI])
def test_r10_traccion_exige_refuerzo_en_toda_la_longitud(lv):
    """C.15.11.3(c) en los tres niveles (DES además C.21.12.4.2): L = 20 m; con longitud del estudio
    geotécnico 8 m ⇒ max(Tabla, 8): DES/DMO max(10, 8) = 10, DMI max(6.67, 8) = 8."""
    g = PierGeometry(1.0, 20.0, fixity_depth_m=2.0)
    c = long_length_required(g, M21, bar("#6"), lv, True, 5.0)
    assert c.value == 20.0 and "C.15.11.3(c)" in c.clause
    assert ("C.21.12.4.2" in c.clause) is (lv == DES)
    g2 = PierGeometry(1.0, 20.0, geotech_long_length_m=8.0)
    assert long_length_required(g2, M21, bar("#6"), lv, True, 0.6).value == pytest.approx(10.0 if lv != DMI else 8.0)


@pytest.mark.parametrize(("lv", "hinge", "need"), [
    (DES, None, HookKind.SEISMIC),  # C.21.12.4.4 → C.21.6.4.2: estribo cerrado de confinamiento
    (DES, False, HookKind.SEISMIC),
    (DMO, None, HookKind.TIE_90),   # Tabla: sin exigencia sísmica (antes sísmico por analogía)
    (DMO, True, HookKind.SEISMIC),  # Nota → C.21.3.5.8
    (DMI, None, HookKind.TIE_90),   # C.7.1.3
    (DMI, True, HookKind.TIE_90),
])
def test_r11_gancho_de_aros(lv, hinge, need):
    assert required_hook(lv, hinge)[0] == need
    g = PierGeometry(1.0, 20.0)
    r = PierReinforcement(16, "#6", "#4", 75, 150, hook=HookKind.TIE_90)
    cs = {c.id: c for c in confinement_checks(g, M28, r, HOOPS, lv, 75, hinge=hinge).checks}
    assert cs["pier.conf.hook"].passes is (need == HookKind.TIE_90)


@pytest.mark.parametrize("lv", [DES, DMO, DMI])
def test_checks_de_la_zona_superior_en_los_tres_niveles(lv):
    g = PierGeometry(1.0, 20.0)
    r = PierReinforcement(16, "#6", "#4", 75, 150)
    ids = {c.id for c in confinement_checks(g, M28, r, HOOPS, lv, 75).checks}
    assert {"pier.conf.zone_length", "pier.conf.pitch_zone", "pier.conf.bar_size", "pier.conf.pitch"} <= ids
    # ρs de aros en la zona solo con rótula (por defecto DES)
    assert ("pier.conf.rho_s_zone" in ids) is (lv == DES)
    assert hinge_rules(lv, None) is (RULES[lv].hinge if lv == DES else None)


def test_rotula_en_dmi_se_ignora_con_advertencia():
    ds = DemandSet((Demand("S", P=800), Demand("U", P=1100, M2=150, V2=60)))
    inp = PierInput(PierGeometry(0.8, 12.0), M21, ("S",), ("U",), head_plastic_hinge=True)
    r = MODULE.design(inp, ds, DesignOptions(dissipation=DMI))
    assert any("no aplica" in w for w in r.warnings)
    assert r.reinforcement.conf_length_m == pytest.approx(0.6)


# ------------------------------------------------------------------ C.21.12.4.6 (exención)

@pytest.mark.parametrize(("lv", "hinge", "L_sin", "L_con"), [
    # DES, D = 1.0 m: sin exención max(Tabla 1.20; 5·1.0, 1.8) = 5.0 m (C.21.12.4.4(a)).
    # Con exención no hay zona C.21.12.4.4 y la rótula deja de suponerse ⇒ Tabla 1.20 m.
    (DES, None, 5.0, 1.2),
    # Rótula declarada: la Nota de la Tabla C.15.11-1 sigue exigiendo C.21 ⇒ zona de rótula 5.0 m.
    (DES, True, 5.0, 5.0),
    # DMO/DMI: C.21.12 no rige, la exención no cambia nada.
    (DMO, None, 1.2, 1.2),
    (DMI, None, 0.6, 0.6),
])
def test_c211246_exencion_zona_por_nivel(lv, hinge, L_sin, L_con):
    g = PierGeometry(1.0, 20.0)
    assert conf_zone_required_m(g, lv, hinge).value == pytest.approx(L_sin)
    assert conf_zone_required_m(g, lv, hinge, light_exempt=True).value == pytest.approx(L_con)


@pytest.mark.parametrize(("lv", "sin", "con"), [
    (DES, HookKind.SEISMIC, HookKind.TIE_90),   # C.21.12.4.4 → C.21.6.4.2 exento ⇒ C.7.1.3
    (DMO, HookKind.TIE_90, HookKind.TIE_90),
    (DMI, HookKind.TIE_90, HookKind.TIE_90),
])
def test_c211246_exencion_gancho_por_nivel(lv, sin, con):
    assert required_hook(lv, None)[0] == sin
    need, clause = required_hook(lv, None, light_exempt=True)
    assert need == con
    if lv == DES:
        assert "C.21.12.4.6" in clause


def test_c211246_exencion_rotula_por_defecto():
    """DES: la rótula se supone por defecto (criterio CivilCode); con la exención ya no, salvo que se declare."""
    assert hinge_rules(DES, None) is not None
    assert hinge_rules(DES, None, light_exempt=True) is None
    assert hinge_rules(DES, True, light_exempt=True) is not None
