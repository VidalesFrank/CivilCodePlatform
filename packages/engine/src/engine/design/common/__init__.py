"""Base común de todos los módulos de diseño (ver methodology/00_bases_comunes.md).

Regla: ningún módulo de elemento define su propia tabla de barras, φ, umbral C/D,
longitud de desarrollo ni diagrama de interacción: todo sale de aquí.
"""

from .calc import Calc
from .checks import UMBRAL_CD, cd, cd_check, min_check, ratio_check
from .materials import EPS_CU, ES_MPA, Materials, beta1
from .rebar import BARS, Bar, area_of, bar, bars

__all__ = [
    "BARS",
    "EPS_CU",
    "ES_MPA",
    "UMBRAL_CD",
    "Bar",
    "Calc",
    "Materials",
    "area_of",
    "bar",
    "bars",
    "beta1",
    "cd",
    "cd_check",
    "min_check",
    "ratio_check",
]
