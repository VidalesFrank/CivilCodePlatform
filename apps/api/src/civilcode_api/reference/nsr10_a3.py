"""Sistemas estructurales NSR-10 Título A (Tablas A.3-1 a A.3-4) y cálculo de R.

A.3.3 fórmula:
    R = R₀ · φₐ · φₚ · φᵣ

donde:
    R₀     coeficiente de disipación de energía básico (Tablas A.3-1 a A.3-4)
    φₐ     coeficiente por irregularidad en altura (A.3.3.1)
    φₚ     coeficiente por irregularidad en planta (A.3.3.2)
    φᵣ     coeficiente de redundancia en el sistema (A.3.3.3)

Scope inicial: sistemas de **concreto reforzado** (los más usados en edificación
colombiana) y mampostería. Acero y madera pueden agregarse siguiendo el mismo
contrato. Cuando una capacidad de disipación tiene limitaciones de uso por zona
(A.3.1.3), se guarda en `zonas_permitidas`; el consumidor puede validar la
combinación antes de aceptar la selección.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Material = Literal["concreto_reforzado", "mamposteria", "acero_estructural", "madera"]
Dissipation = Literal["DMI", "DMO", "DES"]
FamiliaSistema = Literal["porticos", "muros_carga", "combinado", "dual"]
Zona = Literal["baja", "intermedia", "alta"]


@dataclass(frozen=True)
class SistemaEstructural:
    """Entrada de la Tabla A.3-1…A.3-4 con R₀ y limitaciones.

    - `id`: identificador estable para persistir en `projects.design_settings.sismo.sistema_id`.
    - `R0`: Coeficiente de disipación básico (col. 3 de las tablas).
    - `Omega0`: Coeficiente de sobrerresistencia (col. 4) — informativo, usado en
      diseño por capacidad.
    - `Cd`: Coeficiente de amplificación de desplazamientos (col. 5) — útil para
      verificar derivas con el espectro reducido.
    - `altura_max_m`: altura máxima permitida (A.3.2.1); None = sin límite por tabla.
    - `zonas_permitidas`: zonas de amenaza sísmica en las que se permite el
      sistema (A.3.1.3 + notas de cada tabla).
    """

    id: str
    familia: FamiliaSistema
    material: Material
    disipacion: Dissipation
    R0: float
    Omega0: float
    Cd: float
    altura_max_m: float | None
    zonas_permitidas: tuple[Zona, ...]
    descripcion: str
    tabla: str
    notas: tuple[str, ...] = field(default_factory=tuple)


# ─────────────────────────────────────────────────────────────────────────────
# Tabla A.3-1  —  Sistema de pórtico resistente a momentos
# ─────────────────────────────────────────────────────────────────────────────

_PORTICOS: tuple[SistemaEstructural, ...] = (
    SistemaEstructural(
        id="portico_concreto_DMI",
        familia="porticos",
        material="concreto_reforzado",
        disipacion="DMI",
        R0=2.5, Omega0=3.0, Cd=2.5,
        altura_max_m=None,
        zonas_permitidas=("baja",),
        descripcion="Pórtico resistente a momentos de concreto reforzado — DMI (capacidad mínima)",
        tabla="A.3-1",
        notas=("Sólo permitido en zona de amenaza sísmica baja (A.3.1.3).",),
    ),
    SistemaEstructural(
        id="portico_concreto_DMO",
        familia="porticos",
        material="concreto_reforzado",
        disipacion="DMO",
        R0=5.0, Omega0=3.0, Cd=4.5,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia"),
        descripcion="Pórtico resistente a momentos de concreto reforzado — DMO (capacidad moderada)",
        tabla="A.3-1",
        notas=("No se permite en zona de amenaza sísmica alta como único sistema (A.3.1.3).",),
    ),
    SistemaEstructural(
        id="portico_concreto_DES",
        familia="porticos",
        material="concreto_reforzado",
        disipacion="DES",
        R0=7.0, Omega0=3.0, Cd=5.5,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia", "alta"),
        descripcion="Pórtico resistente a momentos de concreto reforzado — DES (capacidad especial)",
        tabla="A.3-1",
        notas=(),
    ),
    SistemaEstructural(
        id="portico_acero_DMI",
        familia="porticos",
        material="acero_estructural",
        disipacion="DMI",
        R0=3.0, Omega0=3.0, Cd=3.0,
        altura_max_m=None,
        zonas_permitidas=("baja",),
        descripcion="Pórtico resistente a momentos de acero — DMI",
        tabla="A.3-1",
        notas=("Sólo zona baja (A.3.1.3).",),
    ),
    SistemaEstructural(
        id="portico_acero_DMO",
        familia="porticos",
        material="acero_estructural",
        disipacion="DMO",
        R0=4.5, Omega0=3.0, Cd=4.0,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia"),
        descripcion="Pórtico resistente a momentos de acero — DMO",
        tabla="A.3-1",
        notas=(),
    ),
    SistemaEstructural(
        id="portico_acero_DES",
        familia="porticos",
        material="acero_estructural",
        disipacion="DES",
        R0=7.0, Omega0=3.0, Cd=5.5,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia", "alta"),
        descripcion="Pórtico resistente a momentos de acero — DES",
        tabla="A.3-1",
        notas=(),
    ),
)

# ─────────────────────────────────────────────────────────────────────────────
# Tabla A.3-2  —  Sistema de muros de carga
# ─────────────────────────────────────────────────────────────────────────────

_MUROS_CARGA: tuple[SistemaEstructural, ...] = (
    SistemaEstructural(
        id="muros_concreto_DMI",
        familia="muros_carga",
        material="concreto_reforzado",
        disipacion="DMI",
        R0=2.5, Omega0=2.5, Cd=2.5,
        altura_max_m=30.0,
        zonas_permitidas=("baja",),
        descripcion="Muros estructurales de concreto reforzado — DMI",
        tabla="A.3-2",
        notas=("Altura máxima 30 m en zona de amenaza baja.",),
    ),
    SistemaEstructural(
        id="muros_concreto_DMO",
        familia="muros_carga",
        material="concreto_reforzado",
        disipacion="DMO",
        R0=4.0, Omega0=2.5, Cd=3.5,
        altura_max_m=50.0,
        zonas_permitidas=("baja", "intermedia"),
        descripcion="Muros estructurales de concreto reforzado — DMO",
        tabla="A.3-2",
        notas=("Altura máxima 50 m en zona intermedia.",),
    ),
    SistemaEstructural(
        id="muros_concreto_DES",
        familia="muros_carga",
        material="concreto_reforzado",
        disipacion="DES",
        R0=5.0, Omega0=2.5, Cd=5.0,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia", "alta"),
        descripcion="Muros estructurales de concreto reforzado — DES",
        tabla="A.3-2",
        notas=(),
    ),
    SistemaEstructural(
        id="mamposteria_confinada",
        familia="muros_carga",
        material="mamposteria",
        disipacion="DMI",
        R0=1.5, Omega0=2.5, Cd=1.5,
        altura_max_m=15.0,
        zonas_permitidas=("baja", "intermedia"),
        descripcion="Mampostería confinada con dinteles y columnetas de concreto (Título D)",
        tabla="A.3-2",
        notas=("Altura típica ≤ 15 m / 4-5 pisos en zona intermedia.",),
    ),
    SistemaEstructural(
        id="mamposteria_reforzada_DMI",
        familia="muros_carga",
        material="mamposteria",
        disipacion="DMI",
        R0=2.5, Omega0=2.5, Cd=2.5,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia"),
        descripcion="Mampostería reforzada con refuerzo embebido en celdas (Título D) — DMI",
        tabla="A.3-2",
        notas=(),
    ),
    SistemaEstructural(
        id="mamposteria_reforzada_DMO",
        familia="muros_carga",
        material="mamposteria",
        disipacion="DMO",
        R0=3.5, Omega0=2.5, Cd=3.0,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia"),
        descripcion="Mampostería reforzada — DMO",
        tabla="A.3-2",
        notas=(),
    ),
)

# ─────────────────────────────────────────────────────────────────────────────
# Tabla A.3-3  —  Sistema combinado (pórtico + muros, muros no son dual)
# ─────────────────────────────────────────────────────────────────────────────

_COMBINADO: tuple[SistemaEstructural, ...] = (
    SistemaEstructural(
        id="combinado_portico_muros_concreto_DMO",
        familia="combinado",
        material="concreto_reforzado",
        disipacion="DMO",
        R0=4.5, Omega0=2.5, Cd=4.0,
        altura_max_m=50.0,
        zonas_permitidas=("baja", "intermedia"),
        descripcion="Sistema combinado — pórticos DMO + muros estructurales DMO de concreto",
        tabla="A.3-3",
        notas=("Los pórticos no cumplen el 25 % del cortante (de lo contrario sería dual).",),
    ),
    SistemaEstructural(
        id="combinado_portico_muros_concreto_DES",
        familia="combinado",
        material="concreto_reforzado",
        disipacion="DES",
        R0=5.5, Omega0=2.5, Cd=5.0,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia", "alta"),
        descripcion="Sistema combinado — pórticos DES + muros estructurales DES de concreto",
        tabla="A.3-3",
        notas=(),
    ),
)

# ─────────────────────────────────────────────────────────────────────────────
# Tabla A.3-4  —  Sistema dual (pórtico con capacidad propia + muros)
# ─────────────────────────────────────────────────────────────────────────────

_DUAL: tuple[SistemaEstructural, ...] = (
    SistemaEstructural(
        id="dual_portico_muros_concreto_DMO",
        familia="dual",
        material="concreto_reforzado",
        disipacion="DMO",
        R0=6.0, Omega0=2.5, Cd=5.0,
        altura_max_m=50.0,
        zonas_permitidas=("baja", "intermedia"),
        descripcion="Sistema dual — pórticos DMO + muros DMO de concreto; pórtico toma ≥ 25 % del cortante",
        tabla="A.3-4",
        notas=(
            "Pórtico resiste al menos 25 % del cortante sísmico en cada dirección (A.3.2.1.2).",
        ),
    ),
    SistemaEstructural(
        id="dual_portico_muros_concreto_DES",
        familia="dual",
        material="concreto_reforzado",
        disipacion="DES",
        R0=7.0, Omega0=2.5, Cd=5.5,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia", "alta"),
        descripcion="Sistema dual — pórticos DES + muros DES de concreto; pórtico toma ≥ 25 % del cortante",
        tabla="A.3-4",
        notas=("Pórtico resiste al menos 25 % del cortante (A.3.2.1.2).",),
    ),
    SistemaEstructural(
        id="dual_portico_muros_acero_DES",
        familia="dual",
        material="acero_estructural",
        disipacion="DES",
        R0=7.0, Omega0=2.5, Cd=5.5,
        altura_max_m=None,
        zonas_permitidas=("baja", "intermedia", "alta"),
        descripcion="Sistema dual — pórticos de acero DES + muros DES; pórtico ≥ 25 % del cortante",
        tabla="A.3-4",
        notas=(),
    ),
)


SISTEMAS: tuple[SistemaEstructural, ...] = _PORTICOS + _MUROS_CARGA + _COMBINADO + _DUAL
_BY_ID: dict[str, SistemaEstructural] = {s.id: s for s in SISTEMAS}


# ─────────────────────────────────────────────────────────────────────────────
# Factores de irregularidad y redundancia (A.3.3.1 – A.3.3.3)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FactorOption:
    """Opción discreta para φₐ / φₚ / φᵣ (ver A.3.3)."""

    id: str
    valor: float
    titulo: str
    descripcion: str


# A.3.3.1 — Irregularidades en altura (Tabla A.3-6)
PHI_A_OPTIONS: tuple[FactorOption, ...] = (
    FactorOption(
        "sin_irregularidad",
        1.00,
        "Sin irregularidad en altura",
        "La estructura es regular en altura según A.3.3.1.",
    ),
    FactorOption(
        "irregular_tipo_1_2_3_4_5",
        0.90,
        "Irregularidad tipo 1a/1b, 2a/2b, 3a, 4a, 5",
        "Presencia de alguna de estas irregularidades reduce φₐ a 0.90 (Tabla A.3-6).",
    ),
    FactorOption(
        "irregular_tipo_1aP",
        0.80,
        "Irregularidad tipo 1aP (piso flexible con uso extremo)",
        "Irregularidad por piso flexible severa (A.3.3.1, casos especiales): 0.80.",
    ),
)

# A.3.3.2 — Irregularidades en planta (Tabla A.3-7)
PHI_P_OPTIONS: tuple[FactorOption, ...] = (
    FactorOption(
        "sin_irregularidad",
        1.00,
        "Sin irregularidad en planta",
        "La estructura es regular en planta según A.3.3.2.",
    ),
    FactorOption(
        "irregular_tipo_1_2_3_4_5",
        0.90,
        "Irregularidad tipo 1aP/1bP, 2P, 3P, 4P, 5P",
        "Alguna de las irregularidades tipo P reduce φₚ a 0.90 (Tabla A.3-7).",
    ),
    FactorOption(
        "irregular_tipo_1aP_severa",
        0.80,
        "Irregularidad tipo 1aP severa (torsión severa)",
        "Irregularidad torsional severa: 0.80 (A.3.3.2, casos especiales).",
    ),
)

# A.3.3.3 — Ausencia de redundancia (Tabla A.3-8)
PHI_R_OPTIONS: tuple[FactorOption, ...] = (
    FactorOption(
        "3_o_mas_lineas",
        1.00,
        "3 o más líneas de resistencia en cada dirección",
        "Sistema redundante (A.3.3.3): φᵣ = 1.00.",
    ),
    FactorOption(
        "2_lineas",
        0.75,
        "2 líneas de resistencia en una o ambas direcciones",
        "Redundancia reducida: φᵣ = 0.75 (A.3.3.3).",
    ),
    FactorOption(
        "intermedio",
        0.875,
        "Entre 2 y 3 líneas (criterio del ingeniero)",
        "Interpolación entre los dos casos extremos.",
    ),
)


# ─────────────────────────────────────────────────────────────────────────────
# API pública
# ─────────────────────────────────────────────────────────────────────────────

def list_systems(
    *,
    material: Material | None = None,
    disipacion: Dissipation | None = None,
    familia: FamiliaSistema | None = None,
    zona: Zona | None = None,
) -> list[SistemaEstructural]:
    """Lista sistemas filtrando por material, disipación, familia y/o zona permitida."""
    out = list(SISTEMAS)
    if material is not None:
        out = [s for s in out if s.material == material]
    if disipacion is not None:
        out = [s for s in out if s.disipacion == disipacion]
    if familia is not None:
        out = [s for s in out if s.familia == familia]
    if zona is not None:
        out = [s for s in out if zona in s.zonas_permitidas]
    return out


def get_system(sistema_id: str) -> SistemaEstructural:
    try:
        return _BY_ID[sistema_id]
    except KeyError:
        raise ValueError(f"Sistema estructural desconocido: {sistema_id!r}") from None


def calcular_R(
    R0: float, phi_a: float = 1.0, phi_p: float = 1.0, phi_r: float = 1.0
) -> float:
    """R = R₀ · φₐ · φₚ · φᵣ  (A.3.3).

    Valida los rangos razonables de los factores (0.5 ≤ φ ≤ 1.0) y devuelve R
    con 3 decimales. Si R0 es inválido o faltante, lanza ValueError.
    """
    if R0 is None or R0 <= 0:
        raise ValueError(f"R0 inválido: {R0!r}")
    for name, v in [("phi_a", phi_a), ("phi_p", phi_p), ("phi_r", phi_r)]:
        if v is None or not 0.5 <= v <= 1.0:
            raise ValueError(f"{name} fuera de rango [0.5, 1.0]: {v!r}")
    return round(R0 * phi_a * phi_p * phi_r, 3)


def validar_sistema_zona(sistema_id: str, zona: Zona) -> str | None:
    """Devuelve un mensaje de advertencia si el sistema no está permitido en la zona."""
    s = get_system(sistema_id)
    if zona not in s.zonas_permitidas:
        permitidas = ", ".join(s.zonas_permitidas)
        return (
            f"{s.descripcion} ({s.tabla}) no se permite en zona de amenaza "
            f"'{zona}'; sólo en {permitidas}"
        )
    return None
