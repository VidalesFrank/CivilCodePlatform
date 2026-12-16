"""Motor DXF profesional CC_* (CivilCode) — portado de PlataformaDespieceVigas.

Decisiones de arquitectura (coherentes con el paquete de planos del CDI Chigorodó
que la empresa entrega hoy en AutoCAD):

- **Unidades**: metros nativos. `$INSUNITS=6`. No se escala en la salida; los
  elementos se dibujan con sus dimensiones reales.
- **Capas CC_\\***: nombres canónicos con colores ACI y linetypes definidos
  (`CC_VIGAS`, `CC_COLUMNAS`, `CC_REFUERZO`, `CC_COTAS`, `CC_EJES`,
  `CC_CIRCULO_EJES`, `CC_ESTRIBOS`, `CC_TEXTO`, `CC_TITULO`, `CC_PROYECCION`).
- **Blocks reutilizables**: `CC_B_Eje` (círculo + ATTDEF LABEL),
  `CC_B_Estribo_A` / `CC_B_Estribo_B` (óvalo + ATTDEFs QTY/SPEC).
- **Cotas aligned editables**: `DIMENSION` tipo `AcDbAlignedDimension`, estilos
  `CC_DIM` y `CC_DIM_SPLICE`. No son texto plano — se editan como cualquier
  cota de AutoCAD.
- **Alturas de texto canónicas**: 0.15 m texto normal, 0.22 m destacado, 0.10 m
  estribos.

Uso:
    from .dxf_pro import setup_cc_document, draw_title_block
    doc, msp = setup_cc_document()
    draw_title_block(msp, …)
    # dibujar detalle con las capas CC_*
    bytes_out = write_dxf(doc)
"""

from .document import (
    LAYERS,
    DIM_STYLES,
    TEXT_STYLE,
    TEXT_HEIGHT,
    TEXT_HEIGHT_BIG,
    setup_cc_document,
    write_dxf,
)
from .blocks import EJE_BLOCK, ESTRIBO_A_BLOCK, ESTRIBO_B_BLOCK, define_blocks
from .dims import aligned_dim, splice_dim
from .title_block import draw_title_block
from .beam import draw_beam_detail, BeamDetailData
from .column import draw_column_schedule, ColumnTypeData, ColumnTramo
from .pile import draw_pile_schedule, PileTypeData, PileStirrupZone
from .joist import draw_joist_detail, JoistDetailData
from .stair import draw_stair_detail, StairDetailData, StairFlight
from .hook_tables import draw_hook_tables, HookTableOptions
from .plan import (
    draw_plan,
    PlanData,
    GridAxisX, GridAxisY,
    ColumnInPlan, BeamLine, JoistLine, Foundation,
)
from .quantities import (
    draw_quantities_table,
    QuantitiesTableData,
    QuantitiesLevelRow,
    REBAR_WEIGHT_KG_M,
)
from .joint import draw_joint_detail, JointDetailData, BeamAtJoint
from .details import (
    draw_epoxy_anchor_detail,
    draw_wall_l_junction,
    draw_wall_t_junction,
    draw_pipe_through_detail,
    EpoxyAnchorData,
    WallJunctionData,
    PipeThroughData,
)
from .metal_connections import (
    draw_base_plate_detail,
    draw_welded_connection_detail,
    BasePlateData,
    WeldedConnectionData,
)
from .footing import draw_footing_detail, FootingDetailData
from .notes import (
    draw_general_notes,
    GeneralNotesData,
    ConcreteSpec,
    SeismicParams,
    RebarCover,
)

__all__ = [
    "LAYERS",
    "DIM_STYLES",
    "TEXT_STYLE",
    "TEXT_HEIGHT",
    "TEXT_HEIGHT_BIG",
    "EJE_BLOCK",
    "ESTRIBO_A_BLOCK",
    "ESTRIBO_B_BLOCK",
    "BeamDetailData",
    "ColumnTypeData",
    "ColumnTramo",
    "BasePlateData",
    "BeamAtJoint",
    "ConcreteSpec",
    "BeamLine",
    "ColumnInPlan",
    "EpoxyAnchorData",
    "FootingDetailData",
    "Foundation",
    "GeneralNotesData",
    "GridAxisX",
    "GridAxisY",
    "HookTableOptions",
    "JoistDetailData",
    "JoistLine",
    "JointDetailData",
    "PileStirrupZone",
    "PileTypeData",
    "PipeThroughData",
    "PlanData",
    "RebarCover",
    "SeismicParams",
    "QuantitiesLevelRow",
    "QuantitiesTableData",
    "REBAR_WEIGHT_KG_M",
    "StairDetailData",
    "StairFlight",
    "WallJunctionData",
    "WeldedConnectionData",
    "aligned_dim",
    "define_blocks",
    "draw_base_plate_detail",
    "draw_beam_detail",
    "draw_column_schedule",
    "draw_epoxy_anchor_detail",
    "draw_footing_detail",
    "draw_general_notes",
    "draw_hook_tables",
    "draw_joint_detail",
    "draw_joist_detail",
    "draw_pile_schedule",
    "draw_pipe_through_detail",
    "draw_plan",
    "draw_quantities_table",
    "draw_stair_detail",
    "draw_title_block",
    "draw_wall_l_junction",
    "draw_wall_t_junction",
    "draw_welded_connection_detail",
    "setup_cc_document",
    "splice_dim",
    "write_dxf",
]
