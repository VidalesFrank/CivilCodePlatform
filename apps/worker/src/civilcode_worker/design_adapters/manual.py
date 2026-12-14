"""Adapter de entrada manual: la entrada del módulo llega en JSON en la petición.

Se usa para todos los tipos sin adapter de modelo (pilas, dados, nervios, losas, escaleras,
vigas de fundación, muros de contención / sótano / no estructurales) y, en cualquier tipo,
cuando la petición trae `input` (p. ej. para re-diseñar con datos editados por el ingeniero).

- `input`: JSON de la clase de entrada del motor (ver `GET /design-types`). Si el tipo
  tiene varias variantes (losa en una/dos direcciones, nervio/panel), indicar `variant`.
- `demands`: lista de `Demand` (o `WallDemand`) en convención del motor (P > 0 compresión).
"""

from __future__ import annotations

from civilcode_api.engine_bridge.catalog import decode_variant

from .base import AdapterContext, AdapterError, BuiltInput, DesignAdapter, DesignUnit, deep_merge, manual_demands


class ManualAdapter(DesignAdapter):
    source = "manual"
    description = "Entrada del módulo en JSON (`input`) + demandas en convención del motor (`demands`)."

    def __init__(self, element_type: str = "") -> None:
        self.element_type = element_type  # type: ignore[misc]

    @property
    def requirements(self):  # type: ignore[override]
        from civilcode_api.engine_bridge.catalog import get_spec

        from .requirements import manual_requirements

        try:
            demands_required = get_spec(self.element_type).demands_required
        except (ValueError, LookupError):
            demands_required = True
        return manual_requirements(self.element_type, demands_required)

    def plan(self, ctx: AdapterContext) -> list[DesignUnit]:
        row = ctx.row
        if row.manual_input is None:
            raise AdapterError(
                f"El tipo '{row.element_type}' no tiene adapter de modelo: envíe la entrada del módulo en `input` "
                "(esquema en GET /design-types)."
            )
        key = row.group_key or row.label or "manual"
        return [DesignUnit(key=key, label=row.label or key, element_ids=[str(x) for x in row.element_ids or []])]

    def build(self, ctx: AdapterContext, unit: DesignUnit) -> BuiltInput:
        data = deep_merge(dict(ctx.row.manual_input or {}), ctx.params.get("input_overrides") or {})
        inp = decode_variant(ctx.spec.input_variants, data, "input")
        demands = manual_demands(ctx)
        if demands is None and ctx.spec.demands_required:
            raise AdapterError(
                f"El módulo '{ctx.row.element_type}' requiere demandas: envíe `demands` "
                "(convención del motor: P > 0 compresión)."
            )
        return BuiltInput(inp=inp, demands=demands, notes=["Entrada manual (JSON de la petición)"])
