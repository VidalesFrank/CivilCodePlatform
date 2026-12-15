"""Setup del documento DXF con capas CC_*, dim styles y text style.

Convención replicada de PlataformaDespieceVigas (TypeScript) y del paquete
de planos del CDI Chigorodó entregado por la empresa.
"""

from __future__ import annotations

import io

import ezdxf
from ezdxf.document import Drawing
from ezdxf.layouts import Modelspace


# ── Capas CC_* ──────────────────────────────────────────────────────────────
# Colores ACI (AutoCAD Color Index). Lineweights en 1/100 mm (ezdxf).
# ACI 1=rojo, 3=verde, 5=azul, 8=gris oscuro, 40=naranja, 7=blanco/negro.

class _LayersDef:
    VIGAS = "CC_VIGAS"              # contorno de viga (verde oscuro)
    COLUMNAS = "CC_COLUMNAS"        # columnas (naranja)
    REFUERZO = "CC_REFUERZO"        # barras longitudinales (azul)
    COTAS = "CC_COTAS"              # cotas (rojo)
    EJES = "CC_EJES"                # líneas de eje (dashdot, rojo)
    CIRCULO_EJES = "CC_CIRCULO_EJES"  # círculos de eje (verde)
    ESTRIBOS = "CC_ESTRIBOS"        # óvalos de estribos (rojo)
    TEXTO = "CC_TEXTO"              # textos generales (rojo)
    TITULO = "CC_TITULO"            # marco de título (verde oscuro)
    PROYECCION = "CC_PROYECCION"    # líneas auxiliares (dashed)


LAYERS = _LayersDef()


# ── Estilos ───────────────────────────────────────────────────────────────

TEXT_STYLE = "CC_TEXT"
DIM_STYLES = type("_DS", (), {"DEFAULT": "CC_DIM", "SPLICE": "CC_DIM_SPLICE"})()

# Alturas de texto en metros (unidades del dibujo).
TEXT_HEIGHT = 0.15
TEXT_HEIGHT_BIG = 0.22
TEXT_HEIGHT_STIRRUP = 0.10
TEXT_HEIGHT_DIM = 0.125


# ── Linetypes ──────────────────────────────────────────────────────────────

def _add_linetypes(doc: Drawing) -> None:
    lt = doc.linetypes
    if "DASHDOT" not in lt:
        lt.add(
            "DASHDOT",
            pattern=[1.4, 0.8, -0.2, 0.001, -0.2],
            description="__ . __ . __ . __",
        )
    if "DASHED2" not in lt:
        lt.add(
            "DASHED2",
            pattern=[1.0, 0.5, -0.5],
            description="_ _ _ _ _",
        )


# ── Setup principal ────────────────────────────────────────────────────────

def setup_cc_document() -> tuple[Drawing, Modelspace]:
    """Crea un `Drawing` con capas CC_*, dim styles y blocks CC_B_*.

    Returns `(doc, msp)`. El motor emite R2010 para compatibilidad amplia con
    AutoCAD; `write_dxf` serializa a bytes.
    """
    doc = ezdxf.new(dxfversion="R2010", setup=True)

    # Metros nativos (A.2.1 A.2.6 del DXF reference).
    doc.header["$INSUNITS"] = 6
    # Precisión decimal para cotas (2 decimales).
    doc.header["$DIMADEC"] = 2
    doc.header["$DIMDEC"] = 2

    _add_linetypes(doc)

    # Text style con fuente SHX estándar. `romans.shx` es lectura limpia en AutoCAD.
    if TEXT_STYLE not in doc.styles:
        doc.styles.new(TEXT_STYLE, dxfattribs={"font": "romans.shx", "height": 0.0})

    # Capas con color y lineweight (en 1/100 mm).
    _add_layer(doc, LAYERS.VIGAS, color=3, lineweight=70)         # verde, 0.70mm
    _add_layer(doc, LAYERS.COLUMNAS, color=40, lineweight=50)     # naranja, 0.50mm
    _add_layer(doc, LAYERS.REFUERZO, color=5, lineweight=60)      # azul, 0.60mm
    _add_layer(doc, LAYERS.COTAS, color=1, lineweight=18)         # rojo, 0.18mm
    _add_layer(doc, LAYERS.EJES, color=1, lineweight=18, linetype="DASHDOT")
    _add_layer(doc, LAYERS.CIRCULO_EJES, color=3, lineweight=25)  # verde, 0.25mm
    _add_layer(doc, LAYERS.ESTRIBOS, color=1, lineweight=25)
    _add_layer(doc, LAYERS.TEXTO, color=1, lineweight=18)
    _add_layer(doc, LAYERS.TITULO, color=3, lineweight=50)
    _add_layer(doc, LAYERS.PROYECCION, color=8, lineweight=13, linetype="DASHED2")

    # Dim style estándar (texto centrado, 2 decimales).
    _add_dimstyle(doc, DIM_STYLES.DEFAULT)
    _add_dimstyle(doc, DIM_STYLES.SPLICE)

    # Blocks reutilizables (CC_B_Eje, CC_B_Estribo_A/B). Import local para evitar ciclos.
    from .blocks import define_blocks

    define_blocks(doc)

    return doc, doc.modelspace()


def _add_layer(doc: Drawing, name: str, *, color: int, lineweight: int, linetype: str = "Continuous") -> None:
    if name in doc.layers:
        layer = doc.layers.get(name)
        layer.color = color
        layer.dxf.lineweight = lineweight
        if linetype != "Continuous":
            layer.dxf.linetype = linetype
        return
    attribs = {"color": color, "lineweight": lineweight}
    if linetype != "Continuous":
        attribs["linetype"] = linetype
    doc.layers.add(name, dxfattribs=attribs)


def _add_dimstyle(doc: Drawing, name: str) -> None:
    if name in doc.dimstyles:
        return
    attribs = {
        "dimtxsty": TEXT_STYLE,
        "dimtxt": TEXT_HEIGHT_DIM,       # altura del texto de cota (m)
        "dimasz": 0.10,                  # tamaño de flechas (m)
        "dimexo": 0.03,                  # offset de las líneas de extensión
        "dimexe": 0.08,                  # extensión de las líneas de extensión
        "dimgap": 0.04,                  # gap entre texto y línea de cota
        "dimdec": 2,                     # 2 decimales
        "dimclrt": 1,                    # texto en rojo
        "dimclrd": 1,                    # línea de cota en rojo
        "dimclre": 1,                    # extensiones en rojo
        "dimtad": 1,                     # texto arriba de la línea (0 = centrado)
        "dimtih": 0,                     # texto alineado con la cota (no horizontal)
    }
    doc.dimstyles.add(name, dxfattribs=attribs)


# ── Serialización ──────────────────────────────────────────────────────────

def write_dxf(doc: Drawing) -> bytes:
    """Devuelve el DXF como bytes (UTF-8)."""
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")
