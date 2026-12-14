"""Adapters BD → entrada de `engine.design` (uno por tipo de elemento).

Añadir un tipo con datos del modelo = añadir `design_adapters/<tipo>.py` con una subclase
de `DesignAdapter` registrada con `register_adapter(...)`. Se descubren automáticamente.
Los tipos sin adapter usan `ManualAdapter` (entrada JSON en la petición).
"""

from __future__ import annotations

import importlib
import pkgutil

from .base import (
    AdapterContext,
    AdapterError,
    BuiltInput,
    DesignAdapter,
    DesignUnit,
    get_adapter,
    register_adapter,
    registered_adapters,
)
from .manual import ManualAdapter

_SKIP = {"base", "manual", "requirements"}

for _m in pkgutil.iter_modules(__path__):
    if _m.name not in _SKIP and not _m.name.startswith("_"):
        importlib.import_module(f"{__name__}.{_m.name}")


def adapter_for(element_type: str, *, manual: bool = False) -> DesignAdapter:
    """Adapter de modelo del tipo; `ManualAdapter` si no hay o si la petición trae `input`."""
    if not manual:
        a = get_adapter(element_type)
        if a is not None:
            return a
    return ManualAdapter(element_type)


def requirements_for(element_type: str):
    """Requisitos del tipo: los del adapter de modelo, o los de entrada manual."""
    return adapter_for(element_type).requirements


def manual_requirements_for(element_type: str):
    return ManualAdapter(element_type).requirements


__all__ = [
    "manual_requirements_for",
    "requirements_for",
    "AdapterContext",
    "AdapterError",
    "BuiltInput",
    "DesignAdapter",
    "DesignUnit",
    "ManualAdapter",
    "adapter_for",
    "get_adapter",
    "register_adapter",
    "registered_adapters",
]
