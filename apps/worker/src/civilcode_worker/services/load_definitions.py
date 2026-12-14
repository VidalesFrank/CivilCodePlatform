"""Patrones, casos y combinaciones del `.e2k` → tablas `load_patterns`, `load_cases`,
`combinations` (con la clasificación automática de `engine.building.load_combinations`), y la
lectura de esa clasificación para los adapters de diseño.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from civilcode_api.models.loads import Combination, LoadCase, LoadPattern
from engine.building.load_combinations import (
    LoadDefinitions,
    case_is_seismic,
    classify_combinations,
    effective_classification,
    split_step,
)


def persist_load_definitions(db: Session, revision_id: UUID, defs: LoadDefinitions) -> dict[str, int]:
    """Reemplaza patrones/casos/combinaciones de la revisión por los del `.e2k`."""
    for table in (LoadPattern, LoadCase, Combination):
        db.execute(delete(table).where(table.building_revision_id == revision_id))
    for p in defs.patterns.values():
        db.add(LoadPattern(building_revision_id=revision_id, name=p.name[:128], kind=p.kind,
                           etabs_type=p.etabs_type[:32], self_weight_multiplier=p.self_weight))
    for c in defs.cases.values():
        db.add(LoadCase(building_revision_id=revision_id, name=c.name[:128], kind=c.kind, properties={
            "etabs_type": c.etabs_type,
            "patterns": c.patterns,
            "accel": [list(a) for a in c.accel],
            "seismic": case_is_seismic(defs, c.name),
        }))
    classes = classify_combinations(defs)
    for c in defs.combos.values():
        db.add(Combination(
            building_revision_id=revision_id, name=c.name[:128], kind=c.kind,
            factors=[{"type": t, "name": n, "factor": f} for t, n, f in c.members],
            classification={**classes.get(c.name, {}), "etabs_type": c.etabs_type, "etabs_design": c.design},
        ))
    db.flush()
    return {"n_load_patterns": len(defs.patterns), "n_load_cases": len(defs.cases),
            "n_combinations": len(defs.combos)}


class ComboClasses:
    """Clasificación efectiva (automática + correcciones) de combinaciones y casos de una revisión."""

    def __init__(self, combos: dict[str, dict[str, Any]], cases: dict[str, dict[str, Any]]) -> None:
        self.combos = combos
        self.cases = cases

    def __bool__(self) -> bool:
        return bool(self.combos)

    def get(self, name: str) -> dict[str, Any] | None:
        """Por nombre de combinación o de caso; 'ENV (Max)' busca 'ENV'."""
        for key in (name, split_step(name)):
            if key in self.combos:
                return self.combos[key]
            if key in self.cases:
                return self.cases[key]
        return None

    def names(self, *, role: str, envelope: bool | None = False) -> list[str]:
        return [n for n, c in self.combos.items()
                if c.get("role") == role and (envelope is None or bool(c.get("envelope")) == envelope)]


def load_combo_classes(db: Session, revision_id: UUID) -> ComboClasses:
    combos = {
        c.name: effective_classification(c.classification, c.override)
        for c in db.execute(select(Combination).where(Combination.building_revision_id == revision_id)).scalars()
        if c.classification
    }
    cases = {
        lc.name: {"role": "component", "seismic": bool((lc.properties or {}).get("seismic")), "envelope": False,
                  "source": "load_case"}
        for lc in db.execute(select(LoadCase).where(LoadCase.building_revision_id == revision_id)).scalars()
        if "seismic" in (lc.properties or {})
    }
    return ComboClasses(combos, cases)
