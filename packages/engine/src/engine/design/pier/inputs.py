"""Entradas y refuerzo de pilas preexcavadas (caissons) — NSR-10 Títulos C y H.

Unidades: geometría del elemento en m; recubrimientos y diámetros de barra en mm; fuerzas
en kN y momentos en kN·m; esfuerzos del suelo en kPa (= kN/m²).

Demandas (`engine.design.Demand`), fuerzas en la cabeza de la pila (o en estaciones a lo
largo de ella, `station_m` = profundidad medida desde la cabeza):
    P  > 0 compresión (ETABS Pier/Element Forces se invierten UNA vez al importar).
    M2, M3 momentos en dos ejes ortogonales cualesquiera: la sección es circular, así que
       la demanda es el VECTOR RESULTANTE √(M2² + M3²) (corrige ARCO, que tomaba
       max(|MX|, |MY|): −29 % de demanda con MX = MY).
    V2, V3 cortantes ortogonales: Vu = √(V2² + V3²) (ídem).

Servicio vs. último (separación estricta, §3.1.4 de 04_pilas_pilotes.md):
    `service_combos`  → verificaciones geotécnicas (capacidades admisibles del Título H) y
                         esfuerzos axiales de servicio [EMPRESA].
    `factored_combos` → verificaciones estructurales (P-M, cortante, tracción, Título C).
Toda combinación del DemandSet debe estar en exactamente una de las dos listas.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from ..common.hooks import HookKind
from ..common.materials import Materials
from ..common.rebar import Bar, bar


class TransverseKind(StrEnum):
    SPIRAL = "spiral"  # espiral continua: φ = 0.75 y 0.85·P₀ (C.9.3.2.2a, C.10.3.6.1)
    HOOPS = "hoops"  # aros circulares cerrados: φ = 0.65 y 0.80·P₀


@dataclass(frozen=True)
class PierGeometry:
    """Pila circular maciza o hueca, con o sin campana.

    bell_D_m: diámetro de la campana (None ⇒ sin campana: área de punta = π·D²/4; ARCO usaba 0).
    hollow_wall_m: espesor del anillo de una pila hueca (None ⇒ maciza). El hueco se descuenta
        en P-M, cortante y esfuerzos; la punta se supone cerrada (tapón de concreto).
    unsupported_length_m: tramo superior sin soporte lateral del suelo (aire, agua, suelo
        licuable o muy blando) — C.21.12.4.4(b) lo suma a la zona confinada.
    fixity_depth_m: profundidad bajo la cabeza a la que el momento se anula (estudio de
        interacción suelo-estructura). La longitud armada cubre z(M=0) + ld (C.12.10.3); None ⇒
        solo los mínimos de la Tabla C.15.11-1 y las estaciones con momento.
    geotech_long_length_m: longitud armada indicada por el estudio geotécnico. Sin tracción es
        un mínimo adicional ("a menos que el estudio geotécnico indique una longitud mayor",
        Tabla C.15.11-1); con tracción reemplaza la longitud total (C.15.11.3(c)).
    """

    D_m: float
    length_m: float
    bell_D_m: float | None = None
    hollow_wall_m: float | None = None
    unsupported_length_m: float = 0.0
    fixity_depth_m: float | None = None
    geotech_long_length_m: float | None = None
    label: str = ""

    def __post_init__(self) -> None:
        if self.D_m <= 0 or self.length_m <= 0:
            raise ValueError("D_m y length_m deben ser > 0")
        if self.bell_D_m is not None and self.bell_D_m < self.D_m:
            raise ValueError("La campana debe tener diámetro ≥ D del fuste")
        if self.hollow_wall_m is not None and not 0 < self.hollow_wall_m < self.D_m / 2:
            raise ValueError("hollow_wall_m debe estar entre 0 y D/2")
        if self.unsupported_length_m < 0:
            raise ValueError("unsupported_length_m debe ser ≥ 0")
        if self.geotech_long_length_m is not None and not 0 < self.geotech_long_length_m <= self.length_m:
            raise ValueError("geotech_long_length_m debe estar entre 0 y length_m")

    @property
    def D_mm(self) -> float:
        return self.D_m * 1e3

    @property
    def hole_D_mm(self) -> float | None:
        if self.hollow_wall_m is None:
            return None
        return (self.D_m - 2 * self.hollow_wall_m) * 1e3

    @property
    def Ag_mm2(self) -> float:
        """Área neta del fuste (anillo si es hueca)."""
        a = math.pi * self.D_mm**2 / 4.0
        if self.hole_D_mm is not None:
            a -= math.pi * self.hole_D_mm**2 / 4.0
        return a

    @property
    def tip_area_m2(self) -> float:
        """Área de punta: campana si existe; si no, el fuste completo (criterio ARCO documentado)."""
        d = self.bell_D_m if self.bell_D_m is not None else self.D_m
        return math.pi * d**2 / 4.0


@dataclass(frozen=True)
class GeotechParams:
    """Capacidades ADMISIBLES del estudio de suelos (ya incluyen el FS del Título H).

    q_tip_*: esfuerzo admisible en la punta (kPa); f_shaft_*: fricción admisible (kPa).
    *_seismic None ⇒ se usa el estático (conservador). f_shaft_uplift_kPa None ⇒ la pila
    no tiene capacidad a tracción declarada: cualquier tracción de servicio NO cumple.
    friction_length_m: longitud efectiva de fuste que aporta fricción (None ⇒ length_m).
    include_self_weight: suma el peso propio de la pila a la compresión de servicio y lo
    resta de la tracción (γc·Ag·L).
    """

    q_tip_static_kPa: float
    f_shaft_kPa: float
    q_tip_seismic_kPa: float | None = None
    f_shaft_seismic_kPa: float | None = None
    f_shaft_uplift_kPa: float | None = None
    friction_length_m: float | None = None
    include_self_weight: bool = False
    gamma_c_kN_m3: float = 24.0

    def __post_init__(self) -> None:
        if self.q_tip_static_kPa < 0 or self.f_shaft_kPa < 0:
            raise ValueError("Capacidades geotécnicas negativas")


@dataclass(frozen=True)
class PierInput:
    geometry: PierGeometry
    materials: Materials
    service_combos: tuple[str, ...]
    factored_combos: tuple[str, ...]
    geotech: GeotechParams | None = None
    transverse_kind: TransverseKind = TransverseKind.SPIRAL
    cover_mm: float = 75.0  # C.7.7.1(a): libre al refuerzo transversal, vaciado contra el suelo
    # Nota de la Tabla C.15.11-1: rótula plástica prevista en la cabeza (None ⇒ valor por defecto
    # del nivel en levels.py; en DMI la Nota no aplica)
    head_plastic_hinge: bool | None = None
    # C.21.12.4.6: pilotes que soportan edificaciones de uno o dos pisos con muros de carga de
    # aporticamiento ligero ⇒ exentos del refuerzo transversal de C.21.12.4.4 y C.21.12.4.5 (solo DES).
    # Es un dato del proyecto que el ingeniero declara; nunca se supone.
    light_building_exemption: bool = False

    def __post_init__(self) -> None:
        if self.cover_mm < 75.0:
            raise ValueError("C.7.7.1(a): recubrimiento libre contra el suelo ≥ 75 mm")
        if set(self.service_combos) & set(self.factored_combos):
            raise ValueError("Una combinación no puede ser de servicio y mayorada a la vez")


@dataclass(frozen=True)
class PierReinforcement:
    """Refuerzo de la pila.

    pitch_conf_mm: paso de la espiral / separación de aros en la zona superior: la mayor entre
        la de la Tabla C.15.11-1 (1.20 m DES/DMO, 0.60 m DMI), la de C.21.12.4.4 (DES) y la de
        rótula (Nota de la Tabla). Un solo paso en toda esa zona (conservador si la zona sísmica
        excede la de la Tabla).
    pitch_mm: paso/separación en el resto de la zona armada.
    conf_length_m: longitud de la zona superior provista desde la cabeza (None ⇒ la requerida).
    long_length_m: longitud del refuerzo longitudinal desde la cabeza (None ⇒ toda la pila).
    hook: gancho de los aros (None = no declarado, no se verifica; espiral: no aplica).
    splice_length_mm: salida de diseño/verificación (traslapo clase B), se ignora como entrada.
    """

    n_bars: int
    bar: str
    transverse_bar: str
    pitch_conf_mm: float
    pitch_mm: float
    conf_length_m: float | None = None
    long_length_m: float | None = None
    hook: HookKind | None = None
    splice_length_mm: float | None = None

    def __post_init__(self) -> None:
        bar(self.bar)
        bar(self.transverse_bar)
        if self.n_bars < 3:
            raise ValueError("n_bars debe ser ≥ 3")
        if self.pitch_conf_mm <= 0 or self.pitch_mm <= 0:
            raise ValueError("Los pasos del refuerzo transversal deben ser > 0")

    @property
    def main(self) -> Bar:
        return bar(self.bar)

    @property
    def tie(self) -> Bar:
        return bar(self.transverse_bar)

    @property
    def Ast_mm2(self) -> float:
        return self.n_bars * self.main.area_mm2

    def describe(self) -> str:
        return (f"{self.n_bars}{self.bar} + {self.transverse_bar} @ {self.pitch_conf_mm:.0f} (zona sup.) / "
                f"{self.pitch_mm:.0f} mm")
