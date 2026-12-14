"""Serialización genérica de los dataclasses del motor (`engine.design`) ⇄ JSON.

- `to_jsonable(obj)`: dataclasses, enums, tuplas, mapas, UUID, fechas → tipos JSON.
  Flotantes no finitos: ±inf → "Infinity"/"-Infinity", NaN → None (JSONB no los admite).
- `from_jsonable(tp, data)`: reconstruye un dataclass (u otro tipo anotado) a partir del
  JSON, guiado por las anotaciones de tipo. Estricto: claves desconocidas ⇒ `DecodeError`
  (así un error de tipeo en una entrada manual no se pierde en silencio).
- `describe_type(tp)`: esquema compacto (campos, tipos, defaults) para `GET /design-types`.
- `result_to_json(result)`: `DesignResult` completo, con `governing` y el tipo del refuerzo.

No depende de la base de datos ni de Celery: lo usan la API y el worker.
"""

from __future__ import annotations

import dataclasses
import enum
import math
import types
import typing
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from functools import cache
from typing import Any, Literal, Union, get_args, get_origin
from uuid import UUID

__all__ = [
    "DecodeError",
    "describe_type",
    "from_jsonable",
    "result_to_json",
    "to_jsonable",
]

TYPE_KEY = "__type__"


class DecodeError(ValueError):
    """El JSON no corresponde al tipo esperado. `path` indica dónde (p. ej. `spans[0].face_i_m`)."""

    def __init__(self, path: str, msg: str) -> None:
        self.path = path or "$"
        self.msg = msg
        super().__init__(f"{self.path}: {msg}")


# =============================================================================== → JSON


def _float_out(x: float) -> float | str | None:
    if math.isnan(x):
        return None
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    return x


def to_jsonable(obj: Any, *, type_tags: bool = False) -> Any:
    """Convierte recursivamente a tipos JSON. `type_tags=True` añade `__type__` a cada dataclass."""
    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, enum.Enum):
        return to_jsonable(obj.value, type_tags=type_tags)
    if isinstance(obj, int):
        return obj
    if isinstance(obj, float):
        return _float_out(obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        out: dict[str, Any] = {}
        if type_tags:
            out[TYPE_KEY] = type(obj).__name__
        for f in dataclasses.fields(obj):
            out[f.name] = to_jsonable(getattr(obj, f.name), type_tags=type_tags)
        return out
    if isinstance(obj, Mapping):
        return {str(to_jsonable(k)): to_jsonable(v, type_tags=type_tags) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [to_jsonable(v, type_tags=type_tags) for v in obj]
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return str(obj)


def result_to_json(result: Any) -> dict[str, Any]:
    """`DesignResult` → dict con todo lo que la UI y la memoria necesitan.

    Claves: element_type, module_version, status, checks, governing, reinforcement,
    reinforcement_type, warnings, trace.
    """
    reinf = getattr(result, "reinforcement", None)
    governing = getattr(result, "governing", None)
    return {
        "element_type": to_jsonable(result.element_type),
        "module_version": result.module_version,
        "status": result.status,
        "checks": to_jsonable(result.checks),
        "governing": to_jsonable(governing),
        "reinforcement": to_jsonable(reinf),
        "reinforcement_type": type(reinf).__name__ if reinf is not None else None,
        "warnings": list(result.warnings),
        "trace": to_jsonable(result.trace),
    }


# =============================================================================== JSON →


@cache
def _hints(cls: type) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def _is_union(tp: Any) -> bool:
    return get_origin(tp) in (Union, types.UnionType)


def _type_name(tp: Any) -> str:
    return getattr(tp, "__name__", None) or str(tp).replace("typing.", "")


def _float_in(data: Any, path: str) -> float:
    if isinstance(data, bool):
        raise DecodeError(path, "se esperaba un número, no un booleano")
    if isinstance(data, (int, float)):
        return float(data)
    if isinstance(data, str):
        s = data.strip()
        if s in ("Infinity", "inf", "+inf"):
            return math.inf
        if s in ("-Infinity", "-inf"):
            return -math.inf
        try:
            return float(s)
        except ValueError:
            pass
    raise DecodeError(path, f"se esperaba un número, llegó {data!r}")


def _dataclass_in(cls: type, data: Any, path: str) -> Any:
    if isinstance(data, cls):
        return data
    if not isinstance(data, Mapping):
        raise DecodeError(path, f"se esperaba un objeto {cls.__name__}, llegó {type(data).__name__}")
    hints = _hints(cls)
    fields = {f.name: f for f in dataclasses.fields(cls)}
    tag = data.get(TYPE_KEY)
    if tag is not None and tag != cls.__name__:
        raise DecodeError(path, f"__type__ = {tag!r} no es {cls.__name__}")
    unknown = [k for k in data if k != TYPE_KEY and k not in fields]
    if unknown:
        raise DecodeError(path, f"campos desconocidos para {cls.__name__}: {unknown}")
    kwargs: dict[str, Any] = {}
    for name, f in fields.items():
        if name not in data:
            continue
        if not f.init:  # campos calculados (init=False): se ignoran
            continue
        kwargs[name] = from_jsonable(hints.get(name, Any), data[name], f"{path}.{name}" if path else name)
    missing = [
        n for n, f in fields.items()
        if f.init and n not in kwargs
        and f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
    ]
    if missing:
        raise DecodeError(path, f"faltan campos obligatorios de {cls.__name__}: {missing}")
    try:
        return cls(**kwargs)
    except (TypeError, ValueError, KeyError) as exc:
        raise DecodeError(path, f"{cls.__name__} inválido: {exc}") from exc


def _union_in(tp: Any, data: Any, path: str) -> Any:
    args = get_args(tp)
    if data is None:
        if type(None) in args:
            return None
        raise DecodeError(path, f"valor nulo no permitido ({_type_name(tp)})")
    cands = [a for a in args if a is not type(None)]
    # Con etiqueta de tipo explícita se elige directo.
    if isinstance(data, Mapping) and TYPE_KEY in data:
        for a in cands:
            if isinstance(a, type) and a.__name__ == data[TYPE_KEY]:
                return from_jsonable(a, data, path)
    # Dataclasses: primero los candidatos cuyas claves coinciden mejor.
    if isinstance(data, Mapping):
        def score(a: Any) -> int:
            if not (isinstance(a, type) and dataclasses.is_dataclass(a)):
                return -1
            names = {f.name for f in dataclasses.fields(a)}
            return -len(set(data) - names - {TYPE_KEY}) * 100 + len(set(data) & names)
        cands = sorted(cands, key=score, reverse=True)
    errors: list[str] = []
    for a in cands:
        try:
            return from_jsonable(a, data, path)
        except DecodeError as exc:
            errors.append(f"{_type_name(a)}: {exc.msg}")
    raise DecodeError(path, "ninguna alternativa encaja — " + " | ".join(errors))


def from_jsonable(tp: Any, data: Any, path: str = "") -> Any:
    """Reconstruye un valor del tipo anotado `tp` a partir de `data` (JSON)."""
    if tp is Any or tp is object:
        return data
    if isinstance(tp, typing.TypeVar):
        return data
    if _is_union(tp):
        return _union_in(tp, data, path)
    origin = get_origin(tp)
    if origin is Literal:
        allowed = get_args(tp)
        if data not in allowed:
            raise DecodeError(path, f"valor {data!r} no permitido; opciones: {list(allowed)}")
        return data
    if origin is typing.ClassVar:
        return data
    if isinstance(tp, type) and issubclass(tp, enum.Enum):
        try:
            return tp(data)
        except ValueError:
            raise DecodeError(path, f"{data!r} no es un {tp.__name__}; opciones: {[e.value for e in tp]}") from None
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        return _dataclass_in(tp, data, path)
    if tp is float:
        return _float_in(data, path)
    if tp is bool:
        if not isinstance(data, bool):
            raise DecodeError(path, f"se esperaba true/false, llegó {data!r}")
        return data
    if tp is int:
        if isinstance(data, bool) or not isinstance(data, (int, float)) or (isinstance(data, float) and not data.is_integer()):
            raise DecodeError(path, f"se esperaba un entero, llegó {data!r}")
        return int(data)
    if tp is str:
        if not isinstance(data, str):
            raise DecodeError(path, f"se esperaba un texto, llegó {data!r}")
        return data
    if origin in (tuple, list, set, frozenset, Sequence) or tp in (tuple, list):
        if isinstance(data, (str, bytes)) or not isinstance(data, Sequence):
            raise DecodeError(path, f"se esperaba una lista, llegó {type(data).__name__}")
        args = get_args(tp)
        if origin is tuple and args and not (len(args) == 2 and args[1] is Ellipsis):
            if len(args) != len(data):
                raise DecodeError(path, f"se esperaban {len(args)} elementos, llegaron {len(data)}")
            return tuple(from_jsonable(a, v, f"{path}[{i}]") for i, (a, v) in enumerate(zip(args, data, strict=True)))
        item = args[0] if args else Any
        items = [from_jsonable(item, v, f"{path}[{i}]") for i, v in enumerate(data)]
        if origin is list:
            return items
        if origin in (set, frozenset):
            return frozenset(items)
        return tuple(items)
    if origin in (dict, Mapping) or tp is dict:
        if not isinstance(data, Mapping):
            raise DecodeError(path, f"se esperaba un objeto, llegó {type(data).__name__}")
        args = get_args(tp)
        kt, vt = (args if len(args) == 2 else (Any, Any))
        return {
            from_jsonable(kt, k, f"{path}<key>"): from_jsonable(vt, v, f"{path}[{k!r}]")
            for k, v in data.items()
        }
    if isinstance(tp, type):
        if isinstance(data, tp):
            return data
        try:
            return tp(data)
        except Exception as exc:  # noqa: BLE001
            raise DecodeError(path, f"no se pudo convertir a {tp.__name__}: {exc}") from exc
    return data


# =============================================================================== esquema


def _doc_line(cls: type) -> str:
    doc = (cls.__doc__ or "").strip()
    if doc.startswith(cls.__name__ + "("):  # docstring autogenerado por dataclass
        return ""
    return doc.split("\n\n")[0].replace("\n", " ").strip()


def _type_ref(tp: Any, defs: dict[str, Any]) -> Any:
    if tp is Any or tp is object:
        return "any"
    if _is_union(tp):
        args = get_args(tp)
        inner = [_type_ref(a, defs) for a in args if a is not type(None)]
        ref: Any = inner[0] if len(inner) == 1 else {"anyOf": inner}
        if type(None) in args:
            return {"nullable": ref} if not isinstance(ref, str) else f"{ref} | null"
        return ref
    origin = get_origin(tp)
    if origin is Literal:
        return {"enum": list(get_args(tp))}
    if isinstance(tp, type) and issubclass(tp, enum.Enum):
        return {"enum": [e.value for e in tp], "name": tp.__name__}
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        _describe_dataclass(tp, defs)
        return {"$ref": tp.__name__}
    if origin in (tuple, list, set, frozenset, Sequence):
        args = get_args(tp)
        if origin is tuple and args and not (len(args) == 2 and args[1] is Ellipsis):
            return {"tuple": [_type_ref(a, defs) for a in args]}
        return {"array": _type_ref(args[0] if args else Any, defs)}
    if origin in (dict, Mapping):
        args = get_args(tp)
        if len(args) == 2:
            return {"map": {"key": _type_ref(args[0], defs), "value": _type_ref(args[1], defs)}}
        return "object"
    return {float: "number", int: "integer", bool: "boolean", str: "string"}.get(tp, _type_name(tp))


def _describe_dataclass(cls: type, defs: dict[str, Any]) -> None:
    if cls.__name__ in defs:
        return
    defs[cls.__name__] = {}  # marcador anti-ciclos
    hints = _hints(cls)
    fields = []
    for f in dataclasses.fields(cls):
        if not f.init:
            continue
        entry: dict[str, Any] = {"name": f.name, "type": _type_ref(hints.get(f.name, Any), defs)}
        if f.default is not dataclasses.MISSING:
            entry["default"] = to_jsonable(f.default)
        elif f.default_factory is not dataclasses.MISSING:
            try:
                entry["default"] = to_jsonable(f.default_factory())
            except Exception:  # noqa: BLE001
                entry["default"] = None
        else:
            entry["required"] = True
        fields.append(entry)
    defs[cls.__name__] = {"doc": _doc_line(cls), "fields": fields}


def describe_type(tp: Any) -> dict[str, Any]:
    """Esquema compacto: {"root": <ref>, "definitions": {Clase: {doc, fields[...]}}}."""
    defs: dict[str, Any] = {}
    root = _type_ref(tp, defs)
    return {"root": root, "definitions": defs}
