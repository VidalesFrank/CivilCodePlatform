"""Ejes locales de frames ETABS: convención CSI y transporte del ángulo en el import.

Convención (CSI Analysis Reference Manual, Frame Element → "Local Coordinate System" y
"Section Properties"; ETABS → Assign > Frame > Local Axes):
  - θ rota los ejes 2 y 3 alrededor del eje 1; positivo = antihorario con el eje +1 hacia el
    observador. En verticales, θ es el ángulo entre el eje 2 y +X.
  - El eje 2 va a lo largo de la dimensión mayor (depth, t3) y el 3 a lo largo de la menor
    (width, t2).
"""

from __future__ import annotations

import math

import pandas as pd
import pytest
from openpyxl import Workbook

from engine.building.e2k_parser import E2KParser
from engine.building.etabs_adapter import adapt_e23_to_e17
from engine.building.linear.model_builder import CanonicalModelBuilder
from engine.building.local_axes import (
    column_local_to_global,
    column_plan_axes,
    column_plan_extents,
    frame_local_axes,
    is_orthogonal,
    normalize_angle_deg,
)

C30, S30 = math.sqrt(3) / 2, 0.5


# --------------------------------------------------------------------------- helpers puros


def test_normalize_and_orthogonal():
    assert normalize_angle_deg(None) == 0.0
    assert normalize_angle_deg(float("nan")) == 0.0
    assert normalize_angle_deg("x") == 0.0
    assert normalize_angle_deg(-90) == 270.0
    assert normalize_angle_deg(450) == 90.0
    assert normalize_angle_deg(360) == 0.0
    assert all(is_orthogonal(a) for a in (0, 90, 180, 270, -90, 360))
    assert not is_orthogonal(30) and not is_orthogonal(45)


def test_column_axes_in_plan_by_hand():
    # θ = 0: e2 = +X, e3 = +Y; θ = 90: e2 = +Y, e3 = −X; θ = 180: e2 = −X, e3 = −Y
    assert column_plan_axes(0) == ((1.0, 0.0), (-0.0, 1.0))
    assert column_plan_axes(90) == ((0.0, 1.0), (-1.0, 0.0))
    assert column_plan_axes(180) == ((-1.0, 0.0), (-0.0, -1.0))
    (e2x, e2y), (e3x, e3y) = column_plan_axes(30)
    assert (e2x, e2y, e3x, e3y) == pytest.approx((C30, S30, -S30, C30))


def test_frame_local_axes_vertical_and_horizontal():
    # Columna de abajo hacia arriba: 1 = +Z, 2 = +X, 3 = +Y (θ = 0); θ = 90: 2 = +Y, 3 = −X
    e1, e2, e3 = frame_local_axes((0, 0, 0), (0, 0, 3), 0)
    assert e1 == pytest.approx((0, 0, 1)) and e2 == pytest.approx((1, 0, 0)) and e3 == pytest.approx((0, 1, 0))
    _, e2, e3 = frame_local_axes((0, 0, 0), (0, 0, 3), 90)
    assert e2 == pytest.approx((0, 1, 0)) and e3 == pytest.approx((-1, 0, 0))
    # Viga en +X: 1 = +X, 2 = +Z (hacia arriba), 3 = 1 × 2 = −Y
    e1, e2, e3 = frame_local_axes((0, 0, 3), (6, 0, 3), 0)
    assert e1 == pytest.approx((1, 0, 0)) and e2 == pytest.approx((0, 0, 1)) and e3 == pytest.approx((0, -1, 0))
    # θ = 180 en la viga: eje 2 hacia abajo
    _, e2, _ = frame_local_axes((0, 0, 3), (6, 0, 3), 180)
    assert e2 == pytest.approx((0, 0, -1))


@pytest.mark.parametrize(
    ("theta", "expected"),
    [
        # (M2, M3) = (40, 95) → (Mx, My) = (M2·c − M3·s, M2·s + M3·c)
        (0, (40.0, 95.0)),
        (90, (-95.0, 40.0)),
        (180, (-40.0, -95.0)),
        (270, (95.0, -40.0)),
        (30, (40 * C30 - 95 * S30, 40 * S30 + 95 * C30)),  # (−12.858984, 102.272413)
    ],
)
def test_local_to_global_by_hand(theta, expected):
    mx, my = column_local_to_global(theta, 40.0, 95.0)
    assert (mx, my) == pytest.approx(expected, abs=1e-9)
    assert math.hypot(mx, my) == pytest.approx(math.hypot(40.0, 95.0))  # la rotación conserva |M|


def test_local_to_global_30_numbers():
    assert column_local_to_global(30, 40.0, 95.0) == pytest.approx((-12.858984, 102.272413), abs=1e-6)
    assert column_local_to_global(30, 55.0, -20.0) == pytest.approx((57.631397, 10.179492), abs=1e-6)


@pytest.mark.parametrize(
    ("theta", "expected"),
    [(0, (0.5, 0.4)), (90, (0.4, 0.5)), (180, (0.5, 0.4)), (270, (0.4, 0.5)),
     (30, (0.5 * C30 + 0.4 * S30, 0.5 * S30 + 0.4 * C30))],  # caja envolvente (0.633013, 0.596410)
)
def test_plan_extents_t3_along_axis2(theta, expected):
    # t2 = 0.40 (Width, eje 3), t3 = 0.50 (Depth, eje 2)
    assert column_plan_extents(0.4, 0.5, theta) == pytest.approx(expected)


# --------------------------------------------------------------------------- import


E2K = """$ PROGRAM INFORMATION
  PROGRAM  "ETABS"  VERSION "21.0.0"
$ STORIES - IN SEQUENCE FROM TOP
  STORY "S2"  HEIGHT 3
  STORY "S1"  HEIGHT 3
  STORY "Base"  ELEV 0
$ MATERIAL PROPERTIES
  MATERIAL  "C28"  TYPE "Concrete"  WEIGHTPERVOLUME 24
  MATERIAL  "C28"  SYMTYPE "Isotropic"  E 24870000  U 0.2  FC 28000
$ FRAME SECTIONS
  FRAMESECTION  "C40x50"  MATERIAL "C28"  SHAPE "Concrete Rectangular"  D 0.5  B 0.4
  FRAMESECTION  "V30x50"  MATERIAL "C28"  SHAPE "Concrete Rectangular"  D 0.5  B 0.3
$ POINT COORDINATES
  POINT "1"  0 0
  POINT "2"  6 0
$ LINE CONNECTIVITIES
  LINE  "C1"  COLUMN  "1"  "1"  1
  LINE  "C2"  COLUMN  "2"  "2"  1
  LINE  "B1"  BEAM  "1"  "2"  0
$ LINE ASSIGNS
  LINEASSIGN  "C1"  "S1"  SECTION "C40x50"  RIGIDZONE 0.75 CARDINALPT 5  ANG  90 MINNUMSTA 3 AUTOMESH "YES"
  LINEASSIGN  "C1"  "S2"  SECTION "C40x50"  ANG  30
  LINEASSIGN  "C2"  "S1"  SECTION "C40x50"  RIGIDZONE 0.75 MINNUMSTA 3
  LINEASSIGN  "C2"  "S2"  SECTION "C40x50"  ANG=-90
  LINEASSIGN  "B1"  "S1"  SECTION "V30x50"  CARDINALPT 8  MAXSTASPC 0.5
$ END OF MODEL FILE
"""


def _read_sheet(path, sheet) -> pd.DataFrame:
    """Lectura con el convenio del import (fila TABLE, encabezados, fila de unidades)."""
    df = pd.read_excel(path, sheet_name=sheet, skiprows=1, header=0)
    return df.iloc[1:].reset_index(drop=True)


def test_e2k_parser_reads_ang_and_writes_local_axes_sheet(tmp_path):
    src = tmp_path / "m.e2k"
    src.write_text(E2K, encoding="latin-1")
    p = E2KParser(str(src))
    p.parse()
    assert p.line_assigns[("C1", "S1")]["angle"] == 90.0
    assert p.line_assigns[("C1", "S2")]["angle"] == 30.0
    assert p.line_assigns[("C2", "S1")]["angle"] == 0.0  # sin ANG ⇒ 0
    assert p.line_assigns[("C2", "S2")]["angle"] == -90.0
    out = tmp_path / "m.xlsx"
    p.write_xlsx(str(out))
    df = _read_sheet(out, "Frame Assignments - Local Axes")
    got = {(r.Story, r.Label): float(r.Angle) for r in df.itertuples()}
    assert got == {("S1", "C1"): 90.0, ("S2", "C1"): 30.0, ("S1", "C2"): 0.0, ("S2", "C2"): -90.0,
                   ("S1", "B1"): 0.0}


def test_e2k_angle_reaches_canonical_frames(tmp_path):
    src = tmp_path / "m.e2k"
    src.write_text(E2K, encoding="latin-1")
    p = E2KParser(str(src))
    p.parse()
    out = tmp_path / "m.xlsx"
    p.write_xlsx(str(out))
    raw = {
        'TABLE:  "OBJECTS AND ELEMENTS - JOINTS"': _read_sheet(out, "Objects and Elements - Joints"),
        'TABLE:  "OBJECTS AND ELEMENTS - FRAMES"': _read_sheet(out, "Objects and Elements - Frames"),
        'TABLE:  "FRAME SECTIONS"': _read_sheet(out, "Frame Sections"),
        'TABLE:  "FRAME ASSIGNMENTS - SECTIONS"': _read_sheet(out, "Frame Assignments - Sections"),
        'TABLE:  "FRAME ASSIGNMENTS - LOCAL AXES"': _read_sheet(out, "Frame Assignments - Local Axes"),
    }
    for k in list(raw):  # el import convierte las columnas id a str
        for c in ("Element Label", "Object Label", "Unique Name", "Label", "Joint I", "Joint J"):
            if c in raw[k].columns:
                raw[k][c] = raw[k][c].map(lambda v: str(int(v)) if isinstance(v, float) else str(v))
    frames = CanonicalModelBuilder(raw)._build_frames({}, None)
    by_obj = {(f["object_label"], f["story"]): f["local_axis_angle_deg"] for f in frames.values()}
    assert by_obj == {("C1", "S1"): 90.0, ("C1", "S2"): 30.0, ("C2", "S1"): 0.0, ("C2", "S2"): 270.0,
                      ("B1", "S1"): 0.0}


def _frames_df(rows):
    return pd.DataFrame(rows, columns=["Story", "Element Label", "Object Type", "Object Label", "Joint I", "Joint J"])


def test_builder_lookup_prefers_story_label_over_unique_name():
    # E23 adaptado: "Unique Name" es un id interno que puede coincidir con Element Labels de OTROS frames.
    frames = _frames_df([["S1", "10", "Column", "C1", "1", "2"], ["S2", "11", "Column", "C1", "2", "3"],
                         ["S1", "12", "Column", "C7", "4", "5"]])
    axes = pd.DataFrame([["S1", "C1", "11", 90.0], ["S2", "C1", "10", 0.0]],
                        columns=["Story", "Label", "Unique Name", "Angle"])
    raw = {'TABLE:  "OBJECTS AND ELEMENTS - FRAMES"': frames, 'TABLE:  "FRAME ASSIGNMENTS - LOCAL AXES"': axes}
    fr = CanonicalModelBuilder(raw)._build_frames({}, None)
    assert fr["10"]["local_axis_angle_deg"] == 90.0
    assert fr["11"]["local_axis_angle_deg"] == 0.0
    assert fr["12"]["local_axis_angle_deg"] == 0.0  # sin fila ⇒ 0


def test_builder_without_local_axes_table_defaults_to_zero():
    frames = _frames_df([["S1", "10", "Column", "C1", "1", "2"]])
    fr = CanonicalModelBuilder({'TABLE:  "OBJECTS AND ELEMENTS - FRAMES"': frames})._build_frames({}, None)
    assert fr["10"]["local_axis_angle_deg"] == 0.0


def _ws(wb, name, cols, units, rows):
    ws = wb.create_sheet(name)
    ws.append([f'TABLE:  "{name.upper()}"'])
    ws.append(cols)
    ws.append(units)
    for r in rows:
        ws.append(r)


def test_e23_adapter_keeps_angle(tmp_path):
    wb = Workbook()
    wb.remove(wb.active)
    _ws(wb, "Frame Assigns - Local Axes", ["Story", "Label", "UniqueName", "Angle", "MirrorAbt2", "MirrorAbt3"],
        [None, None, None, "deg", None, None], [["S1", "C1", 3, 90, "No", "No"], ["S1", "B1", 7, 0, "No", "No"]])
    _ws(wb, "Frame Assigns - Summary", ["Story", "Label", "UniqueName", "Design Type"], [None] * 4,
        [["S1", "C1", 3, "Column"], ["S1", "B1", 7, "Beam"]])
    src, out = tmp_path / "e23.xlsx", tmp_path / "e17.xlsx"
    wb.save(src)
    adapt_e23_to_e17(str(src), str(out))
    df = _read_sheet(out, "Frame Assignments - Local Axes")
    got = {(r["Story"], r["Label"]): float(r["Angle"]) for _, r in df.iterrows()}
    assert got == {("S1", "C1"): 90.0, ("S1", "B1"): 0.0}
    frames = _frames_df([["S1", "1", "Column", "C1", "1", "2"]])
    raw = {'TABLE:  "OBJECTS AND ELEMENTS - FRAMES"': frames, 'TABLE:  "FRAME ASSIGNMENTS - LOCAL AXES"': df}
    assert CanonicalModelBuilder(raw)._build_frames({}, None)["1"]["local_axis_angle_deg"] == 90.0
