"""Serialización motor ⇄ JSON y catálogo de tipos (sin BD)."""

from __future__ import annotations

import json
import math

import pytest

from civilcode_api.engine_bridge.catalog import build_demands, build_options, decode_variant, get_spec, list_specs
from civilcode_api.engine_bridge.serialization import DecodeError, from_jsonable, result_to_json, to_jsonable
from engine.design import Check, Demand, DemandSet, DesignOptions, DesignResult, Dissipation, ElementType, TraceStep
from engine.design.beam import BeamInput, BeamReinforcement, FaceBars, SpanReinforcement, StirrupZone
from engine.design.column import ColumnInput
from engine.design.column.inputs import ColumnGeometry, ColumnReinforcement, LongitudinalBars, TransverseBars
from engine.design.common.materials import Materials
from engine.design.stair.inputs import StairGeometry, StairInput, StairLoads
from engine.design.wall import WallDemand

STAIR_JSON = {
    "materials": {"fc_MPa": 21.0},
    "geometry": {"tread_m": 0.28, "riser_m": 0.175, "n_steps": 10, "landing_top_m": 1.2},
    "loads": {"finish_kN_m2": 1.5, "live_kN_m2": 3.0},
}


def _roundtrip(obj):
    data = json.loads(json.dumps(to_jsonable(obj)))  # debe ser JSON puro
    return from_jsonable(type(obj), data)


def test_roundtrip_column_input_and_reinforcement():
    inp = ColumnInput(ColumnGeometry.rect(400, 500, 2500, label="C1", story="P1"), Materials(28.0))
    assert _roundtrip(inp) == inp
    reinf = ColumnReinforcement(LongitudinalBars("#6", n_x=3, n_y=4), TransverseBars("#4", 100, 150, 3, 4))
    assert _roundtrip(reinf) == reinf


def test_roundtrip_beam_reinforcement_with_literal_mapping_keys():
    fb = FaceBars((("#5", 3), ("#6", 1)))
    sz = StirrupZone("#3", 2, 100.0, 12)
    sr = SpanReinforcement("V1", {"I": fb, "C": FaceBars.of("#5", 2), "J": fb}, {"I": fb, "C": fb, "J": fb},
                           FaceBars.of("#5", 2), FaceBars.of("#5", 2), {"I": sz, "C": sz, "J": sz})
    r = BeamReinforcement((sr,))
    back = _roundtrip(r)
    assert back == r
    assert isinstance(back.spans, tuple) and isinstance(back.spans[0].top["I"].bars, tuple)


def test_roundtrip_wall_demand_subclass_and_enums():
    d = WallDemand("E", 0.0, P=100.0, M3=20.0, seismic=True, story="P1", location="bottom")
    assert _roundtrip(d) == d
    opts = DesignOptions(Dissipation.DMO, allowed_bars=("#4", "#5"))
    assert _roundtrip(opts) == opts
    assert to_jsonable(opts)["dissipation"] == "DMO"


def test_non_finite_floats():
    c = Check("x", "C.1", "d", "cd", math.inf, 0.9, True)
    data = to_jsonable(c)
    assert data["value"] == "Infinity"
    assert from_jsonable(Check, data).value == math.inf
    assert to_jsonable(float("nan")) is None


def test_strict_decoding_reports_path():
    with pytest.raises(DecodeError) as e:
        from_jsonable(ColumnInput, {"geometry": {"shape": "rect", "clear_height_mm": 2500, "t2_mm": 400,
                                                 "t3_mm": 500, "typo": 1}, "materials": {"fc_MPa": 28}})
    assert "geometry" in str(e.value) and "typo" in str(e.value)
    with pytest.raises(DecodeError):
        from_jsonable(ColumnInput, {"geometry": {"shape": "hex", "clear_height_mm": 1}, "materials": {"fc_MPa": 28}})
    with pytest.raises(DecodeError):  # validación del propio dataclass (__post_init__)
        from_jsonable(Materials, {"fc_MPa": 5})


def test_result_to_json_has_governing_and_type():
    ch = (Check("a", "C.9", "flexión", "cd", 1.2, 0.9, True, governing_combo="X"),
          Check("b", "C.11", "cortante", "cd", 0.95, 0.9, True))
    res = DesignResult(ElementType.COLUMN, "0.1.0", "ok", ch,
                       ColumnReinforcement(LongitudinalBars("#5", 3, 3), TransverseBars("#3", 100, 150)),
                       ("aviso",), (TraceStep("t", "C.1", "a=b", "1"),))
    j = json.loads(json.dumps(result_to_json(res)))
    assert j["governing"]["id"] == "b"
    assert j["reinforcement_type"] == "ColumnReinforcement"
    spec = get_spec("column")
    back = decode_variant(spec.reinforcement_variants, {"variant": j["reinforcement_type"], **j["reinforcement"]}, "r")
    assert back == res.reinforcement


def test_catalog_lists_all_registered_types():
    types = {s.element_type for s in list_specs()}
    assert {"beam", "column", "wall", "footing", "pier", "pile_cap", "joist", "slab", "stair", "grade_beam",
            "retaining_wall", "basement_wall", "nonstructural_wall"} <= types
    assert get_spec("wall").demand_cls is WallDemand
    assert set(get_spec("slab").input_variants) == {"OneWaySlabInput", "TwoWaySlabInput"}
    assert get_spec("beam").input_variants == {"BeamInput": BeamInput}
    assert get_spec("stair").demands_required is False


def test_decode_variant_and_demands_and_options():
    spec = get_spec("stair")
    inp = decode_variant(spec.input_variants, STAIR_JSON, "input")
    assert inp == StairInput(Materials(21.0), StairGeometry(0.28, 0.175, 10, landing_top_m=1.2), StairLoads(1.5, 3.0))
    ds = build_demands(Demand, [{"combo": "U", "P": 10, "M3": 5}])
    assert ds == DemandSet((Demand("U", P=10.0, M3=5.0),))
    assert build_options("DMI", {"umbral_cd": 0.95}).dissipation == Dissipation.DMI
    with pytest.raises(DecodeError):
        build_options("XYZ", {})
