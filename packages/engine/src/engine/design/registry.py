"""Registro de módulos de diseño por tipo de elemento.

Añadir un elemento = crear `engine/design/<elemento>/` con un objeto que cumpla
`DesignModule` y llamar `register(...)` en su `__init__`.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .types import DemandSet, DesignOptions, DesignResult, ElementType


@runtime_checkable
class DesignModule(Protocol):
    element_type: ElementType
    code: str
    version: str

    def design(self, inp: object, demands: DemandSet, opts: DesignOptions) -> DesignResult: ...

    def check(
        self, inp: object, provided: object, demands: DemandSet, opts: DesignOptions
    ) -> DesignResult: ...


_REGISTRY: dict[ElementType, DesignModule] = {}


def register(module: DesignModule) -> DesignModule:
    if not isinstance(module, DesignModule):
        raise TypeError(f"{module!r} no cumple el contrato DesignModule")
    if module.element_type in _REGISTRY:
        raise ValueError(f"Ya hay un módulo registrado para {module.element_type}")
    _REGISTRY[module.element_type] = module
    return module


def get(element_type: ElementType | str) -> DesignModule:
    et = ElementType(element_type)
    try:
        return _REGISTRY[et]
    except KeyError:
        raise LookupError(f"No hay módulo de diseño para '{et}'") from None


def available() -> tuple[ElementType, ...]:
    return tuple(_REGISTRY)
