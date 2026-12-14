"""Patrones, casos y combinaciones de carga del `.e2k` de ETABS, y su clasificación.

Lectura (sintaxis del `.e2k` de ETABS 2016+, verificada con un archivo de ETABS 23.2):

    $ LOAD PATTERNS
      LOADPATTERN "PesoPropio"  TYPE  "Dead"  SELFWEIGHT  1
      LOADPATTERN "FHEx"  TYPE  "Seismic"  SELFWEIGHT  0
    $ LOAD CASES
      LOADCASE "SX"  TYPE  "Linear Static"  INITCOND  "PRESET"
      LOADCASE "SX"  LOADPAT  "FHEx"  SF  1
      LOADCASE "SismoX"  TYPE  "Response Spectrum"  MODALCASE  "Modal"
      LOADCASE "SismoX"  ACCEL  "U1"  FUNC  "Espectro"  SF  13.6
    $ LOAD COMBINATIONS
      COMBO "CM"  TYPE "Linear Add"
      COMBO "CM"  LOADCASE "PesoPropio"  SF 1
      COMBO "1.2CM+1.0CV"  LOADCOMBO "CM"  SF 1.2
      COMBO "1.4CM"  DESIGN "Concrete"  COMBOTYPE "Strength"
      COMBO "Env"  TYPE "Envelope"

Archivos viejos (ETABS 9) usan `LOAD`/`CASE` y `TYPE "ADD"/"ENVE"`; se aceptan. Si el `.e2k`
no tiene `$ LOAD CASES`, cada patrón se trata como un caso lineal del mismo nombre (lo que hace
ETABS al crear un patrón).

Clasificación automática de cada combinación (`classify_combinations`):

* Se aplana recursivamente a factores por patrón (multiplicando los SF de combinaciones
  anidadas y de los casos lineales) y a casos espectrales / de historia en el tiempo.
* ``seismic``: algún patrón de tipo sísmico (Seismic/Quake) o algún caso espectral o de
  historia en el tiempo con factor ≠ 0.
* ``wind``: algún patrón de tipo Wind con factor ≠ 0.
* ``role`` (combinaciones lineales: Linear Add / SRSS / Abs Add / Range Add):
    1. ``DESIGN "…" COMBOTYPE "Strength"`` → ``factored``; ``"Service"``/``"Deflection"`` →
       ``service`` (lo declaró el ingeniero en ETABS; ``source = "etabs_design"``).
    2. Sin carga muerta (D / Super Dead) → ``component`` (combinación auxiliar: CV sola,
       ortogonales de sismo, envolventes de viento…).
    3. Factor de muerta 1.2, 1.4 o 0.9 (NSR-10 B.2.4), o algún factor gravitacional
       (muerta, viva, granizo/nieve) > 1.0 → ``factored``.
    4. Factores gravitacionales ≤ 1.0 (D, D+L, 0.6D…, NSR-10 B.2.3) → ``service``.
    5. Lo demás → ``unknown``.
* Envolventes: ``envelope = True``; ``role`` = el de sus miembros si todos coinciden, si no
  ``mixed``; sísmica si algún miembro lo es.

El usuario puede corregir ``role`` y ``seismic`` de cada combinación (``effective_classification``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "ComboDef",
    "LoadCaseDef",
    "LoadDefinitions",
    "LoadPatternDef",
    "classify_combinations",
    "effective_classification",
    "parse_load_definitions",
    "pattern_kind",
    "split_step",
]

_TOL = 1e-6
FACTORED_DEAD = (1.2, 1.4, 0.9)
ROLES = ("service", "factored", "component", "mixed", "unknown")


def _fix_text(s: str) -> str:
    """El .e2k de ETABS reciente es UTF-8 pero `E2KParser` lo lee como latin-1: 'DiseÃ±o' → 'Diseño'
    (los nombres deben coincidir con los de las tablas de resultados, exportadas en UTF-8)."""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def _tok(line: str) -> list[str]:
    return [_fix_text(m.group(1) if m.group(1) is not None else m.group(2))
            for m in re.finditer(r'"([^"]*)"|(\S+)', line)]


def _float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def pattern_kind(etabs_type: str) -> str:
    """Tipo ETABS de patrón → dead | live | seismic | wind | snow | other."""
    t = (etabs_type or "").strip().lower()
    if t in ("dead", "super dead", "superdead") or t.startswith("dead"):
        return "dead"
    if "live" in t:
        return "live"
    if "seism" in t or "quake" in t:
        return "seismic"
    if "wind" in t:
        return "wind"
    if "snow" in t:
        return "snow"
    return "other"


def _case_kind(etabs_type: str) -> str:
    t = (etabs_type or "").strip().lower()
    if "modal" in t and "history" not in t:
        return "modal"
    if "spectrum" in t:
        return "response_spectrum"
    if "history" in t:
        return "linear_time_history" if "nonlinear" not in t else "nonlinear"
    if "nonlinear" in t:
        return "nonlinear"
    if "static" in t:
        return "linear_static"
    return "other"


def _combo_kind(etabs_type: str) -> str:
    t = (etabs_type or "").strip().lower().replace(" ", "")
    if t.startswith("env"):
        return "envelope"
    if t == "srss":
        return "srss"
    if t.startswith("abs"):
        return "abs_add"
    if t.startswith("range"):
        return "range_add"
    return "linear_add"


def split_step(name: str) -> str:
    """'ENV (Max)' → 'ENV' (clave de envolventes que usan los adapters)."""
    base, sep, tail = name.rpartition(" (")
    if sep and tail.rstrip(")").strip().lower() in ("max", "min"):
        return base
    return name


@dataclass
class LoadPatternDef:
    name: str
    etabs_type: str
    self_weight: float = 0.0

    @property
    def kind(self) -> str:
        return pattern_kind(self.etabs_type)


@dataclass
class LoadCaseDef:
    name: str
    etabs_type: str = ""
    patterns: dict[str, float] = field(default_factory=dict)  # LOADPAT → SF
    accel: list[tuple[str, float]] = field(default_factory=list)  # (U1/U2/…, SF) en espectros

    @property
    def kind(self) -> str:
        return _case_kind(self.etabs_type)


@dataclass
class ComboDef:
    name: str
    etabs_type: str = "Linear Add"
    members: list[tuple[str, str, float]] = field(default_factory=list)  # (case|combo, nombre, SF)
    design: dict[str, str] = field(default_factory=dict)  # {"Concrete": "Strength", …}

    @property
    def kind(self) -> str:
        return _combo_kind(self.etabs_type)


@dataclass
class LoadDefinitions:
    patterns: dict[str, LoadPatternDef] = field(default_factory=dict)
    cases: dict[str, LoadCaseDef] = field(default_factory=dict)
    combos: dict[str, ComboDef] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "patterns": [{"name": p.name, "etabs_type": p.etabs_type, "kind": p.kind} for p in self.patterns.values()],
            "cases": [{"name": c.name, "etabs_type": c.etabs_type, "kind": c.kind, "patterns": c.patterns}
                      for c in self.cases.values()],
            "combos": [{"name": c.name, "etabs_type": c.etabs_type, "kind": c.kind,
                        "members": [{"type": t, "name": n, "factor": f} for t, n, f in c.members],
                        "design": c.design} for c in self.combos.values()],
        }


def parse_load_definitions(sections: dict[str, list[str]]) -> LoadDefinitions:
    """Lee `$ LOAD PATTERNS`, `$ LOAD CASES` y `$ LOAD COMBINATIONS` (líneas ya separadas por
    sección, como las deja `E2KParser._read_sections`)."""
    out = LoadDefinitions()
    for line in sections.get("LOAD PATTERNS", []):
        t = _tok(line)
        if len(t) < 2 or t[0].upper() != "LOADPATTERN":
            continue
        kv = {t[i].upper(): t[i + 1] for i in range(2, len(t) - 1, 2)}
        out.patterns[t[1]] = LoadPatternDef(t[1], kv.get("TYPE", "Other"), _float(kv.get("SELFWEIGHT")))

    for line in sections.get("LOAD CASES", []):
        t = _tok(line)
        if len(t) < 3 or t[0].upper() != "LOADCASE":
            continue
        case = out.cases.setdefault(t[1], LoadCaseDef(t[1]))
        key = t[2].upper()
        if key == "TYPE" and len(t) > 3:
            case.etabs_type = t[3]
        elif key == "LOADPAT" and len(t) > 3:
            sf = _float(t[5]) if len(t) > 5 and t[4].upper() == "SF" else 1.0
            case.patterns[t[3]] = case.patterns.get(t[3], 0.0) + sf
        elif key == "ACCEL" and len(t) > 3:
            sf = 0.0
            for i in range(4, len(t) - 1):
                if t[i].upper() == "SF":
                    sf = _float(t[i + 1])
            case.accel.append((t[3], sf))
    if not out.cases:  # .e2k sin casos: cada patrón es un caso lineal del mismo nombre
        for p in out.patterns.values():
            out.cases[p.name] = LoadCaseDef(p.name, "Linear Static", {p.name: 1.0})

    raw_members: dict[str, list[tuple[str, str, float]]] = {}
    for line in sections.get("LOAD COMBINATIONS", []):
        t = _tok(line)
        if len(t) < 3 or t[0].upper() != "COMBO":
            continue
        combo = out.combos.setdefault(t[1], ComboDef(t[1]))
        key = t[2].upper()
        if key == "TYPE" and len(t) > 3:
            combo.etabs_type = t[3]
        elif key == "DESIGN" and len(t) > 5 and t[4].upper() == "COMBOTYPE":
            combo.design[t[3]] = t[5]
        elif key in ("LOADCASE", "LOADCOMBO", "LOAD", "CASE", "COMBO") and len(t) > 3:
            sf = 1.0
            for i in range(4, len(t) - 1):
                if t[i].upper() == "SF":
                    sf = _float(t[i + 1], 1.0)
            raw_members.setdefault(t[1], []).append((key, t[3], sf))
    for name, members in raw_members.items():
        combo = out.combos[name]
        for key, ref, sf in members:
            if key == "LOADCOMBO":
                typ = "combo"
            elif key == "LOADCASE":
                typ = "case"
            else:  # ETABS 9: LOAD/CASE/COMBO genéricos
                typ = "combo" if ref in out.combos and ref not in out.cases else "case"
            combo.members.append((typ, ref, sf))
    return out


# =============================================================================== clasificación


@dataclass
class _Flat:
    patterns: dict[str, float] = field(default_factory=dict)
    dynamic: dict[str, float] = field(default_factory=dict)  # casos espectrales / historia
    unknown: set[str] = field(default_factory=set)

    def add(self, other: _Flat, sf: float) -> None:
        for k, v in other.patterns.items():
            self.patterns[k] = self.patterns.get(k, 0.0) + sf * v
        for k, v in other.dynamic.items():
            self.dynamic[k] = self.dynamic.get(k, 0.0) + sf * v
        self.unknown |= other.unknown


def _flatten_case(defs: LoadDefinitions, name: str) -> _Flat:
    f = _Flat()
    case = defs.cases.get(name)
    if case is None:
        if name in defs.patterns:  # referencia directa a un patrón (archivos viejos)
            f.patterns[name] = 1.0
        else:
            f.unknown.add(name)
        return f
    if case.kind in ("response_spectrum", "linear_time_history"):
        f.dynamic[name] = 1.0
    elif case.kind == "modal":
        pass
    else:
        for p, sf in case.patterns.items():
            f.patterns[p] = f.patterns.get(p, 0.0) + sf
    return f


def _round(x: float) -> float:
    return round(x, 6)


def case_is_seismic(defs: LoadDefinitions, name: str) -> bool:
    flat = _flatten_case(defs, name)
    return bool(flat.dynamic) or any(
        abs(v) > _TOL and defs.patterns.get(p) is not None and defs.patterns[p].kind == "seismic"
        for p, v in flat.patterns.items()
    )


def classify_combinations(defs: LoadDefinitions) -> dict[str, dict[str, Any]]:
    """Clasificación automática de cada combinación (ver docstring del módulo)."""
    flat_cache: dict[str, _Flat] = {}

    def flatten(name: str, stack: tuple[str, ...] = ()) -> _Flat:
        if name in flat_cache:
            return flat_cache[name]
        combo = defs.combos[name]
        out = _Flat()
        for typ, ref, sf in combo.members:
            if typ == "combo" and ref in defs.combos and ref not in stack:
                out.add(flatten(ref, stack + (name,)), sf)
            elif typ == "combo":
                out.unknown.add(ref)
            else:
                out.add(_flatten_case(defs, ref), sf)
        flat_cache[name] = out
        return out

    result: dict[str, dict[str, Any]] = {}

    def linear(name: str) -> dict[str, Any]:
        combo = defs.combos[name]
        flat = flatten(name)
        by_kind: dict[str, list[float]] = {}
        for p, v in flat.patterns.items():
            if abs(v) <= _TOL:
                continue
            kind = defs.patterns[p].kind if p in defs.patterns else "other"
            by_kind.setdefault(kind, []).append(v)
        seismic = bool(by_kind.get("seismic")) or any(abs(v) > _TOL for v in flat.dynamic.values())
        wind = bool(by_kind.get("wind"))
        dead = by_kind.get("dead") or []
        live = by_kind.get("live") or []
        dead_f = max(dead) if dead else None
        live_f = max(live) if live else None
        grav = dead + live + (by_kind.get("snow") or [])
        design_types = {v.strip().lower() for v in combo.design.values()}
        if "strength" in design_types:
            role, source, reason = "factored", "etabs_design", "ETABS: COMBOTYPE Strength"
        elif design_types & {"service", "deflection"}:
            role, source, reason = "service", "etabs_design", "ETABS: COMBOTYPE Service"
        else:
            source = "factors"
            if not dead:
                role, reason = "component", "sin carga muerta: combinación auxiliar"
            elif any(abs(dead_f - k) < 1e-3 for k in FACTORED_DEAD) or any(v > 1.0 + 1e-3 for v in grav):
                role, reason = "factored", f"factor de muerta {dead_f:g}" + (
                    f", viva {live_f:g}" if live_f is not None else "")
            elif all(v <= 1.0 + 1e-3 for v in grav):
                role, reason = "service", f"factores gravitacionales ≤ 1.0 (muerta {dead_f:g})"
            else:
                role, reason = "unknown", "factores no reconocidos"
        return {
            "role": role,
            "seismic": seismic,
            "wind": wind,
            "envelope": False,
            "source": source,
            "dead_factor": _round(dead_f) if dead_f is not None else None,
            "live_factor": _round(live_f) if live_f is not None else None,
            "patterns": {p: _round(v) for p, v in flat.patterns.items() if abs(v) > _TOL},
            "dynamic_cases": {c: _round(v) for c, v in flat.dynamic.items() if abs(v) > _TOL},
            "unresolved": sorted(flat.unknown),
            "reason": reason,
        }

    def classify(name: str, stack: tuple[str, ...] = ()) -> dict[str, Any]:
        if name in result:
            return result[name]
        combo = defs.combos[name]
        if combo.kind != "envelope":
            result[name] = linear(name)
            return result[name]
        roles: set[str] = set()
        seismic = wind = False
        members: list[str] = []
        unresolved: list[str] = []
        for typ, ref, _sf in combo.members:
            members.append(ref)
            if typ == "combo" and ref in defs.combos and ref not in stack:
                c = classify(ref, stack + (name,))
                roles.add(c["role"])
                seismic |= c["seismic"]
                wind |= c["wind"]
            elif typ == "case" and (ref in defs.cases or ref in defs.patterns):
                roles.add("component")
                seismic |= case_is_seismic(defs, ref)
                wind |= any(defs.patterns.get(p) is not None and defs.patterns[p].kind == "wind"
                            for p in _flatten_case(defs, ref).patterns)
            else:
                unresolved.append(ref)
        design_types = {v.strip().lower() for v in combo.design.values()}
        if "strength" in design_types:
            role, source = "factored", "etabs_design"
        elif design_types & {"service", "deflection"}:
            role, source = "service", "etabs_design"
        else:
            role = roles.pop() if len(roles) == 1 else ("mixed" if roles else "unknown")
            source = "members"
        result[name] = {
            "role": role,
            "seismic": seismic,
            "wind": wind,
            "envelope": True,
            "source": source,
            "dead_factor": None,
            "live_factor": None,
            "members": members,
            "patterns": {},
            "dynamic_cases": {},
            "unresolved": unresolved,
            "reason": f"envolvente de {len(members)} miembros",
        }
        return result[name]

    for name in defs.combos:
        classify(name)
    return result


def effective_classification(auto: dict[str, Any] | None, override: dict[str, Any] | None) -> dict[str, Any]:
    """Clasificación automática con las correcciones del usuario (`role`, `seismic`)."""
    out = dict(auto or {})
    ov = {k: v for k, v in (override or {}).items() if k in ("role", "seismic") and v is not None}
    if ov:
        out.update(ov)
        out["overridden"] = sorted(ov)
    else:
        out["overridden"] = []
    return out
