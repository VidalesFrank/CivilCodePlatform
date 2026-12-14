"""Datos de referencia NSR-10: Apéndice A-4 (municipios) y coeficientes del Capítulo A.2."""

from __future__ import annotations

import pytest

from civilcode_api.reference import municipios
from civilcode_api.reference.nsr10_a2 import (
    TABLA_FA,
    TABLA_FV,
    PerfilFError,
    coeficiente_importancia,
    disipacion_sugerida,
    fa,
    fv,
    zona_amenaza,
)

# =============================================================================== Apéndice A-4


def test_municipios_cuenta_y_unicidad():
    rows = municipios.all_municipios()
    # Colombia: 1.102 municipios + Bogotá D. C. + áreas no municipalizadas listadas en A-4.
    assert 1100 <= len(rows) <= 1125
    codes = [m.codigo for m in rows]
    assert len(set(codes)) == len(codes)
    assert len({m.departamento for m in rows}) == 33  # 32 departamentos + Distrito Capital


def test_municipios_rangos_y_coherencia():
    for m in municipios.all_municipios():
        assert len(m.codigo) == 5 and m.codigo.isdigit()
        assert 0.05 <= m.Aa <= 0.50 and 0.05 <= m.Av <= 0.50, m
        assert 0.01 <= m.Ad <= m.Ae <= 0.40, m
        # A.2.3: la zona del apéndice corresponde a Aa y Av.
        assert zona_amenaza(m.Aa, m.Av) == m.zona, m


def test_departamentos_con_un_prefijo_divipola():
    prefijos: dict[str, set[str]] = {}
    for m in municipios.all_municipios():
        prefijos.setdefault(m.departamento, set()).add(m.codigo[:2])
    assert all(len(p) == 1 for p in prefijos.values()), prefijos


@pytest.mark.parametrize(
    ("codigo", "nombre", "Aa", "Av", "Ae", "Ad", "zona"),
    [
        # Aa, Av y zona: hoja de la empresa (AjusteFHE_V02.xlsx, decisión del ingeniero 2026-12-14).
        # Ae y Ad: Apéndice A-4 (PDF oficial, págs. A-153 a A-174).
        ("11001", "Bogotá D. C.", 0.15, 0.20, 0.13, 0.06, "intermedia"),
        ("05001", "Medellín", 0.15, 0.20, 0.13, 0.07, "intermedia"),
        ("76001", "Cali", 0.25, 0.25, 0.15, 0.09, "alta"),
        ("54001", "Cúcuta", 0.35, 0.30, 0.25, 0.10, "alta"),  # A-4: Av = 0.25
        ("08001", "Barranquilla", 0.10, 0.10, 0.05, 0.03, "baja"),
        ("68001", "Bucaramanga", 0.25, 0.25, 0.15, 0.09, "alta"),
        ("50001", "Villavicencio", 0.35, 0.30, 0.20, 0.07, "alta"),  # A-4: Aa = 0.25
        ("23001", "Montería", 0.10, 0.15, None, None, "intermedia"),  # A-4: Av = 0.20
        ("52835", "Tumaco", 0.45, 0.40, 0.16, 0.08, "alta"),
        ("91001", "Leticia", 0.05, 0.05, 0.04, 0.02, "baja"),
        ("27001", "Quibdó", 0.35, 0.35, 0.25, 0.13, "alta"),
        ("18150", "Cartagena del Chairá", 0.05, 0.05, None, None, "baja"),  # A-4: Av = 0.15
    ],
)
def test_ciudades_verificadas(codigo, nombre, Aa, Av, Ae, Ad, zona):  # noqa: N803
    m = municipios.get(codigo)
    assert m is not None and m.municipio == nombre
    assert (m.Aa, m.Av, m.zona) == (Aa, Av, zona)
    if Ae is not None:
        assert (m.Ae, m.Ad) == (Ae, Ad)


def test_diferencias_con_apendice_a4_documentadas():
    difs = {d["codigo"]: d for d in municipios.source_notes()["diferencias_apendice_A4"]}
    assert len(difs) == 29
    assert {"23001", "50001", "54001"} <= set(difs)  # coinciden con la Tabla A.2.3-2
    assert municipios.a4_difference("54001") == {"Aa": 0.35, "Av": 0.25, "zona": "alta"}
    assert municipios.a4_difference("05001") is None
    # Códigos DIVIPOLA errados en la hoja, corregidos al aplicar.
    assert municipios.get("68820").municipio.startswith("Tona")
    assert municipios.get("76122").municipio == "Caicedonia"


def test_busqueda():
    assert municipios.search("bogota")[0].codigo == "11001"
    assert municipios.search("CUCUTA")[0].codigo == "54001"
    armenias = {m.departamento for m in municipios.search("armenia")}
    assert {"Quindío", "Antioquia"} <= armenias
    assert municipios.search("armenia, quindio")[0].codigo == "63001"
    assert municipios.search("armenia", departamento="Antioquia")[0].codigo == "05059"
    assert [m.codigo for m in municipios.search("0500")][:1] == ["05001"]
    assert municipios.search("") == []
    assert municipios.search("zzzz") == []


# =============================================================================== Capítulo A.2


def test_fa_valores_de_tabla():
    """Tabla A.2.4-3 en las columnas exactas (Aa ≤ 0.1, 0.2, 0.3, 0.4, ≥ 0.5)."""
    assert [fa("D", a) for a in (0.1, 0.2, 0.3, 0.4, 0.5)] == [1.6, 1.4, 1.2, 1.1, 1.0]
    assert [fa("E", a) for a in (0.1, 0.2, 0.3, 0.4, 0.5)] == [2.5, 1.7, 1.2, 0.9, 0.9]
    assert fa("A", 0.25) == 0.8 and fa("B", 0.45) == 1.0
    assert fa("C", 0.3) == 1.1


def test_fv_valores_de_tabla():
    """Tabla A.2.4-4."""
    assert [fv("C", a) for a in (0.1, 0.2, 0.3, 0.4, 0.5)] == [1.7, 1.6, 1.5, 1.4, 1.3]
    assert [fv("D", a) for a in (0.1, 0.2, 0.3, 0.4, 0.5)] == [2.4, 2.0, 1.8, 1.6, 1.5]
    assert [fv("E", a) for a in (0.1, 0.2, 0.3, 0.4, 0.5)] == [3.5, 3.2, 2.8, 2.4, 2.4]


def test_fa_fv_interpolacion_y_extremos():
    """A.2.4.5.5 / A.2.4.5.6: interpolación lineal en Aa / Av entre valores del mismo perfil."""
    assert fa("D", 0.15) == pytest.approx(1.5)
    assert fa("D", 0.25) == pytest.approx(1.3)
    assert fa("E", 0.15) == pytest.approx(2.1)
    assert fv("D", 0.25) == pytest.approx(1.9)
    assert fv("E", 0.35) == pytest.approx(2.6)
    assert fv("C", 0.45) == pytest.approx(1.35)
    # Fuera del rango tabulado se usa la columna extrema (≤ 0.1 y ≥ 0.5).
    assert fa("E", 0.05) == 2.5 and fv("D", 0.05) == 2.4
    assert fa("D", 0.6) == 1.0 and fv("E", 0.6) == 2.4


def test_perfil_f_y_errores():
    with pytest.raises(PerfilFError, match="A.2.10"):
        fa("F", 0.2)
    with pytest.raises(PerfilFError):
        fv("F", 0.2)
    with pytest.raises(ValueError):
        fa("G", 0.2)
    with pytest.raises(ValueError):
        fv("C", 0.0)
    assert set(TABLA_FA) == set(TABLA_FV) == {"A", "B", "C", "D", "E"}


def test_coeficiente_importancia():
    """Tabla A.2.5-1."""
    assert [coeficiente_importancia(g) for g in ("IV", "III", "II", "I")] == [1.50, 1.25, 1.10, 1.00]
    with pytest.raises(ValueError):
        coeficiente_importancia("V")


def test_zona_y_disipacion():
    """A.2.3: baja Aa y Av ≤ 0.10; alta Aa o Av > 0.20; intermedia en otro caso."""
    assert zona_amenaza(0.10, 0.10) == "baja"
    assert zona_amenaza(0.10, 0.15) == "intermedia"
    assert zona_amenaza(0.20, 0.20) == "intermedia"
    assert zona_amenaza(0.15, 0.25) == "alta"
    assert [disipacion_sugerida(z) for z in ("alta", "intermedia", "baja")] == ["DES", "DMO", "DMI"]
