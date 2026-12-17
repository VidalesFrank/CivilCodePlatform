"""Datos base de diseño del proyecto (flujo de proyecto, sección 2).

`DesignSettingsInput` es lo que digita el ingeniero (PUT /projects/{id}/design-settings) y lo que se
guarda en `projects.design_settings`. Todo es opcional: lo que no se digita se completa al resolver
(`services.design_settings.resolve`) desde el municipio (hoja de la empresa + Apéndice A-4), las tablas de NSR-10 o los
valores por defecto del motor, y cada valor resuelto lleva su fuente.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

Dissipation = Literal["DES", "DMO", "DMI"]
PerfilSuelo = Literal["A", "B", "C", "D", "E", "F"]
GrupoUso = Literal["I", "II", "III", "IV"]
Zona = Literal["baja", "intermedia", "alta"]
Fuente = Literal["usuario", "municipio", "tabla", "por defecto", "sin definir"]

FAMILIAS = ("cimentacion", "columnas", "vigas", "muros", "losas")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SismoInput(_Strict):
    """Amenaza sísmica, suelo (efectos locales), uso y sistema estructural (NSR-10 A.2, A.3)."""

    municipio_codigo: str | None = Field(
        default=None, pattern=r"^\d{5}$",
        description="Código DIVIPOLA del municipio; autocompleta Aa, Av, Ae, Ad y zona",
    )
    Aa: float | None = Field(default=None, gt=0, le=1, description="Coeficiente de aceleración horizontal pico efectiva (A.2.2)")
    Av: float | None = Field(default=None, gt=0, le=1, description="Coeficiente de velocidad horizontal pico efectiva (A.2.2)")
    Ae: float | None = Field(default=None, gt=0, le=1, description="Aceleración pico efectiva reducida para seguridad limitada (A.10.3)")
    Ad: float | None = Field(default=None, gt=0, le=1, description="Aceleración pico efectiva para el umbral de daño (A.12.2)")
    zona: Zona | None = Field(default=None, description="Zona de amenaza sísmica (A.2.3)")
    perfil_suelo: PerfilSuelo | None = Field(default=None, description="Tipo de perfil de suelo (A.2.4, Tabla A.2.4-1)")
    Fa: float | None = Field(default=None, gt=0, le=5, description="Coeficiente de amplificación en periodos cortos (Tabla A.2.4-3) o de la microzonificación")
    Fv: float | None = Field(default=None, gt=0, le=5, description="Coeficiente de amplificación en periodos intermedios (Tabla A.2.4-4) o de la microzonificación")
    microzonificacion: str | None = Field(default=None, max_length=255, description="Estudio de microzonificación usado (si Fa/Fv vienen de él)")
    grupo_uso: GrupoUso | None = Field(default=None, description="Grupo de uso de la edificación (A.2.5.1)")
    I: float | None = Field(default=None, ge=1.0, le=1.5, description="Coeficiente de importancia (Tabla A.2.5-1)")  # noqa: E741
    sistema_estructural: str | None = Field(default=None, max_length=255, description="Descripción libre (legado); prefiere `sistema_id`")
    sistema_id: str | None = Field(
        default=None, max_length=64,
        description="ID del sistema estructural del catálogo (GET /reference/structural-systems)",
    )
    R0: float | None = Field(default=None, gt=0, le=8, description="Coeficiente de disipación de energía básico R0 (Tablas A.3-1 a A.3-4). Autocompleta del `sistema_id` si está vacío.")
    phi_a: float | None = Field(default=None, ge=0.5, le=1.0, description="Factor por irregularidad en altura (A.3.3.1); 1.00, 0.90 ó 0.80")
    phi_p: float | None = Field(default=None, ge=0.5, le=1.0, description="Factor por irregularidad en planta (A.3.3.2); 1.00, 0.90 ó 0.80")
    phi_r: float | None = Field(default=None, ge=0.5, le=1.0, description="Factor de redundancia (A.3.3.3); 1.00, 0.875 ó 0.75")
    disipacion: Dissipation | None = Field(default=None, description="Capacidad de disipación de energía (A.3.1.3): DES, DMO o DMI; autocompleta del sistema si está vacío")


class PorFamilia(_Strict):
    """Un valor por familia de elementos."""

    cimentacion: float | None = Field(default=None, description="Zapatas, dados, pilas y vigas de amarre")
    columnas: float | None = None
    vigas: float | None = None
    muros: float | None = Field(default=None, description="Muros estructurales, de contención y de sótano")
    losas: float | None = Field(default=None, description="Losas, nervios y escaleras")


class MaterialesInput(_Strict):
    """Materiales por defecto (NSR-10 Título C)."""

    fc_MPa: PorFamilia = Field(default_factory=PorFamilia, description="f'c del concreto por familia (MPa); C.1.1.1: ≥ 17 MPa")
    fy_MPa: float | None = Field(default=None, ge=240, le=550, description="fy del refuerzo longitudinal (MPa)")
    fyt_MPa: float | None = Field(default=None, ge=240, le=550, description="fyt del refuerzo transversal (MPa); por defecto = fy")
    recubrimiento_mm: PorFamilia = Field(default_factory=PorFamilia, description="Recubrimiento libre por familia (mm); por defecto el del módulo según C.7.7.1")

    @field_validator("fc_MPa")
    @classmethod
    def _fc_range(cls, v: PorFamilia) -> PorFamilia:
        for k in FAMILIAS:
            x = getattr(v, k)
            if x is not None and not 17.0 <= x <= 100.0:
                raise ValueError(f"f'c de {k} fuera de rango: {x} MPa (17 a 100 MPa; C.1.1.1)")
        return v

    @field_validator("recubrimiento_mm")
    @classmethod
    def _cover_range(cls, v: PorFamilia) -> PorFamilia:
        for k in FAMILIAS:
            x = getattr(v, k)
            if x is not None and not 10.0 <= x <= 150.0:
                raise ValueError(f"Recubrimiento de {k} fuera de rango: {x} mm (10 a 150 mm)")
        return v


class SueloInput(_Strict):
    """Estudio de suelos (NSR-10 Título H): zapatas, dados, pilas, muros de contención y de sótano."""

    estudio: str | None = Field(default=None, max_length=255, description="Referencia del estudio de suelos")
    q_adm_static_kPa: float | None = Field(default=None, gt=0, le=10000, description="Capacidad admisible para cargas de servicio (kPa)")
    q_adm_seismic_kPa: float | None = Field(default=None, gt=0, le=10000, description="Capacidad admisible para combinaciones con sismo (kPa)")
    q_adm_is_net: bool | None = Field(default=None, description="La capacidad admisible es neta (se descuenta γ·Df)")
    gamma_kN_m3: float | None = Field(default=None, gt=0, le=30, description="Peso unitario del suelo γ (kN/m³)")
    gamma_sat_kN_m3: float | None = Field(default=None, gt=0, le=30, description="Peso unitario saturado (kN/m³)")
    mu_base: float | None = Field(default=None, gt=0, le=1.5, description="Coeficiente de fricción suelo-base μ")
    Df_m: float | None = Field(default=None, ge=0, le=30, description="Profundidad de desplante por defecto Df (m)")
    phi_deg: float | None = Field(default=None, ge=0, lt=60, description="Ángulo de fricción interna φ' (°)")
    K0: float | None = Field(default=None, gt=0, le=3, description="Coeficiente de empuje en reposo K0")
    nivel_freatico_m: float | None = Field(default=None, ge=0, le=100, description="Profundidad del nivel freático bajo el terreno (m)")
    a_max_g: float | None = Field(default=None, ge=0, le=2, description="Aceleración máxima del terreno para empujes sísmicos (g), según el estudio (H.6)")


class EmpresaInput(_Strict):
    """Criterios de empresa (`DesignOptions`)."""

    umbral_cd: float | None = Field(default=None, ge=0.5, le=1.2, description="Umbral de capacidad/demanda para aceptar una verificación")
    allowed_bars: list[str] | None = Field(default=None, description="Catálogo de barras permitido (p. ej. ['#4', '#5', '#6']); vacío = todas")
    aggregate_max_mm: float | None = Field(default=None, ge=5, le=75, description="Tamaño máximo del agregado (mm)")
    preferencias: dict[str, Any] = Field(default_factory=dict, description="Preferencias de armado (`DesignOptions.company`)")

    @field_validator("allowed_bars")
    @classmethod
    def _bars(cls, v: list[str] | None) -> list[str] | None:
        if not v:
            return None
        from engine.design.common.rebar import BARS

        bad = [b for b in v if b not in BARS]
        if bad:
            raise ValueError(f"Barras desconocidas: {bad}; catálogo: {list(BARS)}")
        return list(dict.fromkeys(v))


SectionKind = Literal["beam", "joist", "column"]


class DesignSettingsInput(_Strict):
    """Datos base de diseño que digita el ingeniero (todo opcional)."""

    sismo: SismoInput = Field(default_factory=SismoInput)
    materiales: MaterialesInput = Field(default_factory=MaterialesInput)
    suelo: SueloInput = Field(default_factory=SueloInput)
    empresa: EmpresaInput = Field(default_factory=EmpresaInput)
    # Clasificación manual por `sectionName` del modelo ETABS. Sobreescribe la
    # heurística por prefijo (`V_...` → beam, `N_...` → joist) en el adapter de
    # despiece. Permite al ingeniero marcar explícitamente qué secciones son
    # nervios para que reciban combos de gravedad (NSR-10 C.9.2.1) y no sismo.
    section_classification: dict[str, SectionKind] = Field(
        default_factory=dict,
        description="Mapa sectionName → 'beam' | 'joist' | 'column' (override manual)",
    )


class ValorResuelto(BaseModel):
    valor: Any = None
    fuente: Fuente
    nota: str | None = None


class MunicipioPublic(BaseModel):
    codigo: str
    municipio: str
    departamento: str
    Aa: float
    Av: float
    Ae: float
    Ad: float
    zona: Zona


class DesignSettingsPublic(BaseModel):
    """GET/PUT /projects/{id}/design-settings.

    - `entrada`: lo digitado por el ingeniero (se reenvía tal cual en el PUT).
    - `resuelto`: cada dato con `valor`, `fuente` (usuario | municipio | tabla | por defecto |
      sin definir) y `nota`; grupos sismo, materiales (fc_MPa y recubrimiento_mm por familia),
      suelo y empresa.
    - `advertencias`: incoherencias que no impiden guardar (p. ej. zona distinta a la de Aa/Av).
    """

    project_id: UUID
    entrada: DesignSettingsInput
    resuelto: dict[str, dict[str, Any]]
    advertencias: list[str]
    municipio: MunicipioPublic | None = None
    updated_at: datetime | None = None


class SeismicReference(BaseModel):
    """GET /reference/seismic: datos del municipio + Fa/Fv (A.2.4) para un perfil de suelo."""

    municipio: MunicipioPublic
    perfil: PerfilSuelo | None = None
    Fa: float | None = None
    Fv: float | None = None
    grupo_uso: GrupoUso | None = None
    I: float | None = None  # noqa: E741
    disipacion_sugerida: Dissipation
    notas: list[str] = Field(default_factory=list)
