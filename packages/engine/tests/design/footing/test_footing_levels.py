"""Zapatas — matriz de requisitos por nivel de disipación (06_cimentaciones.md §3.1.1).

Una prueba por nivel en cada fila que varía (N1–N5) con valores a mano, y design()/check()
parametrizados en DES/DMO/DMI sobre la misma zapata mostrando diferencias e igualdades.
Datos comunes: f'c = 21 MPa (√21 = 4.5826), fy = 420, columna 0.40×0.40 con 8#8 (As = 4080 mm²).
"""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.footing import (
    Column,
    ColumnTies,
    DirectionBars,
    Dowels,
    FootingGeometry,
    FootingInput,
    FootingReinforcement,
    PlanConstraints,
    SoilParams,
)

M21 = Materials(21, 420)
COL = Column(0.4, bar="#8", n_bars=8, clear_height_m=3.0)
LEVELS = (Dissipation.DES, Dissipation.DMO, Dissipation.DMI)
REL = 1e-3


def opts(lv):
    return DesignOptions(dissipation=lv)


def ids(res):
    return {c.id: c for c in res.checks}


def inp(geometry=FootingGeometry(2.0, 2.0, 0.5), Df=1.5, q=300.0, fac=("U",)):
    return FootingInput(column=COL, materials=M21, soil=SoilParams(q, 18.0), Df_m=Df,
                        service_combos=("S",), factored_combos=fac, geometry=geometry)


def reinf(dowels=Dowels("#8", 8, 2600.0), top=None, ties=None):
    return FootingReinforcement(DirectionBars("#5", 14), DirectionBars("#5", 14), "x", dowels,
                                top_x=top, top_y=top, col_ties=ties)


DS = DemandSet((Demand("S", P=600.0), Demand("U", P=800.0)))


def run(lv, i=None, r=None, ds=DS):
    return get("footing").check(i or inp(), r or reinf(), ds, opts(lv))


# ----------------------------------------------------------------- N1 anclaje de las barras de la columna
# Disponible = h − 75 − 2·15.9 = 500 − 106.8 = 393.2 mm
# ldh(#8) = 0.24·420/√21·25.4·0.7 = 391.1 mm (C.12.5, rec. lateral ≥ 65 mm)


def test_n1_des_barras_de_columna_a_traccion_con_gancho():
    c = ids(run(Dissipation.DES))["FTG-COL-LDH"]
    assert c.demand == pytest.approx(391.1, rel=REL)
    assert c.capacity == pytest.approx(393.2, rel=REL)
    assert "C.21.12.2.2" in c.clause and c.passes


def test_n1_dmo_igual_que_des_criterio_conservador():
    c = ids(run(Dissipation.DMO))["FTG-COL-LDH"]
    assert c.demand == pytest.approx(391.1, rel=REL)
    # C.21.12 rige solo DES (C.21.12.1.1): en DMO es criterio de empresa, rotulado como tal
    assert "[EMPRESA]" in c.clause and "solo DES" in c.clause


def test_n1_dmi_solo_compresion_recta():
    # ldc(#8) = max(0.24·420/√21, 0.043·420)·25.4 = 21.996·25.4 = 558.7 mm
    # × As,req/As,prov = 800/4080 ⇒ 109.5 → mínimo 200 mm (C.12.3.2)
    res = ids(run(Dissipation.DMI))
    assert "FTG-COL-LDH" not in res
    assert res["FTG-DOWEL-LD"].demand == pytest.approx(200.0)


# ----------------------------------------------------------------- N2 área de dovelas
# 0.005·Ag = 0.005·160000 = 800 mm²; columna 8#8 = 4080 mm²; con 4#8 (2040 mm²)


@pytest.mark.parametrize(("lv", "req", "passes"), [
    (Dissipation.DES, 4080.0, False),  # C.21.12.2.1: continúan todas las barras de la columna
    (Dissipation.DMO, 4080.0, False),  # ídem, [EMPRESA] criterio conservador (C.21.12 solo DES)
    (Dissipation.DMI, 800.0, True),    # C.15.8.2.1
])
def test_n2_area_de_dovelas_por_nivel(lv, req, passes):
    c = ids(run(lv, r=reinf(Dowels("#8", 4))))["FTG-DOWEL"]
    assert c.demand == pytest.approx(req)
    assert c.passes is passes


# ----------------------------------------------------------------- N3 empalme dovela–columna
# ld(#8) simplificado favorable = 420/(1.7·√21)·25.4 = 1369.4 mm ⇒ clase B 1.3·ld = 1780.2 mm
# compresión C.12.16.1: 0.071·420·25.4 = 757.4 mm


def test_n3_des_sin_empalme_en_la_base():
    lv = run(Dissipation.DES).reinforcement.level
    assert "mitad central" in lv.dowel_splice
    assert lv.dowel_splice_length_mm == pytest.approx(1780.2, rel=REL)


def test_n3_dmo_sin_empalme_en_la_base():
    # C.21.3.5.3 (columnas DMO): traslapos solo en la mitad central, a tracción ⇒ igual que DES
    lv = run(Dissipation.DMO).reinforcement.level
    assert "mitad central" in lv.dowel_splice and "C.21.3.5.3" in lv.dowel_splice
    assert lv.dowel_splice_length_mm == pytest.approx(1780.2, rel=REL)


def test_n3_dmi_traslapo_a_compresion():
    lv = run(Dissipation.DMI).reinforcement.level
    assert "compresión" in lv.dowel_splice
    assert lv.dowel_splice_length_mm == pytest.approx(757.4, rel=REL)


# ----------------------------------------------------------------- N4 confinamiento dentro de la zapata
# Columna en el borde −x (col_x = −0.8): distancia al borde = 0 < h/2 = 250 mm
# DES: estribos dentro de la zapata en min(h, ld) = min(500, 1369.4) = 500 mm (C.21.12.2.3)

EDGE = FootingGeometry(2.0, 2.0, 0.5, -0.8, 0.0)


@pytest.mark.parametrize(("lv", "required", "depth"), [
    (Dissipation.DES, True, 500.0),
    (Dissipation.DMO, False, None),
    (Dissipation.DMI, False, None),
])
def test_n4_confinamiento_columna_de_borde(lv, required, depth):
    res = run(lv, i=inp(EDGE, q=600.0))
    d = res.reinforcement.level
    assert d.confinement_required is required
    assert d.confinement_depth_mm == (pytest.approx(depth) if depth else None)
    assert any("C.21.12.2.3" in w for w in res.warnings) is required


def test_n4_des_columna_interior_no_requiere_confinamiento():
    # distancia al borde 0.8 m ≥ h/2
    assert run(Dissipation.DES).reinforcement.level.confinement_required is False


# ----------------------------------------------------------------- N5 levantamiento
# U2: Pu = −100 kN. W = 48 + 3.84 + 69.12 = 120.96 kN (Df = 1.5) ⇒ 0.9·W = 108.86 ≥ 100 (C/D 1.089)
# Mu⁻ = (T/A)·L·l²/2 = (100/4)·2·0.8²/2 = 16.0 kN·m por dirección
# DES: As,sup ≥ 0.0018·2000·500 = 1800 mm² (C.21.12.2.4); parrilla 8#4 = 1032 mm²

UPL = DemandSet((Demand("S", P=600.0), Demand("U", P=800.0), Demand("U2", P=-100.0, seismic=True)))
TOP = DirectionBars("#4", 8)


@pytest.mark.parametrize("lv", LEVELS)
def test_n5_levantamiento_comun(lv):
    res = ids(run(lv, i=inp(fac=("U", "U2")), r=reinf(top=TOP), ds=UPL))
    assert res["FTG-UPLIFT"].value == pytest.approx(108.864 / 100, rel=REL)
    assert res["FTG-FLEX-TOP-X"].demand == pytest.approx(16.0, rel=REL)
    assert res["FTG-FLEX-TOP-X"].passes


@pytest.mark.parametrize(("lv", "has_min", "status"), [
    (Dissipation.DES, True, "fail"),  # 1032 < 1800
    (Dissipation.DMO, False, "warn"),
    (Dissipation.DMI, False, "warn"),
])
def test_n5_minimo_superior_solo_des(lv, has_min, status):
    res = run(lv, i=inp(fac=("U", "U2")), r=reinf(top=TOP), ds=UPL)
    c = ids(res)
    assert ("FTG-ASMIN-TOP-X" in c) is has_min
    if has_min:
        assert c["FTG-ASMIN-TOP-X"].demand == pytest.approx(1800.0)
        assert not c["FTG-ASMIN-TOP-X"].passes
    assert res.status == status


def test_n5_dmi_dovelas_a_traccion_por_levantamiento():
    c = ids(run(Dissipation.DMI, i=inp(fac=("U", "U2")), r=reinf(top=TOP), ds=UPL))["FTG-DOWEL-LDH"]
    assert c.demand == pytest.approx(391.1, rel=REL)


def test_n5_sin_parrilla_superior_no_cumple_en_ningun_nivel():
    for lv in LEVELS:
        c = ids(run(lv, i=inp(fac=("U", "U2")), ds=UPL))["FTG-FLEX-TOP-X"]
        assert not c.passes


# ----------------------------------------------------------------- N9 vigas de amarre (reportado)


@pytest.mark.parametrize(("lv", "text"), [
    (Dissipation.DES, "C.21.12.3"), (Dissipation.DMO, "C.15.13"), (Dissipation.DMI, "amenaza baja"),
])
def test_n9_viga_de_amarre_reportada(lv, text):
    # T = 0.25·Aa·Pu = 0.25·0.25·800 = 50 kN (C.15.13.1(a) → A.3.6.4.2, en los tres niveles: el numeral
    # no distingue zona de amenaza, así que DMI/amenaza baja también las requiere)
    i = FootingInput(**{**inp().__dict__, "Aa": 0.25})
    d = run(lv, i=i).reinforcement.level
    assert text in d.tie_beam
    assert "A.3.6.4.2" in d.tie_beam and "pendiente" not in d.tie_beam
    assert d.tie_force_kN == pytest.approx(50.0)


# ----------------------------------------------------------------- de punta a punta


@pytest.mark.parametrize("lv", LEVELS)
def test_check_misma_zapata_iguales_donde_la_norma_no_distingue(lv):
    base = ids(run(Dissipation.DMI))
    res = ids(run(lv))
    for cid in ("FTG-BRG", "FTG-CONTACT", "FTG-PUNCH", "FTG-V1-X", "FTG-V1-Y", "FTG-FLEX-X",
                "FTG-ASMIN-X", "FTG-SMAX-X", "FTG-LD-X", "FTG-DMIN", "FTG-BEAR"):  # N6, N8, N10, N11
        assert res[cid].value == pytest.approx(base[cid].value), cid
        assert res[cid].limit == base[cid].limit, cid
    # Difieren: N2 (dovelas) y N1 (anclaje a tracción)
    assert res["FTG-DOWEL"].demand == pytest.approx(800.0 if lv == Dissipation.DMI else 4080.0)
    assert ("FTG-COL-LDH" in res) is (lv != Dissipation.DMI)


@pytest.mark.parametrize(("lv", "h", "dowels"), [
    # DES/DMO: ldh(#8) = 391.1 ⇒ h − 75 − 15.9 − 12.7 ≥ 391.1 ⇒ h ≥ 0.495 → 0.50 m; 8#8 dovelas
    # proyección N3: DES (C.21.6.3.2) y DMO (C.21.3.5.3): 3000/4 + 1780.2 = 2530 → 2550; DMI 757.4 → 800 mm
    (Dissipation.DES, 0.50, Dowels("#8", 8, 2550.0)),
    (Dissipation.DMO, 0.50, Dowels("#8", 8, 2550.0)),
    # DMI: gobierna punzonamiento como en la zapata concéntrica de test_footing_design (h = 0.40);
    # dovelas 0.005·Ag = 800 ⇒ 4#8 (mínimo 4 barras)
    (Dissipation.DMI, 0.40, Dowels("#8", 4, 800.0)),
])
def test_design_por_nivel(lv, h, dowels):
    i = FootingInput(column=COL, materials=M21, soil=SoilParams(200.0, 18.0), Df_m=1.5,
                     service_combos=("S",), factored_combos=("U",))
    res = get("footing").design(i, DemandSet((Demand("S", P=800.0), Demand("U", P=1100.0))), opts(lv))
    g, r = res.reinforcement.geometry, res.reinforcement.reinforcement
    assert (g.B_m, g.L_m) == (2.2, 2.2)  # la planta (suelo) no depende del nivel
    assert g.h_m == pytest.approx(h)
    assert r.dowels == dowels
    assert res.status == "ok"
    assert res.reinforcement.level.dissipation == str(lv)


# ----------------------------------------------------------------- N3 como verificación: FTG-SPLICE
# ld(#8) = 1369.4 ⇒ clase B 1780.2 mm; compresión 0.071·420·25.4 = 757.4 mm; Lu = 3.0 m ⇒ Lu/4 = 750 mm


@pytest.mark.parametrize(("lv", "req", "clause"), [
    (Dissipation.DES, 750.0 + 1780.2, "C.21.6.3.2"),  # solo en la mitad central de la columna
    (Dissipation.DMO, 750.0 + 1780.2, "C.21.3.5.3"),  # ídem en columnas DMO (antes: 1780.2 en la base)
    (Dissipation.DMI, 757.4, "C.12.16.1"),            # Pu > 0 sin momento ⇒ compresión
])
def test_n3_empalme_requerido_por_nivel(lv, req, clause):
    c = ids(run(lv))["FTG-SPLICE"]
    assert c.demand == pytest.approx(req, rel=REL)
    assert clause in c.clause
    assert c.passes  # proyección 2600 mm
    short = ids(run(lv, r=reinf(Dowels("#8", 8, 0.99 * req))))["FTG-SPLICE"]
    assert not short.passes


def test_n3_dmi_con_traccion_en_las_barras_usa_clase_b():
    # Pu = 800, M = 100 ⇒ e = 0.125 m; 6e/c = 6·0.125/0.4 = 1.875 > 1 ⇒ hay tracción ⇒ 1780.2 mm
    ds = DemandSet((Demand("S", P=600.0), Demand("U", P=800.0, M3=100.0)))
    c = ids(run(Dissipation.DMI, ds=ds))["FTG-SPLICE"]
    assert c.demand == pytest.approx(1780.2, rel=REL)


@pytest.mark.parametrize("lv", LEVELS)
def test_n3_sin_proyeccion_no_cumple(lv):
    assert not ids(run(lv, r=reinf(Dowels("#8", 8))))["FTG-SPLICE"].passes


@pytest.mark.parametrize("lv", [Dissipation.DES, Dissipation.DMO])
def test_n3_des_dmo_sin_luz_de_columna_no_cumple(lv):
    i = FootingInput(**{**inp().__dict__, "column": Column(0.4, bar="#8", n_bars=8)})
    assert not ids(run(lv, i=i))["FTG-SPLICE"].passes


# ----------------------------------------------------------------- N4 como verificación: FTG-CONF-*
# Columna de borde (EDGE). Núcleo bc = 400 − 2·40 = 320 mm; Ag/Ach = 160000/102400 = 1.5625
# Ash/(s·bc) = max(0.3·0.5625, 0.09)·21/420 = 0.0084375 ⇒ s = 100: Ash = 0.0084375·100·320 = 270.0 mm²
# s_max = min(400/4 = 100, 6·25.4 = 152.4, so ≤ 150) = 100 mm; extensión ≥ min(h, ld) = 500 mm


def test_n4_des_sin_estribos_no_cumple():
    c = ids(run(Dissipation.DES, i=inp(EDGE, q=600.0)))["FTG-CONF-AREA-X"]
    assert c.demand == pytest.approx(270.0, rel=REL)
    assert not c.passes


@pytest.mark.parametrize(("legs", "passes"), [(4, True), (3, False)])  # 4·71 = 284 ≥ 270; 3·71 = 213
def test_n4_des_estribos_provistos(legs, passes):
    t = ColumnTies("#3", 100.0, 5, legs, legs)
    c = ids(run(Dissipation.DES, i=inp(EDGE, q=600.0), r=reinf(ties=t)))
    assert c["FTG-CONF-AREA-X"].passes is passes
    assert c["FTG-CONF-S"].value == pytest.approx(1.0)  # s = 100 = s_max
    assert c["FTG-CONF-EXT"].capacity == pytest.approx(500.0)
    assert c["FTG-CONF-EXT"].passes


@pytest.mark.parametrize("lv", (Dissipation.DMO, Dissipation.DMI))
def test_n4_dmo_dmi_no_exigen_estribos_en_la_zapata(lv):
    assert not any(cid.startswith("FTG-CONF") for cid in ids(run(lv, i=inp(EDGE, q=600.0))))


def test_n4_design_des_propone_estribos_en_columna_de_borde():
    i = FootingInput(column=COL, materials=M21, soil=SoilParams(150.0, 18.0), Df_m=1.5,
                     service_combos=("S",), factored_combos=("U",),
                     constraints=PlanConstraints(max_xneg_m=0.2))
    res = get("footing").design(i, DemandSet((Demand("S", P=500.0), Demand("U", P=700.0))), opts(Dissipation.DES))
    t = res.reinforcement.reinforcement.col_ties
    h = res.reinforcement.geometry.h_m * 1e3
    assert (t.bar, t.spacing_mm, t.legs_x, t.legs_y) == ("#3", 100.0, 4, 4)
    assert t.n_sets == -(-min(h, 1369.4) // 100)
    assert all(c.passes for c in res.checks if c.id.startswith("FTG-CONF"))


@pytest.mark.parametrize("lv", (Dissipation.DMO, Dissipation.DMI))
def test_n4_design_dmo_dmi_sin_estribos(lv):
    i = FootingInput(column=COL, materials=M21, soil=SoilParams(150.0, 18.0), Df_m=1.5,
                     service_combos=("S",), factored_combos=("U",),
                     constraints=PlanConstraints(max_xneg_m=0.2))
    res = get("footing").design(i, DemandSet((Demand("S", P=500.0), Demand("U", P=700.0))), opts(lv))
    assert res.reinforcement.reinforcement.col_ties is None
