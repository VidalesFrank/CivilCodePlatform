"""Servicio de envolvente de demandas para columnas.

Lee registros de `element_forces` (P, M2, M3, V2, V3) y produce para cada
columna un resumen de extremos (tope + base) y crítico global, bajo un set
de combos.

Convenciones ETABS locales:
- 1 = axial (longitudinal), 2 = eje menor, 3 = eje mayor.
- +M3 flexiona en el plano "fuerte", +M2 en el "débil".
- P ETABS: compresión < 0. Para columnas de concreto, interesa la compresión
  máxima en valor absoluto (y ocasionalmente la tracción si existe).

Para el diseño típico de columnas (flexo-compresión biaxial con Bresler o P-M)
se eligen tres combos prácticos:
- combo_gravity: carga axial gravitatoria dominante (ej. 1.2D+1.6L).
- combo_axial_max: mayor compresión combinada con sismo.
- combo_moment_max: menor compresión + mayor momento (menor P reduce φ·Mn).

Cada "estación" útil es un extremo del elemento: station=0 (base) y
station=L (tope). ETABS generalmente reporta ambos.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from civilcode_api.models.element_force import ElementForce


@dataclass
class StationDemand:
    """Demanda en una estación del elemento, combo por combo."""
    station_m: float
    # Cada entrada: combo -> (P, M2, M3, V2, V3)
    by_combo: dict[str, tuple[float, float, float, float, float]] = field(default_factory=dict)


@dataclass
class ColumnDemandSet:
    """Resumen de demandas de UNA columna bajo un conjunto de combos.

    Reporta por cada estación el valor máximo/mínimo útil:
    - p_comp_max_kN: máxima compresión (|P| cuando P<0 en ETABS), valor positivo.
    - p_tens_max_kN: máxima tracción (cuando P>0), 0 si nunca hay.
    - m2_max_kNm, m3_max_kNm: máximo absoluto de momento por eje.
    - v2_max_kN, v3_max_kN: máximo absoluto de cortante por eje.
    """
    element_tag: str
    length_m: float = 0.0
    combos: list[str] = field(default_factory=list)
    stations: list[StationDemand] = field(default_factory=list)

    def station_at(self, s_target: float) -> StationDemand | None:
        """Estación más cercana a s_target."""
        if not self.stations:
            return None
        return min(self.stations, key=lambda st: abs(st.station_m - s_target))

    @property
    def base(self) -> StationDemand | None:
        """Estación con station_m mínima (base de la columna)."""
        if not self.stations:
            return None
        return min(self.stations, key=lambda st: st.station_m)

    @property
    def top(self) -> StationDemand | None:
        """Estación con station_m máxima (tope)."""
        if not self.stations:
            return None
        return max(self.stations, key=lambda st: st.station_m)

    def envelope(self) -> dict:
        """Envolvente simple: peor P (compresión), peor M2, peor M3, peor V."""
        p_comp = 0.0
        p_tens = 0.0
        m2_abs = 0.0
        m3_abs = 0.0
        v2_abs = 0.0
        v3_abs = 0.0
        for st in self.stations:
            for (p, m2, m3, v2, v3) in st.by_combo.values():
                if p < 0 and -p > p_comp:
                    p_comp = -p
                if p > 0 and p > p_tens:
                    p_tens = p
                if abs(m2) > m2_abs:
                    m2_abs = abs(m2)
                if abs(m3) > m3_abs:
                    m3_abs = abs(m3)
                if abs(v2) > v2_abs:
                    v2_abs = abs(v2)
                if abs(v3) > v3_abs:
                    v3_abs = abs(v3)
        return {
            "p_comp_max_kN": round(p_comp, 2),
            "p_tens_max_kN": round(p_tens, 2),
            "m2_max_kNm": round(m2_abs, 2),
            "m3_max_kNm": round(m3_abs, 2),
            "v2_max_kN": round(v2_abs, 2),
            "v3_max_kN": round(v3_abs, 2),
        }

    def worst_axial_moment(self) -> dict:
        """Combo + estación que maximiza P·M (producto normalizado).

        Útil para el chequeo P-M dominante.
        """
        best_combo = None
        best_station = None
        best_score = -1.0
        for st in self.stations:
            for combo, (p, m2, m3, v2, v3) in st.by_combo.items():
                score = abs(p) * (abs(m2) + abs(m3))
                if score > best_score:
                    best_score = score
                    best_combo = combo
                    best_station = st.station_m
                    best_tuple = (p, m2, m3, v2, v3)
        if best_combo is None:
            return {}
        return {
            "combo": best_combo,
            "station_m": best_station,
            "P_kN": round(best_tuple[0], 2),
            "M2_kNm": round(best_tuple[1], 2),
            "M3_kNm": round(best_tuple[2], 2),
            "V2_kN": round(best_tuple[3], 2),
            "V3_kN": round(best_tuple[4], 2),
        }


def compute_column_demands(
    db: Session,
    revision_id: UUID,
    element_tag: str,
    combos: list[str],
) -> ColumnDemandSet:
    """Carga demandas de una columna bajo los combos dados.

    Retorna ColumnDemandSet con una StationDemand por estación reportada por
    ETABS (típicamente base y tope).
    """
    out = ColumnDemandSet(element_tag=element_tag, combos=combos)
    if not combos:
        return out

    rows = db.execute(
        select(
            ElementForce.station_m,
            ElementForce.output_case,
            ElementForce.p_kn,
            ElementForce.m2_knm,
            ElementForce.m3_knm,
            ElementForce.v2_kn,
            ElementForce.v3_kn,
        )
        .where(ElementForce.building_revision_id == revision_id)
        .where(ElementForce.element_tag == element_tag)
        .where(ElementForce.output_case.in_(combos))
        .order_by(ElementForce.station_m, ElementForce.output_case)
    ).all()

    by_station: dict[float, StationDemand] = {}
    for station, combo, p, m2, m3, v2, v3 in rows:
        key = round(float(station), 4)
        st = by_station.get(key)
        if st is None:
            st = StationDemand(station_m=key)
            by_station[key] = st
        st.by_combo[str(combo)] = (
            float(p), float(m2), float(m3), float(v2), float(v3)
        )

    out.stations = [by_station[k] for k in sorted(by_station.keys())]
    if out.stations:
        out.length_m = out.stations[-1].station_m - out.stations[0].station_m
    return out


def list_available_combos_columns(db: Session, revision_id: UUID) -> list[str]:
    """Combos únicos presentes en element_forces donde haya P != 0.

    (Para distinguir combos útiles para columnas de combos puramente de viga).
    """
    rows = db.execute(
        select(ElementForce.output_case)
        .where(ElementForce.building_revision_id == revision_id)
        .where(ElementForce.p_kn != 0)
        .distinct()
        .order_by(ElementForce.output_case)
    ).scalars().all()
    return [str(r) for r in rows]
