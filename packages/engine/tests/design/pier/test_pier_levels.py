"""Pilas — requisitos por nivel de disipación (matriz §12 de 04_pilas_pilotes.md; C.21.12.4)."""

import pytest

from engine.design import Dissipation
from engine.design.common import Materials, bar
from engine.design.common.hooks import HookKind
from engine.design.pier import PierGeometry, PierReinforcement, TransverseKind
from engine.design.pier.detailing import (
    confinement_checks,
    conf_zone_required_m,
    long_length_required,
    pitch_max_zone,
    rho_s_required,
)

DES, DMO, DMI = Dissipation.DES, Dissipation.DMO, Dissipation.DMI
M28 = Materials(28, 420)
M21 = Materials(21, 420)


@pytest.mark.parametrize(("D", "free", "lv", "L"), [
    (1.0, 0.0, DES, 5.0),   # max(5·1.0, 1.8) = 5.0 m (C.21.12.4.4(a))
    (0.3, 0.0, DES, 1.8),   # max(1.5, 1.8) = 1.8 m
    (0.3, 2.0, DES, 3.8),   # + tramo sin soporte lateral (C.21.12.4.4(b))
    (1.0, 0.0, DMO, 5.0),
    (1.0, 0.0, DMI, None),  # DMI: sin zona confinada
])
def test_zona_confinada(D, free, lv, L):
    z = conf_zone_required_m(PierGeometry(D, 20.0, unsupported_length_m=free), lv)
    if L is None:
        assert z is None
    else:
        assert z.value == pytest.approx(L)


def test_rho_s_por_nivel_con_aros():
    # D = 1.0, rec 75 ⇒ Dc = 850; Ag/Ach = 1/0.7225 = 1.38408
    # C.10-5: 0.45·0.38408·28/420 = 0.011522; 0.12·28/420 = 0.0080; 0.08·28/420 = 0.005333
    g = PierGeometry(1.0, 20.0)
    hoops = TransverseKind.HOOPS
    assert rho_s_required(g, M28, DES, hoops, 75, in_zone=True).value == pytest.approx(0.011522, rel=1e-3)
    assert rho_s_required(g, M28, DMO, hoops, 75, in_zone=True).value == pytest.approx(0.005333, rel=1e-3)
    assert rho_s_required(g, M28, DMI, hoops, 75, in_zone=True) is None
    # fuera de la zona, aros: sin requisito de ρs (C.7.10.5)
    assert rho_s_required(g, M28, DES, hoops, 75, in_zone=False) is None
    # espiral en cualquier nivel: C.10-5 (C.10.9.3) en toda la pila
    assert rho_s_required(g, M28, DMI, TransverseKind.SPIRAL, 75, in_zone=False).value == pytest.approx(0.011522, rel=1e-3)


def test_separacion_en_zona_por_nivel():
    # D = 1000, 16#6, aro #3: DES so = min(D/4 = 250, 6db = 114.6, so(hx) = 150) = 114.6
    # DMO so = min(8db = 152.8, 16dbe = 152, D/3 = 333, 150) = 150 ; DMI: sin zona
    g = PierGeometry(1.0, 20.0)
    b, t = bar("#6"), bar("#3")
    assert pitch_max_zone(g, DES, b, t, 16, 75).value == pytest.approx(114.6)
    assert pitch_max_zone(g, DMO, b, t, 16, 75).value == pytest.approx(150.0)
    assert pitch_max_zone(g, DMI, b, t, 16, 75) is None


@pytest.mark.parametrize(("lv", "zf", "expected"), [
    # ld(#6, f'c 21) = 420/(2.1·√21)·19.1 = 833.6 mm
    (DES, 6.0, 6.8336),  # max(6 + 0.834, zona 5.0)
    (DES, 2.0, 5.0),     # la zona confinada gobierna en DES
    (DMO, 2.0, 5.0),
    (DMI, 2.0, 2.8336),  # DMI: solo z(M=0) + ld
])
def test_longitud_del_refuerzo_longitudinal(lv, zf, expected):
    g = PierGeometry(1.0, 20.0, fixity_depth_m=zf)
    conf = conf_zone_required_m(g, lv)
    v = long_length_required(g, M21, bar("#6"), lv, False, conf.value if conf else 0.0).value
    assert v == pytest.approx(expected, rel=1e-3)


def test_traccion_exige_refuerzo_en_toda_la_longitud():
    g = PierGeometry(1.0, 20.0, fixity_depth_m=2.0)
    for lv in (DES, DMO, DMI):
        c = long_length_required(g, M21, bar("#6"), lv, True, 5.0)
        assert c.value == 20.0
    assert "C.21.12.4.2" in long_length_required(g, M21, bar("#6"), DES, True, 5.0).clause


def test_gancho_de_aros_por_nivel():
    g = PierGeometry(1.0, 20.0)
    r = PierReinforcement(16, "#6", "#4", 100, 150, hook=HookKind.TIE_90)
    for lv, ok in ((DES, False), (DMO, False), (DMI, True)):
        cs = {c.id: c for c in confinement_checks(g, M28, r, TransverseKind.HOOPS, lv, 75).checks}
        assert cs["pier.conf.hook"].passes is ok


def test_checks_de_confinamiento_por_nivel():
    g = PierGeometry(1.0, 20.0)
    r = PierReinforcement(16, "#6", "#4", 100, 150)
    ids = {lv: {c.id for c in confinement_checks(g, M28, r, TransverseKind.HOOPS, lv, 75).checks}
           for lv in (DES, DMO, DMI)}
    for lv in (DES, DMO):
        assert {"pier.conf.zone_length", "pier.conf.rho_s_zone", "pier.conf.pitch_zone"} <= ids[lv]
    assert not ids[DMI] & {"pier.conf.zone_length", "pier.conf.rho_s_zone", "pier.conf.pitch_zone"}
