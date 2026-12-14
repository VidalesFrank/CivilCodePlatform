"""Ángulo de ejes locales ETABS (θ) en el import y en los adapters (cálculos a mano).

Convención CSI (CSI Analysis Reference Manual, Frame Element): θ rota los ejes 2-3 alrededor
del eje 1, antihorario con el eje +1 hacia el observador; en columnas (1 = +Z) el eje 2 en
planta es (cosθ, sinθ) y el 3 es (−sinθ, cosθ). t3 (Depth) va a lo largo del eje 2, t2
(Width) a lo largo del eje 3.

Modelo semilla (conftest): C1 40×50 (t2 = 0.40, t3 = 0.50). En la base, SERV_S:
P = −560, M2 = 40, M3 = 95, V2 = 55, V3 = −20 (ETABS). Acción sobre la zapata:
    Mx = M2·c − M3·s,  My = M2·s + M3·c,  Vx = V2·c − V3·s,  Vy = V2·s + V3·c
"""

from __future__ import annotations

import math

import pytest
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from civilcode_api.models import Element
from civilcode_worker.design_adapters import AdapterError, adapter_for

from conftest import GRAV, SEIS, SERV_S
from test_design_adapters import FOOT_PARAMS, _by, ctx_for, make_row

C30, S30 = math.sqrt(3) / 2, 0.5


def _set_angle(db, model, tag, theta):
    el = db.get(Element, model.el[tag])
    el.properties = {**(el.properties or {}), "local_axis_angle_deg": theta}
    flag_modified(el, "properties")
    db.commit()


def _footing(db, model, theta, params=None):
    _set_angle(db, model, "C1", theta)
    row = make_row(db, model, "footing", scope={"element_ids": [str(model.el["C1"])]}, params=params or FOOT_PARAMS)
    ctx = ctx_for(db, row)
    ad = adapter_for("footing")
    (unit,) = ad.plan(ctx)
    return ad.build(ctx, unit)


# --------------------------------------------------------------------------- zapatas


@pytest.mark.parametrize(
    ("theta", "cxcy", "mxmy", "vxvy"),
    [
        (0.0, (0.5, 0.4), (40.0, 95.0), (55.0, -20.0)),
        # c = 0, s = 1: Mx = −M3, My = M2; Vx = −V3, Vy = V2; lados: X ← t2, Y ← t3
        (90.0, (0.4, 0.5), (-95.0, 40.0), (20.0, 55.0)),
        # c = −1, s = 0: todo cambia de signo; lados iguales a θ = 0
        (180.0, (0.5, 0.4), (-40.0, -95.0), (-55.0, 20.0)),
        # c = 0, s = −1: Mx = M3, My = −M2; Vx = V3, Vy = −V2
        (270.0, (0.4, 0.5), (95.0, -40.0), (-20.0, -55.0)),
    ],
)
def test_footing_orthogonal_angles(db, model, theta, cxcy, mxmy, vxvy):
    built = _footing(db, model, theta)
    inp = built.inp
    assert (inp.column.cx_m, inp.column.cy_m) == pytest.approx(cxcy)
    d = _by(built.demands, SERV_S, 0.0)
    assert d.P == pytest.approx(560.0)
    assert (d.M2, d.M3) == pytest.approx(mxmy, abs=1e-9)  # motor: M2 ≡ Mx, M3 ≡ My
    assert (d.V2, d.V3) == pytest.approx(vxvy, abs=1e-9)  # motor: V2 ≡ Vx, V3 ≡ Vy
    note = next(n for n in built.notes if n.startswith("Demandas en la base"))
    assert ("ángulo 0" in note) if theta == 0.0 else (f"θ = {theta:g}°" in note)


def test_footing_30deg_requires_column_override(db, model):
    with pytest.raises(AdapterError, match="θ = 30°"):
        _footing(db, model, 30.0)


def test_footing_30deg_rotates_forces_with_override(db, model):
    params = {**FOOT_PARAMS, "input_overrides": {"column": {"cx_m": 0.6, "cy_m": 0.6}}}
    built = _footing(db, model, 30.0, params)
    assert (built.inp.column.cx_m, built.inp.column.cy_m) == (0.6, 0.6)
    d = _by(built.demands, SERV_S, 0.0)
    # Mx = 40·0.866025 − 95·0.5 = −12.858984;  My = 40·0.5 + 95·0.866025 = 102.272413
    assert (d.M2, d.M3) == pytest.approx((-12.858984, 102.272413), abs=1e-6)
    # Vx = 55·0.866025 + 20·0.5 = 57.631397;   Vy = 55·0.5 − 20·0.866025 = 10.179492
    assert (d.V2, d.V3) == pytest.approx((57.631397, 10.179492), abs=1e-6)
    assert math.hypot(d.M2, d.M3) == pytest.approx(math.hypot(40.0, 95.0))
    assert any("input_overrides.column" in n for n in built.notes)


def test_footing_circular_column_any_angle(db, model):
    from civilcode_api.models import Section

    el = db.get(Element, model.el["C1"])
    sec = Section(building_revision_id=model.revision_id, name="D50", shape="custom",
                  params={"shape": "Circular", "b_m": 0.5, "h_m": 0.5},
                  material_id=db.get(Section, el.section_id).material_id)
    db.add(sec)
    db.flush()
    el.section_id = sec.id
    db.commit()
    built = _footing(db, model, 30.0)
    assert built.inp.column.cx_m == 0.5
    d = _by(built.demands, SERV_S, 0.0)
    assert (d.M2, d.M3) == pytest.approx((-12.858984, 102.272413), abs=1e-6)


# --------------------------------------------------------------------------- columnas


@pytest.mark.parametrize("theta", [0.0, 90.0, 180.0, 30.0])
def test_column_design_stays_in_local_axes(db, model, theta):
    _set_angle(db, model, "C1", theta)
    row = make_row(db, model, "column", scope={"element_ids": [str(model.el["C1"])]})
    ctx = ctx_for(db, row)
    ad = adapter_for("column")
    (unit,) = ad.plan(ctx)
    built = ad.build(ctx, unit)
    g = built.inp.geometry
    # el módulo trabaja en el plano local 2-3: t2 (eje 3) = x de la sección, t3 (eje 2) = y
    assert (g.t2_mm, g.t3_mm) == (400.0, 500.0)
    d = _by(built.demands, GRAV, 0.0)
    assert (d.M2, d.M3, d.V2, d.V3) == (10.0, 25.0, 12.0, -6.0)  # sin girar
    has_note = any("Ejes locales girados" in n for n in built.notes)
    assert has_note == (theta != 0.0)


# --------------------------------------------------------------------------- vigas


def _beam(db, model):
    row = make_row(db, model, "beam", scope={"element_ids": [str(model.el["B1"]), str(model.el["B2"])]},
                   params={"gravity_combo": GRAV})
    ctx = ctx_for(db, row)
    ad = adapter_for("beam")
    (unit,) = ad.plan(ctx)
    return ad.build(ctx, unit)


def test_beam_support_c1_follows_column_angle(db, model):
    _set_angle(db, model, "C1", 90.0)  # C1 (x = 0) girada: t2 a lo largo de X
    inp = _beam(db, model).inp
    s0 = next(s for s in inp.supports if s.c1_mm == 400.0)  # C1: c1 = t2, c2 = t3
    assert s0.c2_mm == 500.0
    assert sorted(s.c1_mm for s in inp.supports) == [400.0, 500.0]  # C2 sigue con θ = 0: c1 = t3
    # caras: C1 a 0.40/2 de su nudo, C2 a 0.50/2 (el eje del grupo puede ir en −X)
    faces = (round(inp.spans[0].face_i_m, 4), round(inp.spans[0].face_j_m, 4))
    assert faces in ((0.2, 5.75), (0.25, 5.8))


def test_beam_support_c1_skewed_column(db, model):
    _set_angle(db, model, "C1", 30.0)
    built = _beam(db, model)
    # c1 = |d·e2|·t3 + |d·e3|·t2 = 0.866025·0.5 + 0.5·0.4 = 0.633013 m
    c1s = sorted(s.c1_mm for s in built.inp.supports)
    assert c1s == pytest.approx([500.0, 633.0], abs=0.1)
    assert any("proyección" in n for n in built.notes)


def test_beam_180_flips_local_signs(db, model):
    base = _by(_beam(db, model).demands, SEIS, 0.0)
    _set_angle(db, model, "B1", 180.0)
    _set_angle(db, model, "B2", 180.0)
    rot = _by(_beam(db, model).demands, SEIS, 0.0)
    assert rot.M3 == pytest.approx(-base.M3) and rot.V2 == pytest.approx(-base.V2)
    assert rot.P == pytest.approx(base.P)


def test_beam_90_is_explicit_error(db, model):
    _set_angle(db, model, "B1", 90.0)
    with pytest.raises(AdapterError, match="θ = 90°"):
        _beam(db, model)


# --------------------------------------------------------------------------- import E2K → BD


def test_e2k_import_persists_angle_in_element_properties(db, model, tmp_path):
    from engine.building.e2k_parser import E2KParser
    from engine.building.linear.model_builder import CanonicalModelBuilder

    from civilcode_worker.tasks.import_etabs import _load_raw_data, canonical_to_sql

    e2k = """$ STORIES - IN SEQUENCE FROM TOP
  STORY "S1"  HEIGHT 3
  STORY "Base"  ELEV 0
$ MATERIAL PROPERTIES
  MATERIAL  "C28"  TYPE "Concrete"
  MATERIAL  "C28"  E 24870000  U 0.2  FC 28000
$ FRAME SECTIONS
  FRAMESECTION  "C40x50"  MATERIAL "C28"  SHAPE "Concrete Rectangular"  D 0.5  B 0.4
$ POINT COORDINATES
  POINT "1"  0 0
  POINT "2"  6 0
$ LINE CONNECTIVITIES
  LINE  "C1"  COLUMN  "1"  "1"  1
  LINE  "C2"  COLUMN  "2"  "2"  1
$ LINE ASSIGNS
  LINEASSIGN  "C1"  "S1"  SECTION "C40x50"  RIGIDZONE 0.75 CARDINALPT 5  ANG  90 MINNUMSTA 3
  LINEASSIGN  "C2"  "S1"  SECTION "C40x50"  MINNUMSTA 3
$ END OF MODEL FILE
"""
    src = tmp_path / "m.e2k"
    src.write_text(e2k, encoding="latin-1")
    p = E2KParser(str(src))
    p.parse()
    xlsx = tmp_path / "m.xlsx"
    p.write_xlsx(str(xlsx))
    raw, _ = _load_raw_data(str(xlsx))
    canon = CanonicalModelBuilder(raw).build()
    canonical_to_sql(db, model.revision_id, canon)  # BD de pruebas: reemplaza el modelo semilla
    db.commit()
    els = {e.properties["object_label"]: e for e in db.execute(
        select(Element).where(Element.building_revision_id == model.revision_id, Element.kind == "column")).scalars()}
    assert els["C1"].properties["local_axis_angle_deg"] == 90.0
    assert els["C2"].properties["local_axis_angle_deg"] == 0.0
    # visor 3D: `base` (t2) se dibuja a lo largo de e3 = (−sinθ, cosθ, 0)
    assert els["C1"].properties["geometry_transformation_vector"] == pytest.approx([-1.0, 0.0, 0.0])
    assert els["C2"].properties["geometry_transformation_vector"] == pytest.approx([0.0, 1.0, 0.0])
