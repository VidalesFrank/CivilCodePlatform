"""Empalmes del refuerzo de muros por nivel de disipación (03_muros.md §12).

- DES (C.21.9.2.4): refuerzo desarrollado/empalmado para fy a tracción según C.12; donde la
  fluencia del refuerzo longitudinal es probable por desplazamientos laterales, ld × 1.25
  (C.21.9.2.4c). Mecánicos tipo 1 y soldados no se permiten en esa zona (C.21.9.2.4d →
  C.21.1.6.2, C.21.1.7.1); tipo 2 en cualquier sitio.
- DMO: lo mismo (C.21.4.4 exige C.21.9 sin excepción en este punto); la empresa puede sustituir
  el factor y la restricción (se informa en una nota).
- DMI (C.14.3, C.12.15): traslapo clase B, sin factor; mecánicos según C.12.14.3 (1.25fy).

Zona de fluencia probable: desde la sección crítica hasta max(lw, Mu/4Vu) (misma altura de
C.21.9.6.2b). (pendiente: C.21.9.2.4(c) no fija la altura de la zona donde la fluencia es
probable; se adopta la de C.21.9.6.2(b) como criterio CivilCode). Traslapos: clase B (C.12.15.1) salvo que se pruebe la A.
El horizontal se trata como barra superior (ψt = 1.3, > 300 mm de concreto fresco debajo).
"""

from __future__ import annotations

from ..common.calc import Calc
from ..common.development import SpliceClass, ld_simplified, splice_class, splice_tension
from ..common.materials import Materials
from ..common.rebar import Bar
from .levels import LevelRules


def yield_zone_height(lw_mm: float, Mu_kNm: float, Vu_kN: float) -> Calc:
    """Altura de la zona de fluencia probable sobre la sección crítica, en mm."""
    mv = abs(Mu_kNm) / (4.0 * abs(Vu_kN)) * 1000.0 if abs(Vu_kN) > 1e-9 else 0.0
    val = max(lw_mm, mv)
    return Calc(val, "mm", "C.21.9.2.4(c) (altura: criterio CivilCode = C.21.9.6.2(b))",
                f"hp = max(lw = {lw_mm:.0f}, Mu/(4Vu) = {mv:.0f}) = {val:.0f} mm")


def lap_required(b: Bar, mat: Materials, lr: LevelRules, *, in_yield_zone: bool, longitudinal: bool,
                 fraction_spliced: float = 1.0) -> Calc:
    """Traslapo a tracción requerido: clase·(factor·ld). Factor 1.25 solo para longitudinal en zona de fluencia."""
    ld = ld_simplified(b, mat, favorable=True, top=not longitudinal)
    k = lr.ld_yield_factor if (in_yield_zone and longitudinal) else 1.0
    klass = splice_class(1.0, fraction_spliced)  # As,prov/As,req desconocido ⇒ clase B salvo dato
    sp = splice_tension(k * ld.value, klass)
    eq = (f"{ld.equation}; factor zona de fluencia = {k:.2f}; clase {klass}: "
          f"{'1.3' if klass == SpliceClass.B else '1.0'}·{k:.2f}·{ld.value:.0f} = {sp.value:.0f} mm")
    return Calc(sp.value, "mm", lr.splice_clause, eq)
