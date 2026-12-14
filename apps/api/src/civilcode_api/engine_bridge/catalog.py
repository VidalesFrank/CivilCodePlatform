"""Catálogo de tipos de elemento derivado del motor (`engine.design.registry`).

Todo se deduce por introspección del módulo registrado — añadir un tipo al motor no
requiere tocar este archivo:

- variantes de entrada: anotación del parámetro `inp` de `module.design` (una clase o
  una unión, p. ej. losa en una/dos direcciones). Si la anotación es `object`, se toman
  los dataclasses exportados por el paquete cuyo nombre termina en `Input`.
- variantes de refuerzo: ídem con el parámetro `provided` de `module.check`
  (`...Reinforcement`).
- clase de demanda: la subclase de `engine.design.Demand` que exporte el paquete
  (p. ej. `WallDemand`, con piso), o `Demand`.
- `demands_required`: False si `design` acepta `demands=None` (elementos que generan
  sus propias cargas: escaleras, muros de contención, no estructurales…).
"""

from __future__ import annotations

import dataclasses
import importlib
import types
import typing
from dataclasses import dataclass
from functools import cache
from typing import Any, Union, get_args, get_origin

from engine.design import Demand, DemandSet, DesignOptions, ElementType
from engine.design import registry as _registry

from .serialization import DecodeError, describe_type, from_jsonable

__all__ = [
    "TypeSpec",
    "build_demands",
    "build_options",
    "decode_variant",
    "get_spec",
    "list_specs",
    "load_engine_modules",
]


def load_engine_modules() -> tuple[ElementType, ...]:
    """Importa `engine.design.<tipo>` para cada ElementType (cada paquete se auto-registra)."""
    for et in ElementType:
        try:
            importlib.import_module(f"engine.design.{et.value}")
        except ModuleNotFoundError:
            continue
    return _registry.available()


def _union_members(tp: Any) -> tuple[Any, ...]:
    if get_origin(tp) in (Union, types.UnionType):
        return tuple(a for a in get_args(tp) if a is not type(None))
    return (tp,)


def _package_classes(et: ElementType, suffix: str) -> tuple[type, ...]:
    pkg = importlib.import_module(f"engine.design.{et.value}")
    out = []
    for name in getattr(pkg, "__all__", dir(pkg)):
        obj = getattr(pkg, name, None)
        if isinstance(obj, type) and dataclasses.is_dataclass(obj) and name.endswith(suffix):
            out.append(obj)
    return tuple(out)


def _param_types(fn: Any, param: str) -> tuple[Any, ...]:
    try:
        hints = typing.get_type_hints(fn)
    except Exception:  # noqa: BLE001
        return ()
    tp = hints.get(param)
    if tp is None:
        return ()
    return tuple(t for t in _union_members(tp) if isinstance(t, type) and dataclasses.is_dataclass(t))


@dataclass(frozen=True)
class TypeSpec:
    element_type: str
    code: str
    version: str
    module_name: str
    input_variants: dict[str, type]
    reinforcement_variants: dict[str, type]
    demand_cls: type
    demands_required: bool

    def describe(self) -> dict[str, Any]:
        return {
            "element_type": self.element_type,
            "code": self.code,
            "module_version": self.version,
            "module": self.module_name,
            "demands_required": self.demands_required,
            "demand_schema": describe_type(self.demand_cls),
            "input_variants": {k: describe_type(v) for k, v in self.input_variants.items()},
            "reinforcement_variants": {k: describe_type(v) for k, v in self.reinforcement_variants.items()},
        }


@cache
def get_spec(element_type: str) -> TypeSpec:
    load_engine_modules()
    et = ElementType(element_type)
    module = _registry.get(et)
    inputs = _param_types(module.design, "inp") or _package_classes(et, "Input")
    reinfs = _param_types(module.check, "provided") or _package_classes(et, "Reinforcement")
    pkg = importlib.import_module(f"engine.design.{et.value}")
    demand_cls: type = Demand
    for name in getattr(pkg, "__all__", dir(pkg)):
        obj = getattr(pkg, name, None)
        if isinstance(obj, type) and issubclass(obj, Demand) and obj is not Demand:
            demand_cls = obj
            break
    demands_required = True
    try:
        hints = typing.get_type_hints(module.design)
        dt = hints.get("demands")
        demands_required = not (dt is not None and type(None) in get_args(dt))
    except Exception:  # noqa: BLE001
        pass
    return TypeSpec(
        element_type=et.value,
        code=getattr(module, "code", ""),
        version=getattr(module, "version", ""),
        module_name=f"{type(module).__module__}.{type(module).__name__}",
        input_variants={c.__name__: c for c in inputs},
        reinforcement_variants={c.__name__: c for c in reinfs},
        demand_cls=demand_cls,
        demands_required=demands_required,
    )


def list_specs() -> list[TypeSpec]:
    return [get_spec(et.value) for et in load_engine_modules()]


def decode_variant(variants: dict[str, type], data: Any, what: str) -> Any:
    """Decodifica una entrada/refuerzo manual. Con varias variantes se usa `variant`
    (nombre de la clase) o `__type__`; si falta, se prueba cada una."""
    if not isinstance(data, dict):
        raise DecodeError(what, "se esperaba un objeto JSON")
    payload = dict(data)
    name = payload.pop("variant", None) or payload.get("__type__")
    if name is not None:
        cls = variants.get(name)
        if cls is None:
            raise DecodeError(what, f"variante {name!r} desconocida; opciones: {sorted(variants)}")
        payload.pop("__type__", None)
        return from_jsonable(cls, payload, what)
    if len(variants) == 1:
        return from_jsonable(next(iter(variants.values())), payload, what)
    errors = []
    for cname, cls in variants.items():
        try:
            return from_jsonable(cls, payload, what)
        except DecodeError as exc:
            errors.append(f"{cname}: {exc.msg}")
    raise DecodeError(what, "indique 'variant' (" + ", ".join(variants) + ") — " + " | ".join(errors))


def build_demands(demand_cls: type, rows: list[dict[str, Any]] | None) -> DemandSet:
    """Lista JSON de demandas (convención del motor: P > 0 compresión) → DemandSet."""
    rows = rows or []
    return DemandSet(tuple(from_jsonable(demand_cls, r, f"demands[{i}]") for i, r in enumerate(rows)))


def build_options(dissipation: str, options: dict[str, Any] | None) -> DesignOptions:
    data = dict(options or {})
    data["dissipation"] = dissipation
    return from_jsonable(DesignOptions, data, "options")
