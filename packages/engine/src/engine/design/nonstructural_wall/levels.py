"""Matriz de requisitos por nivel — muros no estructurales (07_no_estructurales.md §12).

Dos ejes, ambos explícitos (regla 6 del contrato; prohibido "DES o no-DES"):

1. **Grado de desempeño** (A.9.2): Superior / Bueno / Bajo. Decide ap y el anclaje mínimo
   (Tabla A.9.5-1), si se permite mampostería no reforzada en fachadas, y si la deriva es un
   requisito de integridad (notas 1 y 2 de la tabla).
2. **Capacidad de disipación de la estructura** (DES / DMO / DMI, `DesignOptions.dissipation`):
   decide los requisitos sísmicos adicionales de los anclajes al concreto (C-D.3.3, aplicable solo
   a DMO y DES) y el detallado del paño reforzado.

Filas que NO varían (implementadas una sola vez): Fp (A.9.4-1/2), flexión (D.5.7), cortante
(D.5.7.4), desarrollo en mortero de relleno (D.4.2-1), deriva de la estructura (A.6.4).
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import DesignOptions, Dissipation
from .inputs import AnchorageType, NSWallKind, PerformanceGrade, UseGroup

ND, D, W = AnchorageType.NON_DUCTILE, AnchorageType.DUCTILE, AnchorageType.WET

# Tabla A.9.2-1 — grado de desempeño mínimo por grupo de uso.
MIN_GRADE: dict[UseGroup, PerformanceGrade] = {
    UseGroup.IV: PerformanceGrade.SUPERIOR,
    UseGroup.III: PerformanceGrade.SUPERIOR,
    UseGroup.II: PerformanceGrade.BUENO,
    UseGroup.I: PerformanceGrade.BAJO,
}

_GRADE_RANK = {PerformanceGrade.BAJO: 0, PerformanceGrade.BUENO: 1, PerformanceGrade.SUPERIOR: 2}


def grade_at_least(g: PerformanceGrade, minimum: PerformanceGrade) -> bool:
    return _GRADE_RANK[g] >= _GRADE_RANK[minimum]


@dataclass(frozen=True)
class TableRow:
    """Fila de la Tabla A.9.5-1. None en un grado ⇒ "No se permite este tipo de elemento"."""

    label: str
    ap: float
    superior: AnchorageType | None
    bueno: AnchorageType | None
    bajo: AnchorageType | None
    note_bajo: int | None = None  # 1: verificar integridad ante deriva; 2: además, sin interacción adversa

    def anchorage(self, g: PerformanceGrade) -> AnchorageType | None:
        return {PerformanceGrade.SUPERIOR: self.superior, PerformanceGrade.BUENO: self.bueno,
                PerformanceGrade.BAJO: self.bajo}[g]


# Tabla A.9.5-1 (filas de muros). Fachadas: distinta fila para reforzada / no reforzada.
_TABLE: dict[tuple[NSWallKind, bool | None], TableRow] = {
    (NSWallKind.FACADE, True): TableRow("Fachada de mampostería reforzada, separada, apoyada arriba y abajo",
                                        1.0, D, ND, ND),
    (NSWallKind.FACADE, False): TableRow("Fachada de mampostería no reforzada, separada, apoyada arriba y abajo",
                                         1.0, None, None, ND, 1),
    (NSWallKind.FACADE_CANTILEVER, True): TableRow("Fachada de mampostería reforzada, separada, apoyada solo abajo",
                                                   2.5, D, ND, ND),
    (NSWallKind.FACADE_CANTILEVER, False): TableRow("Fachada de mampostería no reforzada, separada, apoyada solo "
                                                    "abajo", 2.5, None, None, ND, 1),
    (NSWallKind.FACADE_CONFINED, False): TableRow("Fachada de mampostería no reforzada confinada por la estructura",
                                                  1.0, None, None, ND, 2),
    (NSWallKind.SHAFT_ENCLOSURE, None): TableRow("Muros que encierran puntos fijos, escaleras y ascensores",
                                                 1.0, D, ND, W, 1),
    (NSWallKind.CORRIDOR_PARTITION, None): TableRow("Divisorios de corredores en áreas públicas",
                                                    1.0, D, ND, W, 1),
    (NSWallKind.PARTITION_FULL, None): TableRow("Muros divisorios de altura total", 1.0, ND, ND, W, 1),
    (NSWallKind.PARTITION_PARTIAL, None): TableRow("Muros divisorios de altura parcial", 2.5, ND, ND, W, 1),
    (NSWallKind.PARAPET, None): TableRow("Áticos, parapetos y chimeneas (voladizo vertical)", 2.5, D, ND, ND),
}


def table_row(kind: NSWallKind, reinforced: bool) -> TableRow:
    """Fila de la Tabla A.9.5-1. Las fachadas dependen de si la mampostería es reforzada."""
    if kind.facade:
        if kind == NSWallKind.FACADE_CONFINED:
            if reinforced:
                raise ValueError("FACADE_CONFINED es por definición mampostería no reforzada (Tabla A.9.5-1); "
                                 "use FACADE para mampostería reforzada")
            return _TABLE[(kind, False)]
        return _TABLE[(kind, reinforced)]
    return _TABLE[(kind, None)]


def unreinforced_permitted(kind: NSWallKind, g: PerformanceGrade) -> bool:
    if not kind.facade:
        return True
    return table_row(kind, False).anchorage(g) is not None


@dataclass(frozen=True)
class LevelRules:
    """Requisitos que dependen del nivel de disipación de la estructura (DES/DMO/DMI)."""

    level: Dissipation
    anchor_seismic: bool  # C-D.3.3: 0.75 en modos del concreto + control dúctil del acero (C-D.3.3.4/6)
    anchor_clause: str
    reinforced_s_max_m: float  # separación máxima del refuerzo vertical del paño reforzado
    reinforced_rho_min: float  # cuantía mínima vertical y horizontal del paño reforzado (si se clasifica)
    reinforced_rho_sum: float
    detailing_clause: str
    note: str = ""


def _des() -> LevelRules:
    return LevelRules(Dissipation.DES, True, "C-D.3.3.3, C-D.3.3.4, C-D.3.3.6",
                      1.2, 0.0007, 0.0020, "D.7.3.1, D.7.3.2(a)")


def _dmo() -> LevelRules:
    return LevelRules(Dissipation.DMO, True, "C-D.3.3.3, C-D.3.3.4, C-D.3.3.6",
                      1.2, 0.0007, 0.0020, "D.7.3.1, D.7.3.2(a)")


def _dmi() -> LevelRules:
    # C-D.3.3 aplica "cuando el diseño incluye fuerzas sísmicas para estructuras DMO y DES": no en DMI.
    # Detallado: Título D clasifica "mampostería reforzada" por D.7.3 en cualquier zona; la fila de la
    # Tabla A.9.5-1 exige mampostería REFORZADA, no "parcialmente reforzada" (D.8), por lo que DMI usa
    # los mismos mínimos que DES/DMO (decisión documentada en la matriz §12, pregunta P-4).
    return LevelRules(Dissipation.DMI, False, "C-D.3.2, C-D.4.4 (sin C-D.3.3)",
                      1.2, 0.0007, 0.0020, "D.7.3.1, D.7.3.2(a)",
                      note="DMI: anclajes sin los requisitos sísmicos de C-D.3.3")


def level_rules(opts: DesignOptions | Dissipation) -> LevelRules:
    lvl = opts.dissipation if isinstance(opts, DesignOptions) else opts
    match lvl:
        case Dissipation.DES:
            return _des()
        case Dissipation.DMO:
            return _dmo()
        case Dissipation.DMI:
            return _dmi()
    raise ValueError(f"Nivel de disipación desconocido: {lvl}")
