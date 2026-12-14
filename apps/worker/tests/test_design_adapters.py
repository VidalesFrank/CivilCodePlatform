"""Adapters BD → entrada del motor: mapeo de geometría, signos y unidades (revisado a mano).

Modelo semilla en conftest.py: columnas C1 (x=0) y C2 (x=6) de 40×50 (t2 = 0.40, t3 = 0.50),
viga continua B1 (0→3) + B2 (6→3, invertida) de 30×50, muro pier PM1 (x 10→13, 2 pisos, tw 0.20).
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from civilcode_api.engine_bridge.catalog import get_spec
from civilcode_api.models import ElementDesign
from civilcode_worker.design_adapters import AdapterContext, AdapterError, adapter_for
from engine.design import Dissipation

from conftest import GRAV, SEIS, SERV, SERV_S, STAIR_JSON


def make_row(db, model, element_type, *, scope=None, params=None, manual_input=None, manual_demands=None,
             revision=True, dissipation="DES") -> ElementDesign:
    row = ElementDesign(
        id=uuid4(), project_id=model.project_id, building_revision_id=model.revision_id if revision else None,
        created_by_user_id=model.user_id, batch_id=uuid4(), element_type=element_type, label="",
        mode="design", dissipation=dissipation, scope=scope or {}, element_ids=[], options={}, params=params or {},
        manual_input=manual_input, manual_demands=manual_demands, status="pending", adapter_notes=[],
    )
    db.add(row)
    db.commit()
    return row


def ctx_for(db, row) -> AdapterContext:
    return AdapterContext(db=db, row=row, spec=get_spec(row.element_type))


def _by(demands, combo, station, tol=1e-6):
    out = [d for d in demands.demands if d.combo == combo and abs(d.station_m - station) < tol]
    assert out, f"sin demanda {combo} @ {station}"
    return out[0]


# --------------------------------------------------------------------------- vigas


def test_beam_adapter_supports_faces_and_signs(db, model):
    row = make_row(db, model, "beam", scope={"element_ids": [str(model.el["B1"]), str(model.el["B2"])]},
                   params={"gravity_combo": GRAV})
    ctx = ctx_for(db, row)
    ad = adapter_for("beam")
    units = ad.plan(ctx)
    assert len(units) == 1 and len(units[0].element_ids) == 2
    built = ad.build(ctx, units[0])
    inp = built.inp
    assert (inp.b_m, inp.h_m) == (0.3, 0.5)
    assert inp.materials.fc_MPa == 28.0 and inp.materials.fy_MPa == 420.0
    # Nudo intermedio (x = 3) sin columna ⇒ un solo vano; apoyos en columnas 40×50.
    # Columnas con θ = 0 (CSI: t3 = Depth ∥ eje 2 = X, t2 = Width ∥ eje 3 = Y). Viga a lo largo
    # de X ⇒ c1 = t3 = 500 mm (paralela al eje de la viga), c2 = t2 = 400 mm.
    assert [s.kind.value for s in inp.supports] == ["column", "column"]
    assert inp.supports[0].c1_mm == 500.0 and inp.supports[0].c2_mm == 400.0
    assert len(inp.spans) == 1
    sp = inp.spans[0]
    assert (sp.face_i_m, sp.face_j_m) == (0.25, 5.75) and sp.gravity_combo == GRAV
    assert set(sp.id.split("-")) == {"B1", "B2"}

    g = units[0].data["group"]
    ox, dirx = g.origin[0], g.direction[0]

    def gs(x):  # estación de grupo de la coordenada global x
        return abs(x - ox)

    # Gravedad en x = 6 (B2, estación ETABS 0, frame invertido): M = −90, V_global = −90 kN.
    d = _by(built.demands, GRAV, gs(6.0))
    assert d.M3 == pytest.approx(-90.0)
    assert d.V2 == pytest.approx(-90.0 if dirx > 0 else 90.0)  # en el sentido del eje del grupo
    assert d.P == pytest.approx(5.0)  # −P_ETABS: compresión > 0
    # Centro (x = 3): M+ = +45 en ambos frames, sin importar el sentido del frame.
    mids = [x for x in built.demands.demands if x.combo == GRAV and abs(x.station_m - gs(3.0)) < 1e-6]
    assert len(mids) == 2 and all(x.M3 == pytest.approx(45.0) for x in mids)
    assert all(x.seismic for x in built.demands.demands if x.combo == SEIS)
    assert not any(x.seismic for x in built.demands.demands if x.combo == GRAV)


def test_beam_adapter_rejects_mixed_sections(db, model):
    from civilcode_api.models import Element, Section

    b2 = db.get(Element, model.el["B2"])
    s = Section(building_revision_id=model.revision_id, name="V30x60", shape="custom",
                params={"b_m": 0.3, "h_m": 0.6}, material_id=db.get(Section, b2.section_id).material_id)
    db.add(s)
    db.flush()
    b2.section_id = s.id
    db.commit()
    row = make_row(db, model, "beam", scope={"element_ids": [str(model.el["B1"]), str(model.el["B2"])]})
    ctx = ctx_for(db, row)
    unit = adapter_for("beam").plan(ctx)[0]
    with pytest.raises(AdapterError, match="cambia de sección"):
        adapter_for("beam").build(ctx, unit)


# --------------------------------------------------------------------------- columnas


def test_column_adapter_geometry_clear_height_and_signs(db, model):
    row = make_row(db, model, "column", scope={"element_ids": [str(model.el["C1"])]})
    ctx = ctx_for(db, row)
    ad = adapter_for("column")
    (unit,) = ad.plan(ctx)
    built = ad.build(ctx, unit)
    g = built.inp.geometry
    # t2 (Width, eje 3) = 400 mm = dimensión x; t3 (Depth, eje 2) = 500 mm = dimensión y
    assert (g.t2_mm, g.t3_mm) == (400.0, 500.0)
    # ln = 3.0 m − 0.5 m (viga B1 que llega al nudo superior)
    assert g.clear_height_mm == 2500.0 and g.story == "P1"
    d = _by(built.demands, GRAV, 0.0)
    assert d.P == 900.0  # P_ETABS = −900 (compresión) ⇒ +900
    assert (d.M2, d.M3, d.V2, d.V3) == (10.0, 25.0, 12.0, -6.0)
    top = _by(built.demands, SEIS, 3.0)
    assert top.M3 == -140.0 and top.seismic
    assert any("3.000 − 0.500" in n for n in built.notes)


def test_column_adapter_level_scope_expands(db, model):
    row = make_row(db, model, "column", scope={"level_id": str(model.level_ids["P1"])})
    units = adapter_for("column").plan(ctx_for(db, row))
    assert sorted(u.key for u in units) == ["column:C1", "column:C2"]


# --------------------------------------------------------------------------- zapatas

FOOT_PARAMS = {
    "soil": {"q_adm_static_kPa": 250.0, "gamma_kN_m3": 18.0, "q_adm_seismic_kPa": 330.0},
    "Df_m": 1.5,
    "service_combos": [SERV, SERV_S],
    "factored_combos": [GRAV, SEIS],
}


def test_footing_adapter_base_columns_and_actions(db, model):
    row = make_row(db, model, "footing", params=FOOT_PARAMS)
    ctx = ctx_for(db, row)
    ad = adapter_for("footing")
    units = ad.plan(ctx)
    assert sorted(u.key for u in units) == ["footing:C1", "footing:C2"]
    built = ad.build(ctx, next(u for u in units if u.key == "footing:C1"))
    inp = built.inp
    # θ = 0 (CSI): t3 = 0.50 (eje 2 = X) ⇒ cx; t2 = 0.40 (eje 3 = Y) ⇒ cy
    assert (inp.column.cx_m, inp.column.cy_m) == (0.5, 0.4)
    assert inp.column.clear_height_m == 2.5  # ubica el empalme dovela–columna (DES/DMO)
    assert inp.service_combos == (SERV, SERV_S) and inp.factored_combos == (GRAV, SEIS)
    assert inp.soil.q_adm_static_kPa == 250.0 and inp.Df_m == 1.5
    assert all(d.station_m == 0.0 for d in built.demands.demands)  # solo la base
    assert len(built.demands.demands) == 4
    d = _by(built.demands, SERV_S, 0.0)
    # acciones de la columna sobre la zapata: P = −P_ETABS; Mx = M2, My = M3; Vx = V2, Vy = V3
    assert (d.P, d.M2, d.M3, d.V2, d.V3) == (560.0, 40.0, 95.0, 55.0, -20.0)
    assert d.seismic and not _by(built.demands, SERV, 0.0).seismic


def test_footing_adapter_requires_soil_params(db, model):
    row = make_row(db, model, "footing", params={})
    ctx = ctx_for(db, row)
    unit = adapter_for("footing").plan(ctx)[0]
    with pytest.raises(AdapterError, match="soil"):
        adapter_for("footing").build(ctx, unit)


# --------------------------------------------------------------------------- muros

WALL_DEMANDS = [
    {"combo": SEIS, "story": "P1", "location": "bottom", "P": 1200.0, "V2": 450.0, "M3": 2600.0, "seismic": True},
    {"combo": SEIS, "story": "P1", "location": "top", "P": 1100.0, "V2": 450.0, "M3": 1300.0, "seismic": True},
    {"combo": SEIS, "story": "P2", "location": "bottom", "P": 600.0, "V2": 250.0, "M3": 1200.0, "seismic": True},
    {"combo": SEIS, "story": "P2", "location": "top", "P": 500.0, "V2": 250.0, "M3": 200.0, "seismic": True},
    {"combo": GRAV, "story": "P1", "location": "bottom", "P": 1500.0},
    {"combo": GRAV, "story": "P2", "location": "bottom", "P": 750.0},
]


def test_wall_adapter_sections_and_total_height(db, model):
    row = make_row(db, model, "wall", scope={"level_id": str(model.level_ids["P1"])},
                   params={"fc_MPa": 28.0, "delta_u_m": 0.03}, manual_demands=WALL_DEMANDS)
    ctx = ctx_for(db, row)
    ad = adapter_for("wall")
    (unit,) = ad.plan(ctx)
    assert unit.key == "wall:PM1" and len(unit.element_ids) == 2  # el pier completo, no solo el nivel
    built = ad.build(ctx, unit)
    inp = built.inp
    assert [s.story for s in inp.sections] == ["P1", "P2"]
    s0 = inp.sections[0]
    assert (s0.tw_mm, s0.lw_mm, s0.z_bot_m, s0.z_top_m) == (200.0, 3000.0, 0.0, 3.0)
    assert inp.hw_m == 6.0  # altura total del muro, no la del piso
    assert inp.delta_u_m == 0.03
    assert type(built.demands.demands[0]).__name__ == "WallDemand"


def test_wall_adapter_without_demands_is_explicit_error(db, model):
    row = make_row(db, model, "wall", params={"fc_MPa": 28.0})
    ctx = ctx_for(db, row)
    unit = adapter_for("wall").plan(ctx)[0]
    with pytest.raises(AdapterError, match="Pier Forces"):
        adapter_for("wall").build(ctx, unit)


def test_input_overrides_are_merged(db, model):
    row = make_row(db, model, "column", scope={"element_ids": [str(model.el["C1"])]},
                   params={"input_overrides": {"slenderness": {"k3": 0.8}, "geometry": {"label": "X"}}})
    ctx = ctx_for(db, row)
    unit = adapter_for("column").plan(ctx)[0]
    inp = adapter_for("column").build(ctx, unit).inp
    assert inp.slenderness.k3 == 0.8 and inp.geometry.label == "X" and inp.geometry.t2_mm == 400.0


def test_manual_adapter_for_types_without_model_adapter(db, model):
    row = make_row(db, model, "stair", manual_input=STAIR_JSON, revision=False, dissipation=Dissipation.DMO.value)
    ctx = ctx_for(db, row)
    ad = adapter_for("stair", manual=True)
    assert ad.source == "manual"
    (unit,) = ad.plan(ctx)
    built = ad.build(ctx, unit)
    assert built.inp.geometry.n_steps == 10 and built.demands is None
