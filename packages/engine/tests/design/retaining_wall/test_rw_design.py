"""design() del muro de contención: dimensiona base (puntera, talón, espesor, llave) y refuerzo.

Matriz por nivel (§3.3.10): el muro en voladizo no es parte del sistema de resistencia sísmica,
así que los tres niveles declaran los mismos requisitos y deben dar el mismo diseño.
"""

import pytest

from engine.design import DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.retaining_wall import (
    Backfill,
    Foundation,
    RetainingWallInput,
    Seismic,
    Surcharge,
    WallConstraints,
    rules_for,
)

M21 = Materials(21, 420)
EMPTY = DemandSet(())


def wall(**kw):
    base = dict(materials=M21, backfill=Backfill(30.0, 18.0), foundation=Foundation(30.0, 18.0, 200.0, Df_front_m=1.0),
                seismic=Seismic(0.15), H_stem_m=3.6, t_top_m=0.25, surcharge=Surcharge(10.0))
    base.update(kw)
    return RetainingWallInput(**base)


def design(inp, level="DES", **o):
    return get("retaining_wall").design(inp, EMPTY, DesignOptions(dissipation=Dissipation(level), **o))


def by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


@pytest.fixture(scope="module")
def des():
    return design(wall(), "DES")


def test_diseno_cumple_todo(des):
    assert all(c.passes for c in des.checks), [(c.id, round(c.value, 3)) for c in des.checks if not c.passes]
    g = des.reinforcement.geometry
    assert g.B_m == pytest.approx(g.toe_m + g.t_stem_base_m + g.heel_m)
    assert 0.3 * 4.0 < g.B_m < 1.5 * 4.0
    # FS exactos contra los mínimos de H.6.9-1
    for cid, lim in (("RW-OVT-S", 3.0), ("RW-SLD-S", 1.6), ("RW-OVT-E", 2.0), ("RW-SLD-E", 1.05)):
        c = by_id(des, cid)
        assert c.limit == lim and c.value >= lim


def test_diseno_es_de_minimo_b(des):
    # Un paso menos en B (misma llave y espesores) no cumple con ninguna puntera
    from engine.design.retaining_wall.designer import _best_at

    g = des.reinforcement.geometry
    inp = wall()
    assert _best_at(inp, 3.6, 0.25, g.t_stem_base_m, g.t_base_m, round(g.B_m - 0.05, 6), g.key_depth_m,
                    g.key_width_m or 0.3) is None


def test_refuerzo_en_caras_correctas(des):
    r = des.reinforcement.reinforcement
    d = {e.element: e for e in des.reinforcement.demands}
    assert d["vástago"].tension_face.startswith("suelo")
    assert d["talón"].tension_face == "superior"
    assert d["puntera"].tension_face == "inferior"
    assert r.stem_back.As_mm2_m > r.stem_front.As_mm2_m  # el principal está en la cara del suelo
    assert des.reinforcement.ldh_stem_mm > 0


@pytest.mark.parametrize("level", ["DMO", "DMI"])
def test_matriz_por_nivel_mismo_diseno(des, level):
    other = design(wall(), level)
    assert other.reinforcement.geometry == des.reinforcement.geometry
    assert other.reinforcement.reinforcement == des.reinforcement.reinforcement
    ru = rules_for(level)
    assert ru.phi_shear == 0.75 and "Obligatorio" in ru.seismic_case
    assert ru.level == Dissipation(level)


def test_lindero_sin_puntera():
    res = design(wall(constraints=WallConstraints(max_toe_m=0.0)))
    g = res.reinforcement.geometry
    assert g.toe_m == 0.0
    assert all(c.passes for c in res.checks), [c.id for c in res.checks if not c.passes]


def test_sin_llave_permitida():
    res = design(wall(constraints=WallConstraints(allow_key=False)))
    assert not res.reinforcement.geometry.has_key
    assert by_id(res, "RW-SLD-E").value >= 1.05


def test_kh_cero_explicito_sin_caso_sismico():
    res = design(wall(seismic=Seismic(0.0)))
    assert not any(c.id.endswith("-E") for c in res.checks)
    assert any("kh = kv = 0" in w for w in res.warnings)
    assert all(c.passes for c in res.checks)


def test_corte_de_barras_del_vastago(des):
    r = des.reinforcement.reinforcement
    if r.stem_cutoff_m is not None:
        for cid in ("RW-STEM-CUT", "RW-STEM-CUT-V", "RW-STEM-CUT-LD"):
            assert by_id(des, cid).passes


@pytest.mark.parametrize("level", ["DES", "DMO", "DMI"])
def test_b245_con_16h_por_defecto_en_los_tres_niveles(level):
    """R3 no varía con el nivel. Con company["rw_b245_gamma_H"] = 0 la memoria lista B.2.4-5 literal
    (1.2D + 1.0L + 1.0E, sin H); por defecto [EMPRESA] aparece «+1.6H» y el diseño no puede ser menos
    exigente (el conjunto de combinaciones solo crece en efecto)."""
    base = design(wall(), level, company={"rw_b245_gamma_H": 0.0})
    combos = next(t for t in base.trace if t.title == "Combinaciones mayoradas").equation
    assert "1.2D+1.0L+1.0E [B.2.4-5]" in combos and "1.2D+1.0L+1.6H+1.0E" not in combos
    emp = design(wall(), level)
    combos_e = next(t for t in emp.trace if t.title == "Combinaciones mayoradas").equation
    assert "1.2D+1.0L+1.6H+1.0E" in combos_e and "[EMPRESA]" in combos_e
    g0, g1 = base.reinforcement.geometry, emp.reinforcement.geometry
    assert g1.B_m >= g0.B_m - 1e-9
