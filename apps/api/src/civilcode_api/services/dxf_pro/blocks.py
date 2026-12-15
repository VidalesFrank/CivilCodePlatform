"""Blocks reutilizables CC_B_* con ATTDEFs para labels editables en AutoCAD."""

from __future__ import annotations

import math

from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment

from .document import LAYERS, TEXT_STYLE, TEXT_HEIGHT, TEXT_HEIGHT_STIRRUP

EJE_BLOCK = "CC_B_Eje"
ESTRIBO_A_BLOCK = "CC_B_Estribo_A"
ESTRIBO_B_BLOCK = "CC_B_Estribo_B"

# Geometría de los óvalos de estribo.
_OVAL_RX = 0.50
_OVAL_RY = 0.22

# Radio del círculo de eje.
_EJE_R = 0.18


def define_blocks(doc: Drawing) -> None:
    """Crea los blocks CC_B_Eje, CC_B_Estribo_A y CC_B_Estribo_B si no existen."""
    if EJE_BLOCK not in doc.blocks:
        _define_eje_block(doc)
    if ESTRIBO_A_BLOCK not in doc.blocks:
        _define_estribo_block(doc, ESTRIBO_A_BLOCK)
    if ESTRIBO_B_BLOCK not in doc.blocks:
        _define_estribo_block(doc, ESTRIBO_B_BLOCK)


def _define_eje_block(doc: Drawing) -> None:
    """Círculo con ATTDEF LABEL centrado — para marcar ejes A/B/C — 1/2/3."""
    block = doc.blocks.new(EJE_BLOCK)
    block.add_circle((0, 0), _EJE_R, dxfattribs={"layer": LAYERS.CIRCULO_EJES})
    attdef = block.add_attdef(
        tag="LABEL",
        text="1",
        dxfattribs={
            "layer": LAYERS.EJES,
            "style": TEXT_STYLE,
            "height": TEXT_HEIGHT,
        },
    )
    attdef.set_placement((0, 0), align=TextEntityAlignment.MIDDLE_CENTER)
    attdef.dxf.prompt = "Etiqueta eje"


def _define_estribo_block(doc: Drawing, name: str) -> None:
    """Óvalo + ATTDEFs apilados: QTY arriba (cantidad), SPEC abajo (especificación).

    Ejemplo de uso: inserta el block con `attribs={"QTY":"12 est.", "SPEC":"#3@10cm"}`.
    """
    block = doc.blocks.new(name)
    # Óvalo de 36 vértices (bloque polilínea cerrada).
    n = 36
    verts: list[tuple[float, float]] = []
    for i in range(n):
        a = (i / n) * 2 * math.pi
        verts.append((_OVAL_RX * math.cos(a), _OVAL_RY * math.sin(a)))
    verts.append(verts[0])  # cerrar
    block.add_lwpolyline(
        verts,
        dxfattribs={"layer": LAYERS.ESTRIBOS, "closed": 1},
    )

    half_sep = TEXT_HEIGHT_STIRRUP * 0.75
    qty = block.add_attdef(
        tag="QTY",
        text="0 est.",
        dxfattribs={
            "layer": LAYERS.ESTRIBOS,
            "style": TEXT_STYLE,
            "height": TEXT_HEIGHT_STIRRUP,
        },
    )
    qty.set_placement((0, half_sep), align=TextEntityAlignment.MIDDLE_CENTER)
    qty.dxf.prompt = "Cantidad"

    spec = block.add_attdef(
        tag="SPEC",
        text="#3@10cm",
        dxfattribs={
            "layer": LAYERS.ESTRIBOS,
            "style": TEXT_STYLE,
            "height": TEXT_HEIGHT_STIRRUP,
        },
    )
    spec.set_placement((0, -half_sep), align=TextEntityAlignment.MIDDLE_CENTER)
    spec.dxf.prompt = "Especificación"


def insert_eje(msp, pos: tuple[float, float], label: str) -> None:
    """Inserta un marcador de eje en la posición con la etiqueta dada."""
    msp.add_blockref(
        EJE_BLOCK,
        pos,
        dxfattribs={"layer": LAYERS.EJES},
    ).add_auto_attribs({"LABEL": label})


def insert_estribo(
    msp,
    pos: tuple[float, float],
    qty: str,
    spec: str,
    *,
    block: str = ESTRIBO_A_BLOCK,
) -> None:
    """Inserta un óvalo de estribo con cantidad y especificación."""
    msp.add_blockref(
        block,
        pos,
        dxfattribs={"layer": LAYERS.ESTRIBOS},
    ).add_auto_attribs({"QTY": qty, "SPEC": spec})
