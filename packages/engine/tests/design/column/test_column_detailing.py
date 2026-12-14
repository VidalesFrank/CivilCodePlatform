"""Traslapos, ALR, cuantías y registro del módulo."""

import pytest

import engine.design.column as column
from engine.design import Demand, DemandSet, DesignOptions, Dissipation, ElementType, get
from engine.design.column import ColumnGeometry, ColumnInput, ColumnReinforcement, LongitudinalBars, TransverseBars
from engine.design.common import Materials

M28 = Materials(fc_MPa=28.0)
LB = LongitudinalBars("#6", n_x=3, n_y=4)  # 10#6, Ast = 2 840 mm²
TB = TransverseBars("#3", 100, 100, legs_x=3, legs_y=2)


def _by_id(res, cid):
    return next(c for c in res.checks if c.id == cid)


def _res(ln=2600, P=1500, dis=Dissipation.DES, company=None):
    geom = ColumnGeometry.rect(400, 600, ln)
    opts = DesignOptions(dissipation=dis, company=company or {})
    return get("column").check(ColumnInput(geom, M28), ColumnReinforcement(LB, TB),
                               DemandSet((Demand("G", 0, P, M3=50),)), opts)


def test_registro():
    assert get("column") is column.MODULE
    assert get(ElementType.COLUMN).version == column.MODULE_VERSION


def test_traslapo_des_mitad_central():
    """#6, f'c 28, fy 420; 10#6 con #3, rec. libre 40 ⇒ eje de barra a 59.05 mm, paso mínimo 140.95 mm.
    C.12.2.2 (favorable): ld = 420/(2.1·√28)·19.1 = 721.9 mm.
    C.12.2.3: cb = min(59.05, 140.95/2) = 59.05 mm; Ktr = 40·Atr/(s·n) en el traslapo (s = s_lo = 100):
      cara x: 40·(2·71)/(100·3) = 18.93; cara y: 40·(3·71)/(100·4) = 21.3 ⇒ Ktr = 18.93 mm;
      (cb + Ktr)/db = 78.0/19.1 = 4.08 → 2.5; ψs = 0.8 (#6):
      ld = 420/(1.1·√28)·(0.8/2.5)·19.1 = 441.0 mm ⇒ gobierna (menor; ambos métodos permitidos).
    Clase B: ls = 1.3·441.0 = 573.3 mm (C.12.15.1).
    DES ln = 2 600: zona [650, 1 950] (C.21.6.3.2) = 1 300 mm ⇒ C/D = 1300/573.3 = 2.268;
    centrado: inicio = 1 300 − 286.6 = 1 013.4 mm sobre la losa."""
    res = _res()
    sp = res.reinforcement.splice
    assert sp.length_mm == pytest.approx(573.31, rel=1e-4)
    assert (sp.zone_start_mm, sp.zone_end_mm) == (650.0, 1950.0)
    assert sp.start_mm == pytest.approx(1013.35, rel=1e-4)
    assert _by_id(res, "col.splice.fit").value == pytest.approx(1300 / 573.31, rel=1e-4)


def test_traslapo_no_cabe_en_columna_corta():
    """ln = 1 000: mitad central = 500 mm < 573.3 mm ⇒ falla (requiere empalme mecánico)."""
    assert not _by_id(_res(ln=1000), "col.splice.fit").passes


def test_alr_es_ratio_de_empresa():
    """ALR = 1 500e3/(28·240 000) = 0.2232 (R4 de la metodología). Límite 0.30 por defecto."""
    c = _by_id(_res(), "col.alr")
    assert c.kind == "ratio"
    assert c.value == pytest.approx(0.22321, rel=1e-4)
    assert c.passes
    assert not _by_id(_res(company={"alr_limit": 0.20}), "col.alr").passes


def test_cuantias():
    """ρ = 2 840/240 000 = 0.01183: cumple 1 %–4 % (C.21.6.3.1)."""
    res = _res()
    assert _by_id(res, "col.rho.min").value == pytest.approx(0.011833 / 0.01, rel=1e-4)
    assert _by_id(res, "col.rho.max").value == pytest.approx(0.011833, rel=1e-4)
    assert _by_id(res, "col.rho.max").clause == "C.21.6.3.1"
