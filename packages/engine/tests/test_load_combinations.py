"""Combinaciones del .e2k: lectura y clasificación (valores revisados a mano).

Fixture = sintaxis real de un .e2k de ETABS 23.2 (patrones Dead/Super Dead/Live/Seismic/Wind,
caso espectral, combinaciones anidadas con LOADCOMBO, DESIGN … COMBOTYPE y envolventes).
"""

from __future__ import annotations

from engine.building.e2k_parser import E2KParser
from engine.building.load_combinations import (
    classify_combinations,
    effective_classification,
    parse_load_definitions,
    split_step,
)

E2K = '''$ PROGRAM INFORMATION
  PROGRAM  "ETABS"  VERSION "23.2.0"

$ LOAD PATTERNS
  LOADPATTERN "PesoPropio"  TYPE  "Dead"  SELFWEIGHT  1
  LOADPATTERN "SobreImpuesta"  TYPE  "Super Dead"  SELFWEIGHT  0
  LOADPATTERN "CargaViva"  TYPE  "Live"  SELFWEIGHT  0
  LOADPATTERN "FHEx"  TYPE  "Seismic"  SELFWEIGHT  0
  LOADPATTERN "Wx"  TYPE  "Wind"  SELFWEIGHT  0
  SEISMIC "FHEx"  "User Coefficient"    DIR "X"  ECC 0.05

$ LOAD CASES
  LOADCASE "Modal"  TYPE  "Modal - Eigen"  INITCOND  "PRESET"
  LOADCASE "PesoPropio"  TYPE  "Linear Static"  INITCOND  "PRESET"
  LOADCASE "PesoPropio"  LOADPAT  "PesoPropio"  SF  1
  LOADCASE "SobreImpuesta"  TYPE  "Linear Static"  INITCOND  "PRESET"
  LOADCASE "SobreImpuesta"  LOADPAT  "SobreImpuesta"  SF  1
  LOADCASE "CargaViva"  TYPE  "Linear Static"  INITCOND  "PRESET"
  LOADCASE "CargaViva"  LOADPAT  "CargaViva"  SF  1
  LOADCASE "SX"  TYPE  "Linear Static"  INITCOND  "PRESET"
  LOADCASE "SX"  LOADPAT  "FHEx"  SF  1
  LOADCASE "Wx"  TYPE  "Linear Static"  INITCOND  "PRESET"
  LOADCASE "Wx"  LOADPAT  "Wx"  SF  1
  LOADCASE "SismoX"  TYPE  "Response Spectrum"  MODALCASE  "Modal"
  LOADCASE "SismoX"  ACCEL  "U1"  FUNC  "Espectro"  SF  13.64795

$ LOAD COMBINATIONS
  COMBO "CM"  TYPE "Linear Add"
  COMBO "CM"  LOADCASE "PesoPropio"  SF 1
  COMBO "CM"  LOADCASE "SobreImpuesta"  SF 1
  COMBO "CV"  TYPE "Linear Add"
  COMBO "CV"  LOADCASE "CargaViva"  SF 1
  COMBO "OrtX"  TYPE "Linear Add"
  COMBO "OrtX"  LOADCASE "SismoX"  SF 1
  COMBO "D+L"  TYPE "Linear Add"
  COMBO "D+L"  LOADCOMBO "CM"  SF 1
  COMBO "D+L"  LOADCOMBO "CV"  SF 1
  COMBO "D+0.7E"  TYPE "Linear Add"
  COMBO "D+0.7E"  LOADCOMBO "CM"  SF 1
  COMBO "D+0.7E"  LOADCASE "SX"  SF 0.7
  COMBO "1.2D+1.6L"  TYPE "Linear Add"
  COMBO "1.2D+1.6L"  LOADCOMBO "CM"  SF 1.2
  COMBO "1.2D+1.6L"  LOADCOMBO "CV"  SF 1.6
  COMBO "1.2D+1.0L"  TYPE "Linear Add"
  COMBO "1.2D+1.0L"  LOADCOMBO "CM"  SF 1.2
  COMBO "1.2D+1.0L"  LOADCOMBO "CV"  SF 1
  COMBO "U5"  TYPE "Linear Add"
  COMBO "U5"  LOADCOMBO "1.2D+1.0L"  SF 1
  COMBO "U5"  LOADCOMBO "OrtX"  SF 1
  COMBO "0.9D+E"  TYPE "Linear Add"
  COMBO "0.9D+E"  LOADCOMBO "CM"  SF 0.9
  COMBO "0.9D+E"  LOADCASE "SX"  SF 1
  COMBO "1.0D-Strength"  TYPE "Linear Add"
  COMBO "1.0D-Strength"  DESIGN "Concrete"  COMBOTYPE "Strength"
  COMBO "1.0D-Strength"  LOADCOMBO "CM"  SF 1
  COMBO "1.2D+W"  TYPE "Linear Add"
  COMBO "1.2D+W"  LOADCOMBO "CM"  SF 1.2
  COMBO "1.2D+W"  LOADCASE "Wx"  SF 1
  COMBO "EnvDis"  TYPE "Envelope"
  COMBO "EnvDis"  LOADCOMBO "1.2D+1.6L"  SF 1
  COMBO "EnvDis"  LOADCOMBO "U5"  SF 1
  COMBO "EnvMix"  TYPE "Envelope"
  COMBO "EnvMix"  LOADCOMBO "D+L"  SF 1
  COMBO "EnvMix"  LOADCOMBO "1.2D+1.6L"  SF 1

$ END OF MODEL FILE
'''


def _defs(tmp_path):
    src = tmp_path / "m.e2k"
    src.write_text(E2K, encoding="latin-1")
    p = E2KParser(str(src))
    p.parse()
    return p.load_definitions


def test_parse_patterns_cases_combos(tmp_path):
    d = _defs(tmp_path)
    assert {n: p.kind for n, p in d.patterns.items()} == {
        "PesoPropio": "dead", "SobreImpuesta": "dead", "CargaViva": "live", "FHEx": "seismic", "Wx": "wind"}
    assert d.cases["SismoX"].kind == "response_spectrum"
    assert d.cases["SismoX"].accel == [("U1", 13.64795)]
    assert d.cases["Modal"].kind == "modal"
    assert d.cases["SX"].patterns == {"FHEx": 1.0}
    assert d.combos["U5"].members == [("combo", "1.2D+1.0L", 1.0), ("combo", "OrtX", 1.0)]
    assert d.combos["1.0D-Strength"].design == {"Concrete": "Strength"}
    assert d.combos["EnvDis"].kind == "envelope"


def test_classification_by_hand(tmp_path):
    c = classify_combinations(_defs(tmp_path))
    # CM = PesoPropio + SobreImpuesta (muerta 1.0) → servicio (B.2.3: D)
    assert c["CM"]["role"] == "service" and c["CM"]["dead_factor"] == 1.0
    # CV sola / ortogonal de sismo: sin muerta → auxiliares
    assert c["CV"]["role"] == "component" and not c["CV"]["seismic"]
    assert c["OrtX"]["role"] == "component" and c["OrtX"]["seismic"]  # caso espectral
    assert c["D+L"]["role"] == "service" and c["D+L"]["patterns"] == {
        "PesoPropio": 1.0, "SobreImpuesta": 1.0, "CargaViva": 1.0}
    assert c["D+0.7E"]["role"] == "service" and c["D+0.7E"]["seismic"]
    assert c["D+0.7E"]["patterns"]["FHEx"] == 0.7
    # 1.2·(D) y 1.6·(L) aplanados desde las combinaciones anidadas
    assert c["1.2D+1.6L"]["role"] == "factored"
    assert c["1.2D+1.6L"]["patterns"] == {"PesoPropio": 1.2, "SobreImpuesta": 1.2, "CargaViva": 1.6}
    assert not c["1.2D+1.6L"]["seismic"]
    u5 = c["U5"]
    assert u5["role"] == "factored" and u5["seismic"] and u5["dead_factor"] == 1.2 and u5["live_factor"] == 1.0
    assert u5["dynamic_cases"] == {"SismoX": 1.0}
    assert c["0.9D+E"]["role"] == "factored" and c["0.9D+E"]["seismic"]
    # DESIGN … COMBOTYPE "Strength" manda sobre los factores
    assert c["1.0D-Strength"]["role"] == "factored" and c["1.0D-Strength"]["source"] == "etabs_design"
    assert c["1.2D+W"]["wind"] and not c["1.2D+W"]["seismic"] and c["1.2D+W"]["role"] == "factored"
    env = c["EnvDis"]
    assert env["envelope"] and env["role"] == "factored" and env["seismic"]
    assert c["EnvMix"]["role"] == "mixed" and not c["EnvMix"]["seismic"]


def test_override_and_split_step():
    auto = {"role": "service", "seismic": False}
    eff = effective_classification(auto, {"seismic": True, "role": None})
    assert eff["seismic"] is True and eff["role"] == "service" and eff["overridden"] == ["seismic"]
    assert effective_classification(auto, None)["overridden"] == []
    assert split_step("EnvDis (Max)") == "EnvDis" and split_step("U5") == "U5" and split_step("A (B)") == "A (B)"


def test_old_e2k_without_cases_uses_patterns():
    d = parse_load_definitions({
        "LOAD PATTERNS": ['LOADPATTERN "DEAD"  TYPE  "Dead"', 'LOADPATTERN "EQX"  TYPE  "Quake"'],
        "LOAD COMBINATIONS": ['COMBO "C1"  TYPE "ADD"', 'COMBO "C1"  LOAD "DEAD"  SF 1.2',
                              'COMBO "C1"  LOAD "EQX"  SF 1'],
    })
    c = classify_combinations(d)["C1"]
    assert c["role"] == "factored" and c["seismic"] and c["patterns"] == {"DEAD": 1.2, "EQX": 1.0}
