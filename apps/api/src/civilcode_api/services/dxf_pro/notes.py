"""Caja de notas generales del plano, estilo P01 del CDI Chigorodó.

Plantilla paramétrica con los 6 bloques típicos:
1. Especificaciones de materiales (concreto, acero de refuerzo, acero estructural).
2. Parámetros sísmicos (localización, zona, perfil, sistema, Aa/Av, Fa/Fv,
   φa/φp/φr, R₀, R, I).
3. Especificaciones constructivas (uniones, empalmes, superficies).
4. Detalles de refuerzo (recubrimientos por familia, amarre, separadores).
5. Control de calidad (muestras acero y concreto).
6. Notas generales y advertencias (Ley 400 / NSR-10, cimentación, cargas).

Se alimenta de los datos resueltos del proyecto (`DesignSettingsPublic`) —
cuando faltan datos, el bloque se omite o se muestra con "—".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts import Modelspace

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_BIG


# ─────────────────────────── Datos

@dataclass
class ConcreteSpec:
    """Concreto por aplicación."""

    aplicacion: str          # "Columnas", "Vigas y nervios", "Zapatas"
    fc_MPa: float            # 21 o 28 típico
    curado_dias: int = 14
    notas: str = ""


@dataclass
class SeismicParams:
    """Parámetros sísmicos resueltos del proyecto (sección 2 de notas)."""

    municipio: str = ""
    zona: str = ""              # "alta" / "intermedia" / "baja"
    perfil_suelo: str = ""      # "D"
    sistema: str = ""           # "Pórticos de Concreto Reforzado"
    disipacion: str = ""        # "DES" / "DMO" / "DMI"
    Aa: float | None = None
    Av: float | None = None
    Fa: float | None = None
    Fv: float | None = None
    phi_a: float | None = None
    phi_p: float | None = None
    phi_r: float | None = None
    R0: float | None = None
    R: float | None = None
    I: float | None = None
    grupo_uso: str = ""


@dataclass
class RebarCover:
    """Recubrimientos por familia (mm)."""

    zapatas_mm: float = 75.0
    vigas_mm: float = 40.0
    columnas_mm: float = 40.0
    losas_mm: float = 20.0
    muros_mm: float = 25.0


@dataclass
class GeneralNotesData:
    """Datos completos para la caja de notas generales."""

    # Materiales
    fy_barras_MPa: float = 420.0
    fy_mallas_MPa: float = 490.0
    concretos: list[ConcreteSpec] = field(default_factory=list)
    acero_estructural_notas: list[str] = field(default_factory=list)
    # Parámetros sísmicos
    sismo: SeismicParams = field(default_factory=SeismicParams)
    # Recubrimientos
    recubrimientos: RebarCover = field(default_factory=RebarCover)
    # Suelo / cimentación
    qa_min_kN_m2: float | None = None
    qa_max_kN_m2: float | None = None
    # Cargas
    cm_min_kN_m2: float | None = None
    cm_max_kN_m2: float | None = None
    cv_min_kN_m2: float | None = None
    cv_max_kN_m2: float | None = None


# ─────────────────────────── Layout
BOX_W = 8.50
LINE_H = 0.25
SECTION_H = 0.40
SUBTITLE_H = 0.30
PAD = 0.15


def draw_general_notes(
    msp: Modelspace,
    data: GeneralNotesData,
    *,
    origin: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Dibuja la caja de notas generales. Devuelve esquina sup-der."""
    x0, y_top = origin
    x_cursor = x0 + PAD
    y_cursor = y_top - PAD

    def _header(title: str) -> None:
        nonlocal y_cursor
        y_cursor -= SECTION_H
        msp.add_text(
            title,
            dxfattribs={"layer": LAYERS.TITULO, "style": TEXT_STYLE, "height": TEXT_HEIGHT_BIG * 0.85},
        ).set_placement((x_cursor, y_cursor + 0.08),
                        align=TextEntityAlignment.BOTTOM_LEFT)
        msp.add_line(
            (x_cursor, y_cursor + 0.04),
            (x0 + BOX_W - PAD, y_cursor + 0.04),
            dxfattribs={"layer": LAYERS.TITULO},
        )

    def _line(text: str, *, indent: int = 0, bold: bool = False) -> None:
        nonlocal y_cursor
        y_cursor -= LINE_H
        msp.add_text(
            text,
            dxfattribs={
                "layer": LAYERS.TITULO if bold else LAYERS.TEXTO,
                "style": TEXT_STYLE,
                "height": TEXT_HEIGHT * (0.85 if bold else 0.78),
            },
        ).set_placement(
            (x_cursor + 0.15 * indent, y_cursor + 0.02),
            align=TextEntityAlignment.BOTTOM_LEFT,
        )

    def _val(label: str, value: str) -> None:
        nonlocal y_cursor
        y_cursor -= LINE_H
        msp.add_text(
            label,
            dxfattribs={"layer": LAYERS.TEXTO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
        ).set_placement(
            (x_cursor + 0.15, y_cursor + 0.02),
            align=TextEntityAlignment.BOTTOM_LEFT,
        )
        msp.add_text(
            value,
            dxfattribs={"layer": LAYERS.REFUERZO, "style": TEXT_STYLE, "height": TEXT_HEIGHT * 0.78},
        ).set_placement(
            (x0 + BOX_W - PAD - 0.05, y_cursor + 0.02),
            align=TextEntityAlignment.BOTTOM_RIGHT,
        )

    # ── 1. ESPECIFICACIONES DE MATERIALES
    _header("1. ESPECIFICACIONES DE LOS MATERIALES")
    _line("Acero de refuerzo:", bold=True)
    _line(f"· Resistencia a fluencia fy = {data.fy_barras_MPa:.0f} MPa para barras.", indent=1)
    _line(f"· Resistencia a fluencia fy = {data.fy_mallas_MPa:.0f} MPa para mallas electrosoldadas.", indent=1)
    _line("· Todo el refuerzo debe ser corrugado.", indent=1)

    if data.concretos:
        _line("Concreto:", bold=True)
        for c in data.concretos:
            _line(f"· f'c = {c.fc_MPa:.0f} MPa para {c.aplicacion}."
                  + (f"  {c.notas}" if c.notas else ""), indent=1)
        _line(f"· Curado intensivo durante mínimo {data.concretos[0].curado_dias} días.", indent=1)

    if data.acero_estructural_notas:
        _line("Acero estructural:", bold=True)
        for note in data.acero_estructural_notas:
            _line(f"· {note}", indent=1)

    # ── 2. PARÁMETROS SÍSMICOS
    s = data.sismo
    if s.sistema or s.R:
        _header("2. PARÁMETROS SÍSMICOS")
        if s.municipio:
            _line(f"· Localización: {s.municipio}", indent=1)
        if s.zona:
            _line(f"· Zona de amenaza sísmica: {s.zona}", indent=1)
        if s.perfil_suelo:
            _line(f"· Perfil de suelo: {s.perfil_suelo}", indent=1)
        if s.sistema:
            _line(f"· Sistema estructural: {s.sistema}", indent=1)
        if s.disipacion:
            _line(f"· Capacidad de disipación: {s.disipacion}", indent=1)
        if s.Aa is not None and s.Av is not None:
            _line(f"· Coeficientes sísmicos: Aa = {s.Aa:.3f}, Av = {s.Av:.3f}", indent=1)
        if s.Fa is not None and s.Fv is not None:
            _line(f"· Factores de sitio: Fa = {s.Fa:.2f}, Fv = {s.Fv:.2f}", indent=1)
        if any(v is not None for v in (s.phi_a, s.phi_p, s.phi_r)):
            phi = (
                f"φa = {s.phi_a:.2f}" if s.phi_a is not None else "φa = 1.00"
            ) + ", " + (
                f"φp = {s.phi_p:.2f}" if s.phi_p is not None else "φp = 1.00"
            ) + ", " + (
                f"φr = {s.phi_r:.3f}" if s.phi_r is not None else "φr = 1.000"
            )
            _line(f"· Coeficientes de ajuste: {phi}", indent=1)
        if s.R0 is not None or s.R is not None:
            _line(
                f"· Disipación de energía: R₀ = {s.R0:.2f}, R = {s.R:.2f}"
                if s.R0 is not None and s.R is not None
                else f"· R = {s.R or '—'}",
                indent=1,
            )
        if s.I is not None:
            _line(f"· Coeficiente de importancia: I = {s.I:.2f}"
                  + (f" ({s.grupo_uso})" if s.grupo_uso else ""), indent=1)

    # ── 3. ESPECIFICACIONES CONSTRUCTIVAS
    _header("3. ESPECIFICACIONES CONSTRUCTIVAS")
    _line("· Las uniones entre vigas y columnas deben ejecutarse con especial cuidado para", indent=1)
    _line("  garantizar la continuidad estructural.", indent=1)
    _line("· Todos los empalmes de varilla deben hacerse conforme a norma, ubicados en", indent=1)
    _line("  zonas permitidas y con el traslapo mínimo requerido.", indent=1)
    _line("· Las superficies de contacto entre elementos (viga-columna, muro-zapata) deben", indent=1)
    _line("  limpiarse antes del vaciado.", indent=1)

    # ── 4. DETALLES DE REFUERZO
    _header("4. DETALLES DE REFUERZO")
    _line("Recubrimientos mínimos:", bold=True)
    _line(f"· Zapatas: {data.recubrimientos.zapatas_mm:.0f} mm", indent=1)
    _line(f"· Vigas: {data.recubrimientos.vigas_mm:.0f} mm", indent=1)
    _line(f"· Columnas: {data.recubrimientos.columnas_mm:.0f} mm", indent=1)
    _line(f"· Losas y nervios: {data.recubrimientos.losas_mm:.0f} mm", indent=1)
    _line(f"· Muros: {data.recubrimientos.muros_mm:.0f} mm", indent=1)
    _line("· El acero debe estar limpio, sin óxidos ni grasas al momento del montaje.", indent=1)
    _line("· Separadores adecuados para garantizar el recubrimiento.", indent=1)
    _line("· Amarre del acero con alambre recocido N.º 16 o superior.", indent=1)

    # ── 5. CONTROL DE CALIDAD
    _header("5. CONTROL DE CALIDAD")
    _line("Refuerzo:", bold=True)
    _line("· Una muestra (2 barras) por cada diámetro utilizado cada 40 toneladas.", indent=1)
    _line("· Mínimo un control durante la ejecución de la obra.", indent=1)
    _line("Concreto:  (C.5.6 NSR-10)", bold=True)
    _line("· Una muestra por día.", indent=1)
    _line("· Una muestra por cada 200 m² de losa vaciada.", indent=1)
    _line("· Una muestra por cada 40 m³ de concreto vaciado.", indent=1)
    _line("· Una muestra por cada tipo de mezcla.", indent=1)

    # ── 6. NOTAS GENERALES Y ADVERTENCIAS
    _header("6. NOTAS GENERALES Y ADVERTENCIAS")
    _line("· El diseño estructural se realiza según la Ley 400 de 1997 y NSR-10.", indent=1)
    _line("· Profundidad de cimentación sujeta a aprobación del ingeniero geotecnista.", indent=1)
    if data.qa_min_kN_m2 is not None and data.qa_max_kN_m2 is not None:
        _line(
            f"· Capacidad portante del suelo: qa = {data.qa_min_kN_m2:.0f}–{data.qa_max_kN_m2:.0f} kN/m²",
            indent=1,
        )
    if data.cm_min_kN_m2 is not None and data.cm_max_kN_m2 is not None:
        _line(
            f"· Carga muerta: {data.cm_min_kN_m2:.2f} – {data.cm_max_kN_m2:.2f} kN/m²",
            indent=1,
        )
    if data.cv_min_kN_m2 is not None and data.cv_max_kN_m2 is not None:
        _line(
            f"· Carga viva: {data.cv_min_kN_m2:.2f} – {data.cv_max_kN_m2:.2f} kN/m²",
            indent=1,
        )
    _line("· No se permite modificar la estructura sin autorización escrita del ingeniero", indent=1)
    _line("  estructural.", indent=1)
    _line("· En caso de discrepancia entre planos arquitectónicos y estructurales, priman", indent=1)
    _line("  las medidas arquitectónicas, previa consulta con el ingeniero estructural.", indent=1)

    # Marco final (se dibuja al terminar para abarcar todo el contenido)
    total_h = y_top - y_cursor + PAD
    msp.add_lwpolyline(
        [
            (x0, y_top),
            (x0 + BOX_W, y_top),
            (x0 + BOX_W, y_top - total_h),
            (x0, y_top - total_h),
            (x0, y_top),
        ],
        dxfattribs={"layer": LAYERS.TITULO, "closed": 1},
    )

    return (x0 + BOX_W, y_top)
