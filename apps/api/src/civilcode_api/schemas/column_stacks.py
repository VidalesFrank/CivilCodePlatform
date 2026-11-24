from uuid import UUID

from pydantic import BaseModel


class ColumnStackElement(BaseModel):
    element_id: UUID
    tag: str
    section_name: str | None
    level_id: UUID | None
    level_name: str | None
    z_bottom: float
    z_top: float
    length_m: float
    flipped: bool
    xy_mid: tuple[float, float]


class ColumnStackPublic(BaseModel):
    id: str
    xy: tuple[float, float]
    z_bottom: float
    z_top: float
    total_height_m: float
    n_stories: int
    elements: list[ColumnStackElement]


class ColumnStacksResponse(BaseModel):
    n_columns: int
    n_stacks: int
    xy_tol_m: float
    stacks: list[ColumnStackPublic]
