"""Coeficientes del Capítulo A.2 de NSR-10 usados en los datos base del proyecto.

- Zona de amenaza sísmica (A.2.3, Tabla A.2.3-1).
- Fa (Tabla A.2.4-3) y Fv (Tabla A.2.4-4) por tipo de perfil de suelo, con interpolación lineal
  en Aa / Av entre columnas del mismo perfil (A.2.4.5.5 y A.2.4.5.6).
- Coeficiente de importancia I por grupo de uso (Tabla A.2.5-1).
- Capacidad de disipación de energía sugerida por zona (A.3.1.3: mínimos de las Tablas A.3-1 a A.3-4
  para concreto reforzado; el sistema estructural concreto puede exigir más).
"""

from __future__ import annotations

from typing import Literal

PerfilSuelo = Literal["A", "B", "C", "D", "E", "F"]
GrupoUso = Literal["I", "II", "III", "IV"]
Zona = Literal["baja", "intermedia", "alta"]

# Columnas de las tablas A.2.4-3 y A.2.4-4: intensidad ≤ 0.1, 0.2, 0.3, 0.4, ≥ 0.5.
_INTENSIDADES = (0.1, 0.2, 0.3, 0.4, 0.5)

# Tabla A.2.4-3 — Valores del coeficiente Fa, para la zona de periodos cortos del espectro.
TABLA_FA: dict[str, tuple[float, ...]] = {
    "A": (0.8, 0.8, 0.8, 0.8, 0.8),
    "B": (1.0, 1.0, 1.0, 1.0, 1.0),
    "C": (1.2, 1.2, 1.1, 1.0, 1.0),
    "D": (1.6, 1.4, 1.2, 1.1, 1.0),
    "E": (2.5, 1.7, 1.2, 0.9, 0.9),
}

# Tabla A.2.4-4 — Valores del coeficiente Fv, para la zona de períodos intermedios del espectro.
TABLA_FV: dict[str, tuple[float, ...]] = {
    "A": (0.8, 0.8, 0.8, 0.8, 0.8),
    "B": (1.0, 1.0, 1.0, 1.0, 1.0),
    "C": (1.7, 1.6, 1.5, 1.4, 1.3),
    "D": (2.4, 2.0, 1.8, 1.6, 1.5),
    "E": (3.5, 3.2, 2.8, 2.4, 2.4),
}

# Tabla A.2.5-1 — Valores del coeficiente de importancia, I.
TABLA_I: dict[str, float] = {"IV": 1.50, "III": 1.25, "II": 1.10, "I": 1.00}


class PerfilFError(ValueError):
    """Perfil F: Fa y Fv salen de un estudio de respuesta de sitio (A.2.10), no de las tablas."""


def _interp(row: tuple[float, ...], x: float) -> float:
    if x <= _INTENSIDADES[0]:
        return row[0]
    if x >= _INTENSIDADES[-1]:
        return row[-1]
    for i in range(len(_INTENSIDADES) - 1):
        x0, x1 = _INTENSIDADES[i], _INTENSIDADES[i + 1]
        if x0 <= x <= x1:
            return round(row[i] + (row[i + 1] - row[i]) * (x - x0) / (x1 - x0), 4)
    raise AssertionError("inalcanzable")


def _check(perfil: str, a: float, nombre: str) -> None:
    if perfil == "F":
        raise PerfilFError(
            "Perfil de suelo F: debe realizarse una investigación geotécnica particular y un análisis de "
            f"amplificación de onda (A.2.10); {nombre} lo define el estudio de suelos"
        )
    if perfil not in TABLA_FA:
        raise ValueError(f"Perfil de suelo desconocido: {perfil!r} (A–F)")
    if not 0.0 < a <= 1.0:
        raise ValueError(f"Coeficiente de aceleración fuera de rango: {a}")


def fa(perfil: str, Aa: float) -> float:  # noqa: N803
    """Fa — Tabla A.2.4-3, interpolando linealmente en Aa (A.2.4.5.5)."""
    _check(perfil, Aa, "Fa")
    return _interp(TABLA_FA[perfil], Aa)


def fv(perfil: str, Av: float) -> float:  # noqa: N803
    """Fv — Tabla A.2.4-4, interpolando linealmente en Av (A.2.4.5.6)."""
    _check(perfil, Av, "Fv")
    return _interp(TABLA_FV[perfil], Av)


def coeficiente_importancia(grupo_uso: str) -> float:
    """I — Tabla A.2.5-1."""
    try:
        return TABLA_I[grupo_uso]
    except KeyError:
        raise ValueError(f"Grupo de uso desconocido: {grupo_uso!r} (I, II, III o IV)") from None


def zona_amenaza(Aa: float, Av: float) -> Zona:  # noqa: N803
    """A.2.3 / Tabla A.2.3-1: baja si Aa y Av ≤ 0.10; alta si Aa o Av > 0.20; si no, intermedia."""
    eps = 1e-9
    if Aa > 0.20 + eps or Av > 0.20 + eps:
        return "alta"
    if Aa <= 0.10 + eps and Av <= 0.10 + eps:
        return "baja"
    return "intermedia"


# A.3.1.3 (Tablas A.3-1 a A.3-4): mínimo usual para sistemas de concreto reforzado.
DISIPACION_MINIMA: dict[str, str] = {"alta": "DES", "intermedia": "DMO", "baja": "DMI"}


def disipacion_sugerida(zona: str) -> str:
    return DISIPACION_MINIMA[zona]
