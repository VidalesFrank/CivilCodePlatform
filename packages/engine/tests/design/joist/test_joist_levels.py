"""Nervios — matriz por nivel de disipación (regla 6): DES, DMO y DMI explícitos."""

import pytest

from engine.design import Demand, DemandSet, DesignOptions, Dissipation, get
from engine.design.common import Materials
from engine.design.joist import JoistGeometry, JoistInput, RibSection

M21 = Materials(21, 420)
L = 6.0
STATIONS = sorted({round(0.1 * k, 2) for k in range(61)} | {0.15, 5.85})


def fixed_fixed(combo, w, seismic=False):
    return tuple(Demand(combo, station_m=x, M3=w * x * (L - x) / 2 - w * L**2 / 12, V2=w * (L / 2 - x),
                        seismic=seismic) for x in STATIONS)


DS = DemandSet(fixed_fixed("U", 7.2) + fixed_fixed("D", 4.0) + fixed_fixed("L", 1.5))
DS_SEIS = DemandSet(fixed_fixed("U", 7.2) + fixed_fixed("E", 9.0, seismic=True)
                    + fixed_fixed("D", 4.0) + fixed_fixed("L", 1.5))


def opts(level):
    return DesignOptions(dissipation=level)


def ids(res):
    return {c.id: c for c in res.checks}


# Aligeramiento permanente con loseta de 45 mm: cumple C.8.13 (≥ max(580/20, 45) = 45 mm) pero no
# C.21.11.6 (diafragma DES ≥ 50 mm).
SEC45 = RibSection(0.12, 0.45, 0.045, 0.70, forms="permanent")
INP45 = JoistInput(JoistGeometry(SEC45, L, "both_ends", 0.15, 0.15, cross_rib_clear_spacing_m=3.0), M21,
                   ("U",), "D", "L", partitions="not_damageable")


@pytest.mark.parametrize("level", [Dissipation.DES, Dissipation.DMO, Dissipation.DMI])
def test_JN1_JN2_diafragma_por_nivel(level):
    res = get("joist").design(INP45, DS, opts(level))
    c = ids(res)
    assert c["joist.topping.thickness"].passes  # C.8.13 no varía
    if level == Dissipation.DES:
        assert not c["joist.des.diaphragm.thickness"].passes  # 45 < 50 mm (C.21.11.6)
        assert c["joist.des.diaphragm.reinf"].passes  # 0.0018·1000·45 = 81 mm²/m (C.21.11.7.1)
        assert c["joist.des.diaphragm.s_max"].passes
        assert res.status == "fail"
    else:  # DMO y DMI: C.21.11 no aplica
        assert not any(k.startswith("joist.des.") for k in c)
        assert res.status in ("ok", "warn")


SEC = RibSection(0.15, 0.45, 0.05, 0.70)
GEO_COL = JoistGeometry(SEC, L, "both_ends", 0.15, 0.15, cross_rib_clear_spacing_m=3.0, frames_into_columns=True)


def test_JN3_DES_sin_demanda_sismica_es_error():
    inp = JoistInput(GEO_COL, M21, ("U",), "D", "L", partitions="not_damageable")
    with pytest.raises(ValueError, match="C.21.13"):
        get("joist").design(inp, DS, opts(Dissipation.DES))


def test_JN3_DES_con_demanda_sismica_dos_barras_continuas_y_estribos():
    inp = JoistInput(GEO_COL, M21, ("U", "E"), "D", "L", partitions="not_damageable")
    res = get("joist").design(inp, DS_SEIS, opts(Dissipation.DES))
    rib = res.reinforcement.rib
    assert sum(rib.bottom.values()) >= 2 and rib.top_continuous == 2
    assert sum(rib.top_i.values()) >= 2 and sum(rib.top_j.values()) >= 2
    c = ids(res)
    assert c["joist.des.c21_13.top"].passes and c["joist.des.c21_13.bottom"].passes
    # estribos en toda la luz a s ≤ d/2 (C.21.13.3.1)
    assert rib.stirrups_i is not None and c["joist.des.c21_13.stirrups.i"].passes


def test_JN3_DMO_aviso_y_DMI_sin_requisito():
    inp = JoistInput(GEO_COL, M21, ("U",), "D", "L", partitions="not_damageable")
    r_dmo = get("joist").design(inp, DS, opts(Dissipation.DMO))
    assert any("C.21.3" in w for w in r_dmo.warnings)
    assert r_dmo.reinforcement.rib.top_continuous == 0
    r_dmi = get("joist").design(inp, DS, opts(Dissipation.DMI))
    assert not any("C.21.3" in w for w in r_dmi.warnings)
    assert not any(k.startswith("joist.des.") for k in ids(r_dmi))
