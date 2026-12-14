"""DES, DMO y DMI de primera clase (contrato, regla 6; 03_muros.md §12 «Matriz de requisitos por nivel»).

Un test por fila dependiente del nivel, parametrizado sobre los tres niveles con valores a mano,
y un caso de punta a punta (design + check) sobre el mismo muro mostrando las diferencias.
Datos comunes: f'c = 28 MPa (√f'c = 5.2915), fy = 420 MPa.
"""

import pytest

from engine.design import DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials, bar
from engine.design.wall import (
    BoundaryElement,
    BuildingUse,
    StoryReinforcement,
    WallDemand,
    WallDesignInput,
    WallReinforcement,
    WallSection,
    WebReinforcement,
)
from engine.design.wall.boundary import ash_required, c_limit, eb_spacing_max
from engine.design.wall.levels import level_rules
from engine.design.wall.shear import (
    curtains_required,
    phi_shear_wall,
    rho_minimums,
    shear_capacity,
    spacing_limits,
)

M28 = Materials(28.0, 420.0)
DES, DMO, DMI = Dissipation.DES, Dissipation.DMO, Dissipation.DMI
W = get("wall")


def _inp(hw_m: float, tw=200.0, lw=4000.0) -> WallDesignInput:
    return WallDesignInput("M", (WallSection("P1", 0.0, min(hw_m, 3.0), tw, lw),), M28, hw_m=hw_m)


# --------------------------------------------------------------------------- cuantías mínimas


@pytest.mark.parametrize("level, Vu, rho_l, rho_t", [
    # DES/DMO (C.21.9.2.1): umbral 0.083·5.2915·800000 = 351.4 kN
    (DES, 600.0, 0.0025, 0.0025),
    (DMO, 600.0, 0.0025, 0.0025),
    (DES, 300.0, 0.0012, 0.0020),  # ≤ umbral ⇒ C.14.3
    (DMO, 300.0, 0.0012, 0.0020),
    # DMI (C.11.9.8-9): 0.5φVc = 0.5·0.75·(0.17·5.2915·200·3200) = 215.9 kN; hw/lw = 1, ρt = 0.004
    # ρl = 0.0025 + 0.5(2.5 − 1)(0.004 − 0.0025) = 0.003625
    (DMI, 600.0, 0.003625, 0.0025),
    (DMI, 300.0, 0.003625, 0.0025),  # 300 > 215.9: DMI ya exige C.11.9.9 (DES/DMO no)
    (DMI, 200.0, 0.0012, 0.0020),
])
def test_rho_min_by_level(level, Vu, rho_l, rho_t):
    inp = _inp(4.0)
    r = rho_minimums(inp, inp.sections[0], M28, Vu, bar("#4"), bar("#4"), level, 0.004)
    assert (r.rho_l, r.rho_t) == pytest.approx((rho_l, rho_t))


VIVIENDA_3P = BuildingUse("I", 3, True)


@pytest.mark.parametrize("level, building, rho_l, rho_t", [
    # Vu = 600 kN > 0.083·5.2915·800 000 = 351.4 kN ⇒ C.21.9.2.1 pediría 0.0025 / 0.0025.
    # C.21.9.2.2 (DES; DMO por C.21.4.4): Grupo de Uso I, ≤ 3 pisos, solo vivienda ⇒ C.14.3 con #4,
    # fy = 420: ρl = 0.0012, ρt = 0.0020 (C.14.3.2-3).
    (DES, VIVIENDA_3P, 0.0012, 0.0020),
    (DMO, VIVIENDA_3P, 0.0012, 0.0020),
    (DES, BuildingUse("I", 4, True), 0.0025, 0.0025),  # 4 pisos: no aplica
    (DMO, BuildingUse("I", 3, False), 0.0025, 0.0025),  # no exclusivamente vivienda
    (DES, BuildingUse("II", 2, True), 0.0025, 0.0025),  # Grupo II (A.2.5.1.3)
    (DMO, None, 0.0025, 0.0025),  # edificación no declarada: nunca se supone
    # DMI no usa C.21.9.2.1 (C.11.9.9): con Vu = 600 > 0.5φVc = 215.9 kN sigue ρl = 0.003625, ρt = 0.0025
    (DMI, VIVIENDA_3P, 0.003625, 0.0025),
])
def test_rho_min_c21922_by_level(level, building, rho_l, rho_t):
    inp = WallDesignInput("M", (WallSection("P1", 0.0, 3.0, 200.0, 4000.0),), M28, hw_m=4.0, building=building)
    r = rho_minimums(inp, inp.sections[0], M28, 600.0, bar("#4"), bar("#4"), level, 0.004)
    assert (r.rho_l, r.rho_t) == pytest.approx((rho_l, rho_t))
    assert ("C.21.9.2.2" in r.clause) is (rho_l == 0.0012)


@pytest.mark.parametrize("level, n", [(DES, 2), (DMO, 2), (DMI, 1)])
def test_curtains_by_level(level, n):
    """Vu = 720 > 0.17·5.2915·800000 = 719.6 kN: 2 cortinas en DES/DMO (C.21.9.2.3); DMI solo C.14.3.4."""
    s = _inp(30.0).sections[0]
    assert curtains_required(s, M28, 720.0, level).value == n


@pytest.mark.parametrize("level, sv, sh", [(DES, 450, 450), (DMO, 450, 450), (DMI, 450, 300)])
def test_spacing_by_level(level, sv, sh):
    """tw 200, lw 1500: DES/DMO min(3·200, 450) = 450; DMI sl = min(500, 600, 450), st = min(lw/5 = 300, …)."""
    a, b = spacing_limits(_inp(30.0, lw=1500.0).sections[0], level)
    assert (a.value, b.value) == (sv, sh)


# --------------------------------------------------------------------------- cortante


@pytest.mark.parametrize("level, Vc, Vs, Vmax", [
    # DES/DMO C.21.9.4: αc = 0.17 (hw/lw = 7.5): Vc = 0.17·5.2915·800000 = 719.64; Vs = 0.0025·420·800000 = 840
    (DES, 719.64, 840.0, 3513.68),
    (DMO, 719.64, 840.0, 3513.68),
    # DMI C.11.9: d = 3200; Vc = 0.17·5.2915·200·3200 = 575.71; Vs = 0.0025·420·200·3200 = 672; 0.83√f'c·h·d
    (DMI, 575.71, 672.0, 2810.85),
])
def test_shear_by_level(level, Vc, Vs, Vmax):
    inp = _inp(30.0)
    cap = shear_capacity(inp, inp.sections[0], M28, 0.0025, level)
    assert (cap.Vc_kN, cap.Vs_kN, cap.Vn_max_kN) == pytest.approx((Vc, Vs, Vmax), rel=1e-4)


@pytest.mark.parametrize("level, phi", [(DES, 0.60), (DMO, 0.60), (DMI, 0.75)])
def test_phi_by_level(level, phi):
    """Vn = 2000 < V(Mn) = 2500: C.9.3.4(a) ⇒ 0.60 en DES y DMO (C.9.3.4 rige estructuras DMO y DES,
    no es opcional); DMI 0.75 (C.9.3.2.3)."""
    c = phi_shear_wall(level, 2000.0, 2500.0)
    assert c.value == phi
    assert c.clause == ("C.9.3.2.3" if level == DMI else "C.9.3.4(a)")


def test_dmo_valores_normativos_sustituidos_se_informan():
    """Los valores DMO de C.21.4.4 son NSR-10: sin sustitución no hay nota; si la empresa los cambia,
    la nota lo informa con el valor normativo."""
    assert level_rules(DMO).note == ""
    lr = level_rules(DesignOptions(dissipation=DMO, company={"wall_dmo_drift_min": 0.005, "wall_dmo_ash_coef": 0.06}))
    assert lr.drift_min == 0.005
    assert "wall_dmo_drift_min = 0.005" in lr.note and "C.21.4.4.1" in lr.note
    assert "wall_dmo_ash_coef" not in lr.note  # igual al valor NSR-10


# --------------------------------------------------------------------------- elementos de borde


@pytest.mark.parametrize("level, c_lim", [
    (DES, 4000 / (600 * 0.007)),  # δu/hw = 0.05/30 = 0.00167 < 0.007 ⇒ 952.38 mm
    (DMO, 4000 / (600 * 0.0035)),  # mínimo DMO 0.0035 (C.21.4.4.1) ⇒ 1904.76 mm
])
def test_c_lim_by_level(level, c_lim):
    lr = level_rules(level)
    assert c_limit(4000, 0.05, 30.0, lr.drift_min).value == pytest.approx(c_lim)


@pytest.mark.parametrize("level, req, disc", [(DES, 5.6, 4.2), (DMO, 8.4, 6.16)])
def test_stress_thresholds_by_level(level, req, disc):
    """σ requerir / descontinuar: DES 0.20/0.15·28 (C.21.9.6.3); DMO 0.30/0.22·28 (C.21.4.4.2)."""
    lr = level_rules(level)
    assert (lr.sigma_require * 28, lr.sigma_discontinue * 28) == pytest.approx((req, disc))


@pytest.mark.parametrize("level, ash", [(DES, 336.0), (DMO, 224.0)])
def test_ash_by_level(level, ash):
    """Ash = k·s·bc·f'c/fyt con s 100, bc 560: DES k = 0.09 (C.21-8) ⇒ 336 mm²;
    DMO k = 0.06 (C.21.4.4.3 → C.21-3) ⇒ 224 mm²."""
    assert ash_required(level_rules(level).ash_coef, 100, 560, 28, 420).value == pytest.approx(ash)


@pytest.mark.parametrize("level, smax", [
    (DES, 250 / 3),  # min(b/3 = 83.3, 6·19.1 = 114.6, s0(hx 200) = 150) — C.21.9.6.4(c)
    # DMO C.21.4.4.3: límite (c) = b/2 = 125 pero no menor de 150 ⇒ 150;
    # s = min(8·19.1 = 152.8, 16·9.5 = 152, max(125, 150) = 150, 150) = 150 (antes 125 con b/2 sin piso)
    (DMO, 150.0),
])
def test_eb_spacing_by_level(level, smax):
    lr = level_rules(level)
    assert eb_spacing_max(250, 19.1, 200, lr.eb_spacing_model, 9.5).value == pytest.approx(smax)


def test_eb_spacing_dmo_b_grande_y_8db():
    """DMO, b = 400, #5 (15.9) con estribo #3: (c) = max(200, 150) = 200 no gobierna;
    s = min(8·15.9 = 127.2, 16·9.5 = 152, 200, 150) = 127.2 mm (C.21.3.5.6(a))."""
    c = eb_spacing_max(400, 15.9, 200, level_rules(DMO).eb_spacing_model, 9.5)
    assert c.value == pytest.approx(127.2)
    assert c.clause == "C.21.4.4.3 → C.21.3.5.6(a)-(d)"


@pytest.mark.parametrize("level, special, hx, edge, hook, anchor, support", [
    (DES, True, 350.0, "C.21.9.6.5", True, True, True),
    (DMO, True, 350.0, "C.21.9.6.5", True, True, True),
    (DMI, False, None, "C.14.3.6", False, False, False),
])
def test_matrix_flags(level, special, hx, edge, hook, anchor, support):
    lr = level_rules(level)
    assert (lr.special_eb, lr.hx_max_mm, lr.nonspecial_edge, lr.hook_rule, lr.anchorage_rule,
            lr.support_ext_rule) == (special, hx, edge, hook, anchor, support)


@pytest.mark.parametrize("level, n_bars, expect", [
    # 4#5 en 200×400: ρ = 796/80000 = 0.00995 > 2.8/420 = 0.00667 ⇒ DES/DMO exigen estribos s ≤ 200
    (DES, 4, {"W-EB-NOESP"}),
    (DMO, 4, {"W-EB-NOESP"}),
    (DMI, 4, set()),  # ρ ≤ 0.01: C.14.3.6 no exige estribos
    # 6#5: ρ = 1194/80000 = 0.0149 > 0.01 ⇒ DMI exige estribos (C.14.3.6 → C.7.10)
    (DMI, 6, {"W-EB-TIES"}),
])
def test_nonspecial_edge_by_level(level, n_bars, expect):
    inp = WallDesignInput("E", (WallSection("P1", 0, 3, 200, 3000),), M28, hw_m=30.0, delta_u_m=0.05)
    be = BoundaryElement(400, "#5", n_bars)  # sin estribos
    prov = WallReinforcement((StoryReinforcement("P1", WebReinforcement(1, "#4", 250, "#4", 250), be, be),))
    ds = DemandSet(tuple(WallDemand(combo=f"E{s}", P=300, V2=100, M3=s * 500, seismic=True) for s in (1, -1)))
    res = W.check(inp, prov, ds, DesignOptions(dissipation=level))
    failed = {c.id for c in res.checks if not c.passes}
    assert failed == expect


@pytest.mark.parametrize("level", [DES, DMO, DMI])
def test_alr_same_all_levels(level):
    """ALR (criterio de empresa) igual en los tres niveles: 6000/(28·250·4000/1e3) = 0.2143."""
    inp = WallDesignInput("A", (WallSection("P1", 0, 3, 250, 4000),), M28, hw_m=3.0, eb_method="stress")
    ds = DemandSet(tuple(WallDemand(combo=f"E{s}", P=6000, V2=300, M3=s * 100, seismic=True) for s in (1, -1)))
    alr = [c for c in W.design(inp, ds, DesignOptions(dissipation=level)).checks if c.id == "W-ALR"][0]
    assert alr.value == pytest.approx(0.2143, rel=1e-3) and alr.limit == 0.35


# --------------------------------------------------------------------------- punta a punta


E2E = {
    # tw 250, lw 4000, hw 30 m, δu 0.05; P 2000, Vu 1000, M ±3000. σ = 2 + 4.5 = 6.5 MPa.
    # DES: αc 0.17, Vc = 899.56; 2 cortinas (1000 > 899.56); ρ 0.0025 ⇒ #3@225 (0.0025244);
    #      φVn/Vu = 0.75·(899.56 + 0.0025244·420000)/1000 = 1.4699; σ/5.6 = 1.161 ⇒ EB especial.
    DES: dict(curt=2, h=("#3", 225.0), v=("#3", 225.0), vn=0.75 * (899.56 + 2 * 71 / (225 * 250) * 420000) / 1000,
              esf=6.5 / 5.6, special=True, clim=952.38, status="ok"),
    # DMO: mismo cortante/malla; σ/8.4 = 0.774 ⇒ sin EB especial; c_lim con 0.0035 = 1904.76 (C.21.4.4.1).
    DMO: dict(curt=2, h=("#3", 225.0), v=("#3", 225.0), vn=0.75 * (899.56 + 2 * 71 / (225 * 250) * 420000) / 1000,
              esf=6.5 / 8.4, special=False, clim=1904.76, status="ok"),
    # DMI: C.11.9 con d = 3200: Vc = 719.6; 1 cortina (tw = 250 no > 250); ρt ≥ 0.0025 (Vu > 0.5φVc = 269.9):
    #      #3@100 → 0.00284, #4@200 → 0.00258, #5@300 → 0.00265 ⇒ #4@200; φVn/Vu = 0.75·(719.6 + 0.00258·336000)/1000.
    DMI: dict(curt=1, h=("#4", 200.0), v=("#4", 200.0), vn=0.75 * (719.63 + 129 / (200 * 250) * 336000) / 1000,
              esf=None, special=False, clim=None, status="ok"),
}


@pytest.mark.parametrize("level", [DES, DMO, DMI])
def test_end_to_end_same_wall_three_levels(level):
    exp = E2E[level]
    inp = WallDesignInput("L", (WallSection("P1", 0, 3, 250, 4000),), M28, hw_m=30.0, delta_u_m=0.05)
    ds = DemandSet(tuple(WallDemand(combo=f"E{s}", P=2000, V2=1000, M3=s * 3000, seismic=True) for s in (1, -1)))
    opts = DesignOptions(dissipation=level)
    res = W.design(inp, ds, opts)
    assert res.status == exp["status"]
    r = res.reinforcement.stories[0]
    assert r.web.curtains == exp["curt"]
    assert (r.web.horizontal_bar, r.web.horizontal_spacing_mm) == exp["h"]
    assert (r.web.vertical_bar, r.web.vertical_spacing_mm) == exp["v"]
    ck = {c.id: c for c in res.checks}
    assert ck["W-SH-VN"].value == pytest.approx(exp["vn"], rel=1e-4)
    special = any(e is not None and e.special for e in (r.end_neg, r.end_pos))
    assert special == exp["special"]
    if exp["esf"] is None:
        assert not any(c.id.startswith("W-EB") or c.id == "W-H-HOOK" for c in res.checks)
        assert "C.11.9" in ck["W-SH-VN"].clause and "C.14.4" in ck["W-FLX-DI"].clause
    else:
        assert ck["W-EB-ESF"].value == pytest.approx(exp["esf"])
        assert exp["clim"] and f"{exp['clim']:.1f}" in ck["W-EB-DEF"].equation
        assert ("C.21.4" in ck["W-SH-VN"].clause) == (level == DMO)  # DMO cita sus disposiciones
        # extremo sin EB especial y Vu ≥ 0.083√f'c·Acv ⇒ gancho (C.21.9.6.5b); con EB especial ⇒ anclaje en el núcleo
        assert ("W-H-HOOK" in ck) == (not exp["special"])
        assert ("W-EB-DEV-H" in ck) == exp["special"]
    # check() con el refuerzo propuesto reproduce el diseño
    chk = W.check(inp, res.reinforcement, ds, opts)
    assert [c.value for c in chk.checks] == pytest.approx([c.value for c in res.checks])
    assert chk.status == res.status
