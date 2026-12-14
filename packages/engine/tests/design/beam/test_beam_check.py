"""engine.design.beam — check() de refuerzo dado. Cálculos a mano NSR-10 en los comentarios.

Viga base: b = 300, h = 500 mm, f'c = 28, fy = fyt = 420 MPa, rec. libre 40 mm, estribos #3
(borde = 49.5 mm), Ln = 5.0 m entre caras de columnas 500×500.
Refuerzo: sup. I/J 4#6 (1136 mm²), sup. corrido/C 2#6; inf. 3#5 (597 mm²) en todo el vano.
d(#6) = 500 − 49.5 − 9.55 = 440.95; d(#5) = 500 − 49.5 − 7.95 = 442.55; d' (#6) = 59.05, d' (#5) = 57.45.

Demandas: "1.2D+1.6L" con wu = 40 kN/m y momentos de empotramiento; "1.2D+1.0L±E" con wg = 20 kN/m
más un momento sísmico antisimétrico Me·(1 − 2x/L), Me = 100 kN·m. Carga gravitacional para el
cortante por capacidad (dato, no supuesto): wu = 20 kN/m ⇒ Vg(cara) = 20·5/2 = 50 kN.
"""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation
from engine.design.beam import (
    BEAM_MODULE,
    BeamInput,
    BeamReinforcement,
    BeamSpan,
    FaceBars,
    SpanReinforcement,
    Splice,
    StirrupZone,
    Support,
    SupportKind,
)
from engine.design.common import Materials

REL = 0.01


def demands(L=5.0, wu=40.0, wg=20.0, Me=100.0, n=21):
    out = []
    for k in range(n):
        x = L * k / (n - 1)
        out.append(Demand("1.2D+1.6L", x, M3=-wu * L**2 / 12 + wu * x * (L - x) / 2, V2=wu * (L / 2 - x)))
        for s, nm in ((1, "+E"), (-1, "-E")):
            m = -wg * L**2 / 12 + wg * x * (L - x) / 2 + s * Me * (1 - 2 * x / L)
            out.append(Demand("1.2D+1.0L" + nm, x, M3=m, V2=wg * (L / 2 - x) + s * 2 * Me / L, seismic=True))
    return DemandSet(tuple(out))


def beam(**kw):
    span = BeamSpan("V1", 0.0, 5.0, wu_kN_m=20.0, **kw)
    sup = Support(SupportKind.COLUMN, c1_mm=500, c2_mm=500)
    return BeamInput(b_m=0.30, h_m=0.50, materials=Materials(28.0, 420.0), spans=(span,), supports=(sup, sup))


def reinf(end_stirrup: StirrupZone, center: StirrupZone | None = None, splices=()):
    center = center or StirrupZone("#3", 2, 200.0, 15)
    return BeamReinforcement((SpanReinforcement(
        span_id="V1",
        top={"I": FaceBars.of("#6", 4), "C": FaceBars.of("#6", 2), "J": FaceBars.of("#6", 4)},
        bottom={z: FaceBars.of("#5", 3) for z in "ICJ"},
        top_continuous=FaceBars.of("#6", 2),
        bottom_continuous=FaceBars.of("#5", 3),
        stirrups={"I": end_stirrup, "C": center, "J": end_stirrup},
        top_zone_i_m=1.2, top_zone_j_m=1.2, bottom_zone_i_m=2.5, bottom_zone_j_m=2.5,
        splices=tuple(splices),
    ),))


GOOD_END = StirrupZone("#3", 3, 90.0, 12)  # 50 + 11·90 = 1040 mm ≥ 2h


def by_id(res):
    return {c.id.split(":", 1)[1]: c for c in res.checks}


# --------------------------------------------------------------------------- DES


def test_des_check_capacity_shear_governs_and_vc_zero():
    res = BEAM_MODULE.check(beam(), reinf(GOOD_END), demands(), DesignOptions(dissipation=Dissipation.DES))
    c = by_id(res)
    assert res.status == "ok", [x.id for x in res.checks if not x.passes]

    # Mpr⁻(cara I): tracción 4#6 = 1136 a d = 440.95; compresión 3#5 = 597 a d' = 57.45; α·fy = 525
    #   6069c² + [597(600 − 23.8) − 1136·525]c − 600·597·57.45 = 0 ⇒ 6069c² − 252 408.6c − 20 578 590 = 0
    #   c = 82.63, a = 70.23 (> d' ✓), fs' = 182.8 MPa ⇒ Mpr⁻ = [501.46·(440.95 − 35.12) + 94.94·(440.95 − 57.45)]/1e3 = 239.92 kN·m
    # Mpr⁺(cara J): tracción 3#5 = 597 a d = 442.55; las 4#6 (d' = 59.05) quedan bajo el bloque (a < d'):
    #   6069c² + [1136·600 − 597·525]c − 600·1136·59.05 = 0 ⇒ c = 56.57, a = 48.08, fs' = −26.3 MPa
    #   Mpr⁺ = [343.32·(442.55 − 24.04) − 29.89·(442.55 − 59.05)]/1e3 = 132.22 kN·m
    # Ve = (239.92 + 132.22)/5.0 = 74.43 kN; Vu,cap(I) = 74.43 + 50 = 124.43 kN
    cap = c["BEAM-SHR-CAP-I"]
    assert cap.demand == pytest.approx(124.43, rel=REL)
    # C.21.5.4.2: Ve = 74.43 ≥ ½·124.43 = 62.21 y Pu = 0 < 300·500·28/20 = 210 kN ⇒ Vc = 0
    # Vs = 3·71·420·440.95/90 = 438.30 kN ⇒ φVn = 0.75·438.30 = 328.73 kN ⇒ C/D = 328.73/124.43 = 2.642
    assert cap.capacity == pytest.approx(328.73, rel=REL)
    assert cap.value == pytest.approx(2.642, rel=REL)
    # Análisis en d: gravedad 40·(2.5 − 0.441) = 82.36 kN gobierna sobre sismo 20·2.059 + 40 = 81.18 kN
    # El cortante por capacidad (124.43) gobierna sobre el de análisis (82.36):
    shr = c["BEAM-SHR-I"]
    assert shr.demand == pytest.approx(82.36, rel=REL)
    assert cap.demand > shr.demand
    assert cap.value < shr.value
    # Zona C (desde 1.040 m): Vu = 74.43 + 20·(2.5 − 1.04) = 103.63 kN; Vc = 0.17·√28·300·440.95 = 119.00 kN
    # Vs = 2·71·420·440.95/200 = 131.49 kN ⇒ φVn = 0.75·250.49 = 187.87 kN; C/D = 1.813
    capc = c["BEAM-SHR-CAP-C"]
    assert capc.demand == pytest.approx(103.63, rel=REL)
    assert capc.value == pytest.approx(1.813, rel=REL)


def test_des_face_strengths_and_flexure():
    res = BEAM_MODULE.check(beam(), reinf(GOOD_END), demands(), DesignOptions(dissipation=Dissipation.DES))
    c = by_id(res)
    # Mn⁻ (fy) cara I: 6069c² + [597·576.2 − 1136·420]c − 20 578 590 = 0 ⇒ c = 70.22, a = 59.69 (> 57.45 ✓)
    #   Mn⁻ = 194.74 kN·m; φMn⁻ = 0.9·194.74 = 175.27 kN·m (εt = 0.003·(440.95 − 70.22)/70.22 = 0.0158)
    # Mu⁻ en la cara = 20·25/12 + 100 = 141.67 kN·m ⇒ C/D = 175.27/141.67 = 1.237
    flx = c["BEAM-FLX-NEG-I"]
    assert flx.capacity == pytest.approx(175.27, rel=REL)
    assert flx.demand == pytest.approx(141.67, rel=REL)
    # Mn⁺ (fy): 6069c² + [681 600 − 250 740]c − 40 248 480 = 0 ⇒ c = 53.34 (a = 45.34 < d') ⇒ Mn⁺ = 107.94 kN·m
    # C.21.5.2.2: Mn⁺ ≥ ½·Mn⁻ ⇒ 107.94 ≥ 97.37 ⇒ C/D = 1.1085
    face = c["BEAM-MN-FACE-I"]
    assert face.capacity == pytest.approx(107.94, rel=REL)
    assert face.value == pytest.approx(107.94 / (0.5 * 194.74), rel=REL)
    # C.21.5.2.1: ρ sup I = 1136/(300·440.95) = 0.00859 ≤ 0.025
    assert c["BEAM-RHO-025-TOP-I"].value == pytest.approx(0.00859, rel=REL)


def test_end_moments_exposed_for_joint_module():
    # Valores a mano de los dos tests anteriores: Mn⁻ = 194.74, Mn⁺ = 107.94, Mpr⁻ = 239.92, Mpr⁺ = 132.22 kN·m
    em = {e.end: e for e in BEAM_MODULE.end_moments(beam(), reinf(GOOD_END), DesignOptions())}
    for end in ("I", "J"):
        assert em[end].Mn_neg_kNm == pytest.approx(194.74, rel=REL)
        assert em[end].Mn_pos_kNm == pytest.approx(107.94, rel=REL)
        assert em[end].Mpr_neg_kNm == pytest.approx(239.92, rel=REL)
        assert em[end].Mpr_pos_kNm == pytest.approx(132.22, rel=REL)


# --------------------------------------------------------------------------- confinamiento


def test_des_confined_spacing_lo_and_legs_fail():
    bad = StirrupZone("#3", 2, 150.0, 7)  # 50 + 6·150 = 950 mm < 2h = 1000
    res = BEAM_MODULE.check(beam(), reinf(bad), demands(), DesignOptions(dissipation=Dissipation.DES))
    c = by_id(res)
    assert res.status == "fail"
    # C.21.5.3.2 (DES, NSR-10): s₀ = min(d/4, 8db, 24dbe, 300) = min(440.95/4 = 110.24, 8·15.9 = 127.2, 228, 300)
    # = 110.24 mm (d = min(d_sup, d_inf) = 440.95; db,long,mín = #5 = 15.9) ⇒ C/D = 110.24/150 = 0.735
    assert c["BEAM-S-MAX-I"].value == pytest.approx(110.2375 / 150, rel=1e-3)
    assert not c["BEAM-S-MAX-I"].passes
    # Lo: 950 < 1000 ⇒ 0.95
    assert c["BEAM-LO-I"].value == pytest.approx(0.95)
    # C.7.10.5.3: 4#6 con s libre = (201 − 4·19.1)/3 = 41.5 ≤ 150 ⇒ ceil(3/2) + 1 = 3 ramas > 2
    assert c["BEAM-LEGS-I"].value == pytest.approx(2 / 3)


def test_dmo_confined_spacing_is_different():
    bad = StirrupZone("#3", 2, 150.0, 7)
    res = BEAM_MODULE.check(beam(), reinf(bad), demands(), DesignOptions(dissipation=Dissipation.DMO))
    c = by_id(res)
    # C.21.3.4.6 (DMO): s₀ = min(d/4, 8db, 24dbe, 300) = min(110.24, 127.2, 228, 300) = 110.24 ⇒ C/D = 0.735
    assert c["BEAM-S-MAX-I"].value == pytest.approx(110.2375 / 150, rel=1e-3)
    # C.21.3.4.7 (DMO, NSR-10): soporte lateral C.7.10.5.3 donde hay estribos cerrados de confinamiento:
    # 4#6 (s libre 41.5 ≤ 150) ⇒ esquinas + alternas = 3 ramas; hay 2 ⇒ 2/3
    assert c["BEAM-LEGS-I"].value == pytest.approx(2 / 3) and "C.21.3.4.7" in c["BEAM-LEGS-I"].clause


# --------------------------------------------------------------------------- DMO


def test_dmo_capacity_shear_uses_mn_and_full_vc():
    good = StirrupZone("#3", 3, 110.0, 10)  # 50 + 9·110 = 1040 ≥ 1000; s₀ DMO = 110.24 ✓; 3 ramas (C.21.3.4.7)
    res = BEAM_MODULE.check(beam(), reinf(good), demands(), DesignOptions(dissipation=Dissipation.DMO))
    c = by_id(res)
    assert res.status == "ok", [x.id for x in res.checks if not x.passes]
    # C.21.3.3(a): Ve = (Mn⁻I + Mn⁺J)/Ln + Vg = (194.74 + 107.94)/5 + 50 = 60.54 + 50 = 110.54 kN
    cap = c["BEAM-SHR-CAP-I"]
    assert cap.demand == pytest.approx(110.54, rel=REL)
    # Vc íntegro en DMO = 119.00 kN; Vs = 3·71·420·440.95/110 = 358.61 kN ⇒ φVn = 0.75·477.61 = 358.21 kN
    assert cap.capacity == pytest.approx(358.21, rel=REL)
    # C.21.3.4.4: Mn⁺ ≥ Mn⁻/3 ⇒ 107.94 ≥ 64.91 ⇒ C/D = 1.663
    assert c["BEAM-MN-FACE-I"].value == pytest.approx(107.94 / (194.74 / 3), rel=REL)
    # C.21.3.4.3 (NSR-10 también lo exige en DMO): ρ = 1136/(300·440.95) = 0.00859 ≤ 0.025
    assert c["BEAM-RHO-025-TOP-I"].value == pytest.approx(1136 / (300 * 440.95), rel=REL)


def test_dmo_option_b_with_doubled_E():
    good = StirrupZone("#3", 3, 110.0, 10)
    res = BEAM_MODULE.check(beam(ve_E_kN=20.0), reinf(good), demands(), DesignOptions(dissipation=Dissipation.DMO))
    # C.21.3.3(b): Vg + 2·VE = 50 + 2·20 = 90 kN < (a) = 110.54 ⇒ gobierna el menor = 90 kN
    assert by_id(res)["BEAM-SHR-CAP-I"].demand == pytest.approx(90.0, rel=REL)


# --------------------------------------------------------------------------- traslapos y entradas


def test_des_splice_location_and_stirrups():
    # Traslapo inferior #5 a 0.5 m de la cara: dentro de 2h = 1.0 m ⇒ prohibido en DES (C.21.5.2.3)
    # ld(#5) = 420·1.0/(2.1·√28)·15.9 = 601 mm (C.12.2.2, ψt = 1) ⇒ clase B = 1.3·601 = 781 mm
    spl = Splice("bottom", 0.5, 0.80, "#5")
    res = BEAM_MODULE.check(beam(), reinf(GOOD_END, splices=[spl]), demands(), DesignOptions(dissipation=Dissipation.DES))
    c = by_id(res)
    assert c["BEAM-LAP-LEN-0"].value == pytest.approx(800 / 781.25, rel=REL)
    assert c["BEAM-LAP-LOC-0"].value == pytest.approx(500 / 1000)
    # Estribos en el traslapo: s ≤ min(d/4, 100) = min(110.24, 100) = 100; la zona I tiene 90 pero
    # el traslapo invade también la zona C (@200) ⇒ 100/200 = 0.5
    assert c["BEAM-LAP-STIRRUPS-0"].value == pytest.approx(0.5)


def test_missing_gravity_load_is_an_error():
    inp = BeamInput(b_m=0.3, h_m=0.5, materials=Materials(28.0), spans=(BeamSpan("V1", 0.0, 5.0),),
                    supports=(Support(), Support()))
    with pytest.raises(ValueError, match="carga gravitacional"):
        BEAM_MODULE.check(inp, reinf(GOOD_END), demands(), DesignOptions(dissipation=Dissipation.DES))
    # En DMI no se necesita (no hay diseño por capacidad)
    res = BEAM_MODULE.check(inp, reinf(GOOD_END), demands(), DesignOptions(dissipation=Dissipation.DMI))
    assert not any("CAP" in c.id for c in res.checks)


def test_gravity_shear_from_named_combo():
    # Igual que el caso DES base pero la gravedad viene de la combinación "G" (V2 = 20·(2.5 − x)) en lugar de wu:
    # Vg(cara) = 50 kN ⇒ Vu,cap(I) = 74.43 + 50 = 124.43 kN (mismo resultado a mano)
    g = tuple(Demand("G", 5.0 * k / 20, M3=0.0, V2=20.0 * (2.5 - 5.0 * k / 20)) for k in range(21))
    inp = BeamInput(b_m=0.30, h_m=0.50, materials=Materials(28.0, 420.0),
                    spans=(BeamSpan("V1", 0.0, 5.0, gravity_combo="G"),),
                    supports=(Support(SupportKind.COLUMN, 500, 500), Support(SupportKind.COLUMN, 500, 500)))
    res = BEAM_MODULE.check(inp, reinf(GOOD_END), DemandSet(demands().demands + g), DesignOptions(dissipation=Dissipation.DES))
    assert by_id(res)["BEAM-SHR-CAP-I"].demand == pytest.approx(124.43, rel=REL)


def test_des_geometry_bw_limit():
    # C.21.5.1.3 (NSR-10): bw "no menor que el más pequeño de 0.3h y 250 mm" ⇒ bw ≥ min(0.3h, 250)
    # h = 500: min(150, 250) = 150 ⇒ bw = 200 cumple, C/D = 200/150 = 1.333
    # h = 1000: min(300, 250) = 250 ⇒ bw = 200 no cumple, C/D = 200/250 = 0.8
    for h, expected, ok in ((0.50, 200 / 150, True), (1.00, 0.8, False)):
        inp = BeamInput(b_m=0.20, h_m=h, materials=Materials(28.0, 420.0),
                        spans=(BeamSpan("V1", 0.0, 5.0, wu_kN_m=20.0),),
                        supports=(Support(SupportKind.COLUMN, 500, 500), Support(SupportKind.COLUMN, 500, 500)))
        res = BEAM_MODULE.check(inp, reinf(GOOD_END), demands(), DesignOptions(dissipation=Dissipation.DES))
        bw = by_id(res)["BEAM-GEOM-BW"]
        assert bw.value == pytest.approx(expected) and bw.passes == ok
