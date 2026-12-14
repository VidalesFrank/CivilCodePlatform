"""engine.design.beam — matriz requisito × nivel (01_vigas.md §12). Una prueba por fila, para DES/DMO/DMI.

Viga base (igual que test_beam_check.py): b = 300, h = 500, f'c = 28, fy = 420, rec. 40, estribos #3,
Ln = 5.0 m, columnas 500×500. Sup. I/J 4#6, sup. C/corrido 2#6; inf. 3#5 en todo el vano.
Estribos I/J: #3, 3 ramas @ 90, 12 uds (cubre 1040 mm); C: #3, 2 ramas @ 200.
d(#6) = 440.95, d(#5) = 442.55; Vc = 0.17·√28·300·440.95 = 119.00 kN.
Resistencias (compatibilidad, a mano en test_beam_check.py): Mn⁻ = 194.74, Mn⁺ = 107.94,
Mpr⁻ = 239.92, Mpr⁺ = 132.22 kN·m. Gravedad para capacidad wu = 20 kN/m.
`None` = el requisito no aplica en ese nivel (el check no debe existir).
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

DES, DMO, DMI = Dissipation.DES, Dissipation.DMO, Dissipation.DMI
LEVELS = (DES, DMO, DMI)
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


def beam(b=0.30, L=5.0, sup_j=None, wu=20.0):
    sup = Support(SupportKind.COLUMN, c1_mm=500, c2_mm=500)
    return BeamInput(b_m=b, h_m=0.50, materials=Materials(28.0, 420.0), spans=(BeamSpan("V1", 0.0, L, wu_kN_m=wu),),
                     supports=(sup, sup_j or sup))


def reinf(end=StirrupZone("#3", 3, 90.0, 12), center=StirrupZone("#3", 2, 200.0, 15), splices=()):
    return BeamReinforcement((SpanReinforcement(
        span_id="V1",
        top={"I": FaceBars.of("#6", 4), "C": FaceBars.of("#6", 2), "J": FaceBars.of("#6", 4)},
        bottom={z: FaceBars.of("#5", 3) for z in "ICJ"},
        top_continuous=FaceBars.of("#6", 2), bottom_continuous=FaceBars.of("#5", 3),
        stirrups={"I": end, "C": center, "J": end},
        top_zone_i_m=1.2, top_zone_j_m=1.2, bottom_zone_i_m=2.5, bottom_zone_j_m=2.5, splices=tuple(splices),
    ),))


def run(level, inp=None, r=None, d=None):
    res = BEAM_MODULE.check(inp or beam(), r or reinf(), d or demands(), DesignOptions(dissipation=level))
    return {c.id.split(":", 1)[1]: c for c in res.checks}


def assert_row(level, checks, cid, expected, clause=None):
    if expected is None:
        assert cid not in checks, f"{cid} no debe existir en {level}"
        return
    assert checks[cid].value == pytest.approx(expected, rel=REL), (level, cid)
    if clause:
        assert clause[level] in checks[cid].clause


# --------------------------------------------------------------------------- geometría


@pytest.mark.parametrize(("level", "bw", "pu"), [
    # bw = 200: DES C.21.5.1.3 bw ≥ min(0.3·500, 250) = 150 ⇒ 200/150 = 1.333; DMO C.21.3.4.1 bw ≥ 200 ⇒ 1.0;
    # DMI: sin límite. Pu ≤ Ag·f'c/10 = 0.1·200·500·28 = 280 kN (DES C.21.5.1.1, DMO C.21.3.2); Pu = 0 ⇒ ratio 0.
    (DES, 200 / 150, 0.0), (DMO, 1.0, 0.0), (DMI, None, None),
])
def test_row_geometry(level, bw, pu):
    c = run(level, inp=beam(b=0.20))
    assert_row(level, c, "BEAM-GEOM-BW", bw)
    assert_row(level, c, "BEAM-GEOM-PU", pu)
    # Ln ≥ 4d (DES): 5000/(4·442.55) = 2.825
    assert_row(level, c, "BEAM-GEOM-LN", 5000 / (4 * 442.55) if level == DES else None)


# --------------------------------------------------------------------------- cuantías


@pytest.mark.parametrize(("level", "bw", "ok"), [(DMO, 0.19, False), (DMO, 0.20, True)])
def test_row_dmo_bw_200(level, bw, ok):
    # C.21.3.4.1 (DMO): bw ≥ 200 mm ⇒ bw = 190: 190/200 = 0.95 (no cumple, requisito de mínimo sin tolerancia)
    c = run(level, inp=beam(b=bw))["BEAM-GEOM-BW"]
    assert c.value == pytest.approx(bw * 1000 / 200) and (c.value >= 1.0) == ok


@pytest.mark.parametrize("level", LEVELS)
def test_row_rho_min_and_eps_t_same_all_levels(level):
    c = run(level)
    # C.10.5.1/C.10.5.3 (todos): Mu = 141.67 ⇒ Rn = 141.67e6/(0.9·300·440.95²) = 2.6986 ⇒ ρ = 0.0068377
    #   As,req = 904.5; As,min = 0.003333·300·440.95 = 440.95; min(440.95, 4/3·904.5) = 440.95 ⇒ 1136/440.95 = 2.576
    assert_row(level, c, "BEAM-RHO-MIN-TOP-I", 1136 / 440.95)
    # C.10.3.5 (todos): εt = 0.003·(440.95 − 70.22)/70.22 = 0.01584 ⇒ /0.004 = 3.96
    assert_row(level, c, "BEAM-EPS-T-TOP-I", 0.01584 / 0.004)


@pytest.mark.parametrize("level", LEVELS)
def test_row_rho_min_low_demand(level):
    # Sin sismo (Me = 0, wg = 20): en la zona superior C el momento negativo es casi nulo (Mu⁻ ≈ 0.7 kN·m
    # por interpolación en x = 1.2 m). As,min = max(0.25√28, 1.4)/420·300·440.95 = 0.0033333·300·440.95 = 440.95 mm².
    # DES (C.21.5.2.1 "excepto C.10.5.3") y DMI (C.10.5.3): As,min,ef = min(440.95, 4/3·As,req) ≪ 440.95.
    # DMO C.21.3.4.3: ρ ≥ ec. C.10-3 arriba y abajo en cualquier sección, sin excepción ⇒ requerido 440.95,
    #   2#6 = 568 ⇒ 568/440.95 = 1.288.
    c = run(level, d=demands(Me=0.0))["BEAM-RHO-MIN-TOP-C"]
    if level == DMO:
        assert c.demand == pytest.approx(440.95, rel=REL)
        assert c.value == pytest.approx(568 / 440.95, rel=REL)
        assert "C.21.3.4.3" in c.clause
    else:
        assert c.demand < 0.1 * 440.95


@pytest.mark.parametrize(("level", "expected"), [
    (DES, 1136 / (300 * 440.95)),  # C.21.5.2.1: ρ = 0.00859 ≤ 0.025
    (DMO, 1136 / (300 * 440.95)),  # C.21.3.4.3: ídem
    (DMI, None),
])
def test_row_rho_025(level, expected):
    assert_row(level, run(level), "BEAM-RHO-025-TOP-I", expected)


@pytest.mark.parametrize(("level", "expected", "clause"), [
    (DES, 1.0, "C.21.5.2.1"),  # 2 corridas ≥ 2
    (DMO, 1.0, "C.21.3.4.3"),  # 2 corridas #6 (≥ Nº 4) ≥ 2
    (DMI, None, None),  # DMI: solo C.1–C.20 (sin requisito de barras continuas)
])
def test_row_continuous_bars(level, expected, clause):
    c = run(level)
    assert_row(level, c, "BEAM-CONT-2B-TOP", expected)
    if clause:
        assert clause in c["BEAM-CONT-2B-TOP"].clause


@pytest.mark.parametrize(("level", "expected"), [(DES, 1.0), (DMO, 0.0), (DMI, None)])
def test_row_continuous_bar_size(level, expected):
    # Corridas superiores 2#3 (db = 9.5 mm). DES C.21.5.2.1: solo exige 2 barras ⇒ 2/2 = 1.0.
    # DMO C.21.3.4.3: las barras continuas deben ser ≥ Nº 4 (12 mm) ⇒ cuentan 0 de 2 ⇒ 0.0
    r = reinf()
    s = r.spans[0]
    from dataclasses import replace
    top = dict(s.top)
    top["C"] = FaceBars((("#6", 2), ("#3", 2)))
    r = BeamReinforcement((replace(s, top_continuous=FaceBars.of("#3", 2), top=top),))
    assert_row(level, run(level, r=r), "BEAM-CONT-2B-TOP", expected)


# --------------------------------------------------------------------------- relaciones de momento


@pytest.mark.parametrize(("level", "face", "any_top"), [
    # Cara: DES Mn⁺ ≥ ½Mn⁻: 107.94/97.37 = 1.1085 (C.21.5.2.2); DMO ≥ ⅓: 107.94/64.91 = 1.663 (C.21.3.4.4)
    # Cualquier sección (sup.): Mn(2#6, 3#5 comp. bajo el bloque): 6069c² + (597·600 − 568·420)c − 600·597·57.45 = 0
    #   ⇒ c = 49.20, a = 41.82 < d' ⇒ Mn = 102.40 kN·m. DES ≥ ¼·194.74 = 48.69 ⇒ 2.103; DMO ≥ ⅕·194.74 = 38.95 ⇒ 2.629
    (DES, 107.94 / (194.74 / 2), 102.40 / (194.74 / 4)),
    (DMO, 107.94 / (194.74 / 3), 102.40 / (194.74 / 5)),
    (DMI, None, None),
])
def test_row_moment_ratios(level, face, any_top):
    c = run(level)
    assert_row(level, c, "BEAM-MN-FACE-I", face)
    assert_row(level, c, "BEAM-MN-ANY-TOP", any_top)


# --------------------------------------------------------------------------- cortante


@pytest.mark.parametrize(("level", "vu_cap", "phivn_an"), [
    # DES (C.21.5.4.1): Ve = (Mpr⁻ + Mpr⁺)/Ln + Vg = (239.92 + 132.22)/5 + 50 = 124.43 kN; Vc = 0 (C.21.5.4.2)
    #   φVn = 0.75·(0 + 438.30) = 328.73 kN  (Vs = 3·71·420·440.95/90 = 438.30)
    (DES, 124.43, 328.73),
    # DMO (C.21.3.3a): Ve = (194.74 + 107.94)/5 + 50 = 110.54 kN; Vc íntegro ⇒ φVn = 0.75·(119.00 + 438.30) = 417.98
    (DMO, 110.54, 417.98),
    # DMI: sin diseño por capacidad (C.11 con cortante de análisis), Vc íntegro ⇒ 417.98
    (DMI, None, 417.98),
])
def test_row_capacity_shear_and_vc(level, vu_cap, phivn_an):
    c = run(level)
    if vu_cap is None:
        assert "BEAM-SHR-CAP-I" not in c
    else:
        assert c["BEAM-SHR-CAP-I"].demand == pytest.approx(vu_cap, rel=REL)
    assert c["BEAM-SHR-I"].capacity == pytest.approx(phivn_an, rel=REL)


def test_row_dmo_option_b():
    # C.21.3.3(b) solo en DMO: Vg + 2·VE = 50 + 2·20 = 90 < (a) 110.54 ⇒ 90 kN
    inp = BeamInput(b_m=0.3, h_m=0.5, materials=Materials(28.0),
                    spans=(BeamSpan("V1", 0.0, 5.0, wu_kN_m=20.0, ve_E_kN=20.0),),
                    supports=(Support(SupportKind.COLUMN, 500, 500), Support(SupportKind.COLUMN, 500, 500)))
    assert run(DMO, inp=inp)["BEAM-SHR-CAP-I"].demand == pytest.approx(90.0, rel=REL)
    # DES no la usa (Mpr): sigue 124.43
    assert run(DES, inp=inp)["BEAM-SHR-CAP-I"].demand == pytest.approx(124.43, rel=REL)


@pytest.mark.parametrize(("level", "phi", "phivn"), [
    # Luz corta Ln = 1.5 m, estribos I: #3 2 ramas @ 300 ⇒ Vs = 142·420·440.95/300 = 87.66 kN.
    # Cortante asociado a Mn: (194.74 + 107.94)/1.5 + 20·0.75 = 216.79 kN.
    # DMO: Vn = 119.00 + 87.66 = 206.66 < 216.79 ⇒ φ = 0.60 (C.9.3.4a) ⇒ φVn = 124.0 kN
    (DMO, 0.60, 0.60 * 206.66),
    # DES: además Vc = 0 (Ve = (239.92 + 132.22)/1.5 = 248.1 ≥ ½Vu) ⇒ Vn = 87.66 < 216.79 ⇒ φVn = 0.60·87.66 = 52.6
    (DES, 0.60, 0.60 * 87.66),
    # DMI: φ = 0.75 siempre (C.9.3.2.3) ⇒ 0.75·206.66 = 155.0 kN
    (DMI, 0.75, 0.75 * 206.66),
])
def test_row_phi_060(level, phi, phivn):
    L = 1.5
    weak = StirrupZone("#3", 2, 300.0, 3)  # cubre 650 mm < Ln/2
    c = run(level, inp=beam(L=L), r=reinf(end=weak, center=StirrupZone("#3", 2, 100.0, 1)), d=demands(L=L))
    shr = c["BEAM-SHR-I"]
    assert shr.capacity == pytest.approx(phivn, rel=REL)
    assert ("C.9.3.4(a)" in shr.clause) == (phi == 0.60)


# --------------------------------------------------------------------------- confinamiento y estribos


@pytest.mark.parametrize(("level", "smax_i", "lo", "first"), [
    # DES C.21.5.3.2 (NSR-10, igual que DMO): s₀ = min(110.24, 8·15.9 = 127.2, 24·9.5 = 228, 300) = 110.24 ⇒ 1.225
    (DES, 110.2375 / 90, 1040 / 1000, 1.0),
    # DMO C.21.3.4.6: s₀ = min(110.24, 8·15.9 = 127.2, 24·9.5 = 228, 300) = 110.24 ⇒ 1.225
    (DMO, 110.2375 / 90, 1040 / 1000, 1.0),
    # DMI C.11.4.5.1: s ≤ min(d/2, 600) = 220.48 ⇒ 2.450; sin Lo ni primer estribo normativos
    (DMI, 220.475 / 90, None, None),
])
def test_row_confinement(level, smax_i, lo, first):
    c = run(level)
    assert_row(level, c, "BEAM-S-MAX-I", smax_i)
    assert_row(level, c, "BEAM-LO-I", lo)
    assert_row(level, c, "BEAM-FIRST-HOOP-I", first)


@pytest.mark.parametrize(("level", "clause"), [(DES, "C.21.5.3.4"), (DMO, "C.21.3.4.8"), (DMI, "C.11.4.5.1")])
def test_row_spacing_outside_confined_zone(level, clause):
    # Zona C (todos): s ≤ d/2 = 440.95/2 = 220.48 ⇒ 220.48/200 = 1.102; cambia la cláusula
    c = run(level)
    assert c["BEAM-S-MAX-C"].value == pytest.approx(220.475 / 200, rel=1e-3)
    assert clause in c["BEAM-S-MAX-C"].clause


@pytest.mark.parametrize(("level", "expected"), [(DES, 1.0), (DMO, 1.0), (DMI, None)])
def test_row_bar_bracing_legs(level, expected):
    # C.7.10.5.3 donde hay estribos cerrados de confinamiento: DES C.21.5.3.3, DMO C.21.3.4.7 (NSR-10).
    # 4#6 con s libre 41.5 ≤ 150 ⇒ ceil(3/2) + 1 = 3 ramas; hay 3 ⇒ 1.0
    assert_row(level, run(level), "BEAM-LEGS-I", expected)


@pytest.mark.parametrize(("level", "expected"), [(DES, 2.84), (DMO, 2.84), (DMI, None)])
def test_row_av_min(level, expected):
    # Demanda baja (Me = 0, wu = 10): Vu zona C = 10·(2.5 − 1.04) = 14.6 kN < ½φVc = 0.5·0.75·119.0 = 44.6
    # DES/DMO: estribos mínimos en toda la luz ⇒ Av,min = 0.35·300·200/420 = 50.0 mm² ⇒ 142/50 = 2.84
    # DMI: C.11.4.6.1 no exige Av,min con Vu ≤ ½φVc ⇒ sin check
    assert_row(level, run(level, d=demands(wu=10.0, wg=5.0, Me=0.0)), "BEAM-AV-MIN-C", expected)


# --------------------------------------------------------------------------- anclaje, nudos, traslapos


@pytest.mark.parametrize(("level", "ldh"), [
    (DES, 280.74),  # C.21.7.5.1: ldh = fy·db/(5.4√f'c) = 420·19.1/(5.4·5.2915) = 280.7 mm
    (DMO, 363.84),  # C.12.5: ldh = 0.24·fy/√f'c·db = 0.24·420/5.2915·19.1 = 363.8 mm
    (DMI, 363.84),
])
def test_row_hooks(level, ldh):
    # disponible = c1 − 50 = 450 mm
    assert run(level)["BEAM-ANCH-TOP-I"].value == pytest.approx(450 / ldh, rel=REL)


@pytest.mark.parametrize(("level", "expected"), [(DES, 500 / 382.0), (DMO, None), (DMI, None)])
def test_row_joint_20db(level, expected):
    # C.21.7.2.3 (DES): barras que atraviesan el nudo interior: c1 = 500 ≥ 20·19.1 = 382 mm ⇒ 1.309
    inp = beam(sup_j=Support(SupportKind.COLUMN, c1_mm=500, c2_mm=500, beam_continues=True))
    assert_row(level, run(level, inp=inp), "BEAM-JOINT-20DB-J", expected)


@pytest.mark.parametrize(("level", "loc", "stirr"), [
    # Traslapo inferior #5 desde x = 0.5 m, 0.80 m. Clase B (todos): 1.3·601 = 781 mm ⇒ 800/781.25 = 1.024
    # DES C.21.5.2.3: a 500 mm de la cara < 2h = 1000 ⇒ 0.5; estribos ≤ min(d/4, 100) = 100 vs 200 en C ⇒ 0.5
    # DMO C.21.3.4.5: solo prohíbe traslapos dentro de los nudos ⇒ penetración en el nudo = 0 mm (cumple)
    (DES, 0.5, 0.5), (DMO, 0.0, None), (DMI, None, None),
])
def test_row_laps(level, loc, stirr):
    c = run(level, r=reinf(splices=[Splice("bottom", 0.5, 0.80, "#5")]))
    assert c["BEAM-LAP-LEN-0"].value == pytest.approx(800 / 781.25, rel=REL)
    assert_row(level, c, "BEAM-LAP-LOC-0", loc)
    assert_row(level, c, "BEAM-LAP-STIRRUPS-0", stirr)


# --------------------------------------------------------------------------- design() + check() por nivel


ONLY6 = {"beam_long_bars": ("#6",)}


def design_demands():
    # Mismas del test de diseño: wu = 40, wg = 30, Me = 150; gravedad para capacidad wu = 30
    return demands(wg=30.0, Me=150.0)


@pytest.mark.parametrize(("level", "legs", "s_i"), [
    # DES: Ve = (295.53 + 183.18)/5 + 75 = 170.74, Vc = 0 ⇒ s,req = 173; s₀ = min(110.24, 152.8, 228, 300) ⇒ 110;
    #      3 ramas por soporte lateral (5#6, s libre 26.4 mm)
    (DES, 3, 110.0),
    # DMO: Ve = (239.94 + 148.83)/5 + 75 = 152.75, Vc = 119 ⇒ s,req = 310; s₀ = min(110.24, 152.8, 228, 300) ⇒ 110;
    #      3 ramas por soporte lateral (C.21.3.4.7)
    (DMO, 3, 110.0),
    # DMI: Vu (análisis, a d) = 30·(2.5 − 0.441) + 60 = 121.78 ⇒ Vs,req = 121.78/0.75 − 119.0 = 43.4 kN
    #      ⇒ s,req = 142·420·440.95/43 400 = 606 > d/2 = 220.48 ⇒ 220; 2 ramas
    (DMI, 2, 220.0),
])
def test_design_and_check_per_level(level, legs, s_i):
    opts = DesignOptions(dissipation=level, company=ONLY6)
    inp = beam(wu=30.0)
    res = BEAM_MODULE.design(inp, design_demands(), opts)
    assert res.status == "ok", [c.id for c in res.checks if not c.passes]
    s = res.reinforcement.reinforcement.spans[0]
    assert (s.stirrups["I"].legs, s.stirrups["I"].s_mm) == (legs, s_i)
    again = BEAM_MODULE.check(inp, res.reinforcement, design_demands(), opts)
    assert again.status == "ok"
    det = res.reinforcement.detailing[0]
    assert (det.Lo_mm is None) == (level == DMI)


def test_design_levels_are_ordered():
    """Mismo vano en los tres niveles: s(DES) ≤ s(DMO) ≤ s(DMI) en la zona I y Av/s(DES) ≥ Av/s(DMO) ≥ Av/s(DMI)."""
    z = {}
    for level in LEVELS:
        res = BEAM_MODULE.design(beam(wu=30.0), design_demands(), DesignOptions(dissipation=level, company=ONLY6))
        z[level] = res.reinforcement.reinforcement.spans[0].stirrups["I"]
    assert z[DES].s_mm <= z[DMO].s_mm <= z[DMI].s_mm
    ratio = {k: v.Av_mm2 / v.s_mm for k, v in z.items()}
    assert ratio[DES] >= ratio[DMO] >= ratio[DMI]


def test_design_dmo_continuous_bars_size_and_rho_min():
    """DMO C.21.3.4.3 en design(): barras corridas ≥ Nº 4 y As corrido ≥ As,min (ec. C.10-3) en toda sección.

    Con catálogo #3–#6 y demanda baja (wu = 10, sin sismo) el óptimo DES/DMI podría usar 2#3 corridas;
    en DMO las corridas deben ser ≥ 12 mm y As,corrido ≥ 0.0033333·300·d ≈ 441–445 mm² (d ≈ 441–445 mm).
    """
    opts = DesignOptions(dissipation=DMO, company={"beam_long_bars": ("#3", "#4", "#5", "#6")})
    d = demands(wu=10.0, wg=5.0, Me=0.0)
    res = BEAM_MODULE.design(beam(wu=5.0), d, opts)
    assert res.status == "ok", [c.id for c in res.checks if not c.passes]
    s = res.reinforcement.reinforcement.spans[0]
    for fb in (s.top_continuous, s.bottom_continuous):
        assert fb.n >= 2 and fb.db_min_mm >= 12.0
        assert fb.area_mm2 >= 0.0033333 * 300 * 440.0
    # check() de lo diseñado: todos los ρmin de DMO (toda sección) cumplen
    assert all(c.passes for c in res.checks if "RHO-MIN" in c.id)
