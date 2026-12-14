"""Ganchos estándar y diámetros de doblado — NSR-10 C.7.1, C.7.2, C.21.1."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .rebar import Bar


class HookKind(StrEnum):
    LONG_180 = "long_180"  # barra longitudinal 180°
    LONG_90 = "long_90"  # barra longitudinal 90°
    TIE_90 = "tie_90"  # estribo / fleje 90°
    TIE_135 = "tie_135"  # estribo / fleje 135°
    SEISMIC = "seismic"  # gancho sísmico 135° (C.21.1)


@dataclass(frozen=True)
class Hook:
    kind: HookKind
    extension_mm: float  # extensión recta después del doblez
    bend_inner_diameter_mm: float
    clause: str


def standard_hook(b: Bar, kind: HookKind) -> Hook:
    db = b.db_mm
    if kind in (HookKind.LONG_180, HookKind.LONG_90):
        d_bend = (6.0 if b.number <= 8 else 8.0 if b.number <= 11 else 10.0) * db  # C.7.2.1
        ext = max(4.0 * db, 65.0) if kind == HookKind.LONG_180 else 12.0 * db  # C.7.1.1/2
        return Hook(kind, ext, d_bend, "C.7.1.1-2, C.7.2.1")
    if b.number > 8:
        raise ValueError(f"Estribos/flejes hasta #8 (C.7.1.3); recibido {b.label}")
    d_bend = 4.0 * db if b.number <= 5 else 6.0 * db  # C.7.2.2
    if kind == HookKind.TIE_90:
        ext = 6.0 * db if b.number <= 5 else 12.0 * db  # C.7.1.3(a)(b)
        return Hook(kind, ext, d_bend, "C.7.1.3, C.7.2.2")
    if kind == HookKind.TIE_135:
        return Hook(kind, 6.0 * db, d_bend, "C.7.1.3(c), C.7.2.2")
    # Gancho sísmico: 135°, extensión 6db ≥ 75 mm (C.21.1 definiciones)
    return Hook(kind, max(6.0 * db, 75.0), d_bend, "C.21.1, C.7.2.2")
