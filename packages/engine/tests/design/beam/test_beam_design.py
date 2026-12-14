"""engine.design.beam — design() de extremo a extremo. Cálculos a mano NSR-10 en los comentarios.

Viga: b = 300, h = 500 mm, f'c = 28, fy = 420 MPa, rec. libre 40 mm, estribos #3 (borde 49.5 mm),
Ln = 5.0 m entre columnas 500×500. Para que la selección sea verificable a mano el catálogo
longitudinal se restringe a #6 (company["beam_long_bars"]); el catálogo completo se prueba aparte.
Demandas: "1.2D+1.6L" (wu = 40 kN/m, empotrada) y "1.2D+1.0L±E" (wg = 30 kN/m + Me = 150 kN·m
antisimétrico). Gravedad para capacidad: wu = 30 kN/m ⇒ Vg(cara) = 75 kN.
"""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, ElementType, get
from engine.design.beam import (
    BEAM_MODULE,
    BeamDesign,
    BeamInput,
    BeamSpan,
    Support,
    SupportKind,
)
from engine.design.common import Materials

M28 = Materials(28.0, 420.0)
ONLY6 = {"beam_long_bars": ("#6",)}


def demands(L=5.0, wu=40.0, wg=30.0, Me=150.0, n=21, x0=0.0):
    out = []
    for k in range(n):
        x = L * k / (n - 1)
        out.append(Demand("1.2D+1.6L", x0 + x, M3=-wu * L**2 / 12 + wu * x * (L - x) / 2, V2=wu * (L / 2 - x)))
        for s, nm in ((1, "+E"), (-1, "-E")):
            m = -wg * L**2 / 12 + wg * x * (L - x) / 2 + s * Me * (1 - 2 * x / L)
            out.append(Demand("1.2D+1.0L" + nm, x0 + x, M3=m, V2=wg * (L / 2 - x) + s * 2 * Me / L, seismic=True))
    return out


def beam(b=0.30, h=0.50, wu=30.0):
    sup = Support(SupportKind.COLUMN, c1_mm=500, c2_mm=500)
    return BeamInput(b_m=b, h_m=h, materials=M28, spans=(BeamSpan("V1", 0.0, 5.0, wu_kN_m=wu),), supports=(sup, sup))


def span0(res):
    assert isinstance(res.reinforcement, BeamDesign)
    return res.reinforcement.reinforcement.spans[0]


def test_registered_in_registry():
    assert get(ElementType.BEAM) is BEAM_MODULE
    assert BEAM_MODULE.code == "NSR-10" and BEAM_MODULE.version


def test_des_design_end_to_end():
    res = BEAM_MODULE.design(beam(), DemandSet(tuple(demands())), DesignOptions(dissipation=Dissipation.DES, company=ONLY6))
    assert res.status == "ok", [c.id for c in res.checks if not c.passes]
    s = span0(res)
    # Flexión negativa en la cara: Mu⁻ = 30·25/12 + 150 = 212.5 kN·m; con una capa de #6, d = 440.95:
    #   Rn = 212.5e6/(0.9·300·440.95²) = 4.0478 MPa; ρ = 0.85·28/420·(1 − √(1 − 2·4.0478/23.8)) = 0.010636
    #   As = 1406.9 mm² ⇒ 5#6 = 1420 (4#6 = 1136 no alcanza); 5#6 caben en una capa (n,máx = 5)
    assert s.top["I"].label() == "5#6" and s.top["J"].label() == "5#6"
    # C.21.5.2.2: Mn⁺ ≥ ½Mn⁻. Mn⁻(5#6) = 1420·420·(440.95 − 83.53/2)/1e6 = 238.07 kN·m (Whitney)
    #   ⇒ Mn⁺ ≥ 119.04 ⇒ Rn = 119.04e6/(300·440.95²) = 2.0408 ⇒ ρ = 0.005087 ⇒ As = 673 mm² ⇒ 3#6 = 852
    assert s.bottom["I"].label() == "3#6" and s.bottom["J"].label() == "3#6"
    # C.21.5.2.1: al menos 2 barras corridas arriba y abajo
    assert s.top_continuous.n >= 2 and s.bottom_continuous.n >= 2

    # Estribos zona I (DES):
    #   Mpr⁻ (5#6 tracción, 3#6 compresión a d' = 59.05, 1.25fy = 525): c = 94.55, a = 80.37 ⇒ Mpr⁻ = 295.53 kN·m
    #   Mpr⁺ (3#6 tracción; 5#6 bajo el bloque: a = 54.08 < 59.05): c = 63.62 ⇒ Mpr⁺ = 183.18 kN·m
    #   Ve = (295.53 + 183.18)/5 = 95.74 kN; Vu = 95.74 + 75 = 170.74 kN; Ve ≥ ½Vu = 85.37 y Pu = 0 ⇒ Vc = 0
    #   Vs,req = 170.74/0.75 = 227.66 kN ⇒ s = 3·71·420·440.95/227 660 = 173 mm (3 ramas)
    #   Ramas (C.7.10.5.3): 5#6 con s libre 26.4 mm ⇒ ceil(4/2) + 1 = 3
    #   s₀ = min(d/4, 8db, 24dbe, 300) = min(110.24, 8·19.1 = 152.8, 228, 300) = 110.24 (C.21.5.3.2) ⇒ s = 110 (múltiplo de 10 hacia abajo)
    #   n₀ = ceil((1000 − 50)/110) + 1 = 10 ⇒ cubre 50 + 9·110 = 1040 ≥ 2h = 1000
    zi = s.stirrups["I"]
    assert (zi.bar, zi.legs, zi.s_mm, zi.count) == ("#3", 3, 110.0, 10)
    assert zi.covered_mm >= 1000.0
    vc_trace = [t for t in res.trace if t.title.endswith("Vc en zona confinada I")]
    assert vc_trace and vc_trace[0].result == "Vc = 0.0 kN"
    # Zona central: s ≤ d/2 = 220.5 ⇒ 220 mm (Vs,req pequeño) — C.21.5.3.4
    assert s.stirrups["C"].s_mm <= 220.0

    # Detallado: Lo = 2h = 1000 mm; bastón superior ≥ ld(#6, ψt = 1.3) = 1.3·420/(2.1·√28)·19.1 = 938 mm
    det = res.reinforcement.detailing[0]
    assert det.Lo_mm == 1000.0
    assert det.ld_top_mm == pytest.approx(938.5, rel=0.01)
    assert s.top_bar_length_i_m is not None and s.top_bar_length_i_m * 1000 >= 938.5
    # Traslapo superior fuera de 2h y de los bastones, clase B = 1.3·938.5 = 1220 mm; estribos s ≤ min(d/4, 100) = 100
    top_spl = [z for z in det.splice_zones if z.face == "top"]
    assert top_spl and top_spl[0].x_from_m >= 1.0 and top_spl[0].lap_mm == pytest.approx(1220.0, rel=0.01)
    assert top_spl[0].stirrup_s_max_mm == pytest.approx(100.0)
    # Mnb expuestos para el módulo de nudos
    assert {e.end for e in res.reinforcement.end_moments} == {"I", "J"}


def test_design_then_check_roundtrip():
    opts = DesignOptions(dissipation=Dissipation.DES, company=ONLY6)
    d = DemandSet(tuple(demands()))
    res = BEAM_MODULE.design(beam(), d, opts)
    again = BEAM_MODULE.check(beam(), res.reinforcement, d, opts)
    assert again.status == res.status
    assert [c.value for c in again.checks] == [c.value for c in res.checks]


def test_dmo_design_stirrups_and_ratio():
    res = BEAM_MODULE.design(beam(), DemandSet(tuple(demands())), DesignOptions(dissipation=Dissipation.DMO, company=ONLY6))
    assert res.status == "ok", [c.id for c in res.checks if not c.passes]
    s = span0(res)
    zi = s.stirrups["I"]
    # C.21.3.4.6: s₀ = min(d/4, 8db, 24dbe, 300) = min(110.24, 152.8, 228, 300) ⇒ 110 mm
    # C.21.3.4.7 + C.7.10.5.3: 5#6 arriba (s libre 26.4 mm) ⇒ esquinas + alternas = 3 ramas
    # Ve (C.21.3.3a, fy): Mn⁻ = 239.94, Mn⁺ = 148.83 ⇒ (239.94 + 148.83)/5 + 75 = 152.75 kN; Vc íntegro = 119.0
    #   Vs,req = 152.75/0.75 − 119.0 = 84.67 kN ⇒ s = 142·420·440.95/84 670 = 310 mm > s₀ ⇒ gobierna s₀
    assert (zi.legs, zi.s_mm, zi.count) == (3, 110.0, 10)
    cap = [c for c in res.checks if c.id.endswith("BEAM-SHR-CAP-I")][0]
    assert cap.demand == pytest.approx(152.75, rel=0.01)
    # C.21.3.4.4: Mn⁺ ≥ Mn⁻/3 — la cara inferior cumple
    assert all(c.passes for c in res.checks if "MN-FACE" in c.id)
    # C.21.3.4.3 (ρ ≤ 0.025) y C.21.3.4.7 (soporte lateral) existen y cumplen en DMO
    assert any("RHO-025" in c.id for c in res.checks) and any("LEGS" in c.id for c in res.checks)


def test_full_catalog_picks_feasible_minimum():
    res = BEAM_MODULE.design(beam(), DemandSet(tuple(demands())), DesignOptions(dissipation=Dissipation.DES))
    assert res.status == "ok"
    s = span0(res)
    # Con todo el catálogo la cara superior I debe tener As ≥ 1406.9 mm² (cálculo de arriba)
    assert s.top["I"].area_mm2 >= 1406.9


def test_section_too_small_fails():
    # b = 250, h = 300: Mu⁻ = 212.5 kN·m. Con #8 en dos capas (d ≈ 300 − 49.5 − 25.4 − 12.5 ≈ 212):
    # Rn = 212.5e6/(0.9·250·212²) = 21.0 MPa > 0.425f'c... la sección no alcanza (√ negativa en Whitney)
    sup = Support(SupportKind.COLUMN, c1_mm=400, c2_mm=400)
    inp = BeamInput(b_m=0.25, h_m=0.30, materials=M28, spans=(BeamSpan("V1", 0.0, 5.0, wu_kN_m=30.0),), supports=(sup, sup))
    res = BEAM_MODULE.design(inp, DemandSet(tuple(demands())), DesignOptions(dissipation=Dissipation.DES))
    assert res.status == "fail"
    assert any("insuficiente" in w for w in res.warnings)
    assert any(not c.passes and "BEAM-FLX-NEG" in c.id for c in res.checks)


def test_two_spans_share_support_bars():
    sup = Support(SupportKind.COLUMN, c1_mm=500, c2_mm=500)
    # Dos vanos de 5 m, caras a 0–5 y 5.5–10.5 (columna interior de 500 mm)
    d = demands() + demands(x0=5.5)
    inp = BeamInput(b_m=0.3, h_m=0.5, materials=M28,
                    spans=(BeamSpan("V1", 0.0, 5.0, wu_kN_m=30.0), BeamSpan("V2", 5.5, 10.5, wu_kN_m=30.0)),
                    supports=(sup, sup, sup))
    res = BEAM_MODULE.design(inp, DemandSet(tuple(d)), DesignOptions(dissipation=Dissipation.DES, company=ONLY6))
    assert res.status == "ok", [c.id for c in res.checks if not c.passes]
    s1, s2 = res.reinforcement.reinforcement.spans
    # Las barras que cruzan el nudo interior son las mismas a ambos lados
    assert s1.top["J"] == s2.top["I"] and s1.bottom["J"] == s2.bottom["I"]
    ids = {c.id for c in res.checks}
    # C.21.7.2.3 en el nudo interior: c1 = 500 ≥ 20·19.1 = 382 mm; anclaje con gancho solo en los extremos
    assert "V1:BEAM-JOINT-20DB-J" in ids and "V2:BEAM-JOINT-20DB-I" in ids
    assert "V1:BEAM-ANCH-TOP-I" in ids and "V2:BEAM-ANCH-TOP-J" in ids
    assert "V1:BEAM-ANCH-TOP-J" not in ids


def test_dmi_has_no_capacity_or_c21_checks():
    res = BEAM_MODULE.design(beam(), DemandSet(tuple(demands())), DesignOptions(dissipation=Dissipation.DMI, company=ONLY6))
    ids = " ".join(c.id for c in res.checks)
    assert "SHR-CAP" not in ids and "MN-FACE" not in ids and "BEAM-LO" not in ids
    assert res.status == "ok"
