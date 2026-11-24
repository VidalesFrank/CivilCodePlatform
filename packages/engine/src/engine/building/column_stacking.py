"""Agrupamiento puro (sin DB) de columnas en stacks verticales.

Un `ColumnStack` representa una columna continua atravesando múltiples
niveles. Se identifica agrupando elementos column por su posición XY en
planta (±tolerancia) y ordenando por elevación Z.

Diferencia con `beam_grouping` (donde las vigas son colineales horizontales):
las columnas son verticales. Un stack permite:
- Diseñar con continuidad (traslapos en zona NO confinada).
- Rendizar un alzado único a lo largo de toda la altura.
- Aplicar envolvente combinada de demandas por piso.

Entrada:
    frames: list[ColumnFrameIn] con nodos resueltos y nivel.

Salida:
    list[ColumnStack]: cada stack con elementos ordenados base→tope.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


Point = tuple[float, float, float]


@dataclass
class ColumnFrameIn:
    """Entrada: una columna entre dos nodos (un tramo de un piso)."""
    id: Any
    tag: str
    level_id: Any | None
    level_name: str | None = None
    section_name: str | None = None
    ni_id: Any = None
    nj_id: Any = None
    # Convención: ni = nodo inferior, nj = nodo superior. Si el input viene
    # invertido, el agrupador lo detecta y guarda flipped=True.
    ni: Point = (0.0, 0.0, 0.0)
    nj: Point = (0.0, 0.0, 0.0)


@dataclass
class ElementInStack:
    element_id: Any
    tag: str
    section_name: str | None
    level_id: Any | None
    level_name: str | None
    z_bottom: float
    z_top: float
    length_m: float
    flipped: bool
    # xy medio del tramo (para consulta y debugging)
    xy_mid: tuple[float, float]


@dataclass
class ColumnStack:
    """Stack vertical de columnas continuas (una "line" de columna)."""
    id: str
    xy: tuple[float, float]  # centroide del stack
    z_bottom: float  # elevación base del stack
    z_top: float  # elevación tope del stack
    total_height_m: float
    elements: list[ElementInStack] = field(default_factory=list)

    @property
    def n_stories(self) -> int:
        return len(self.elements)


def _dist2(a: tuple[float, float], b: tuple[float, float]) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _is_vertical(ni: Point, nj: Point, tol_deg: float = 10.0) -> bool:
    """¿El tramo está dentro de la tolerancia angular respecto a la vertical?"""
    dx = nj[0] - ni[0]
    dy = nj[1] - ni[1]
    dz = nj[2] - ni[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length < 1e-6:
        return False
    cos_vertical = abs(dz) / length
    return cos_vertical >= math.cos(math.radians(tol_deg))


def group_columns(
    frames: list[ColumnFrameIn],
    xy_tol_m: float = 0.30,
) -> list[ColumnStack]:
    """Agrupa columnas en stacks verticales.

    Algoritmo:
    1. Filtra tramos que no sean efectivamente verticales (tilt > tol).
    2. Para cada tramo calcula xy_mid.
    3. Agrupa por xy_mid con tolerancia `xy_tol_m` (Union-Find greedy sobre
       distancia).
    4. Dentro de cada grupo, ordena por z_bottom ascendente (base→tope).

    Dos columnas entran al mismo stack si están dentro de `xy_tol_m` metros.
    Default 30 cm (típico tamaño de columna) tolera ligero offset entre pisos.
    """
    # 1. Filtrar y preparar ElementInStack
    elements: list[ElementInStack] = []
    for f in frames:
        if not _is_vertical(f.ni, f.nj):
            continue
        z_i = f.ni[2]
        z_j = f.nj[2]
        flipped = z_i > z_j
        z_bottom = min(z_i, z_j)
        z_top = max(z_i, z_j)
        length = z_top - z_bottom
        if length < 0.5:  # columna muy corta, probablemente no es real
            continue
        xy_i = (f.ni[0], f.ni[1])
        xy_j = (f.nj[0], f.nj[1])
        xy_mid = ((xy_i[0] + xy_j[0]) / 2.0, (xy_i[1] + xy_j[1]) / 2.0)
        elements.append(
            ElementInStack(
                element_id=f.id,
                tag=f.tag,
                section_name=f.section_name,
                level_id=f.level_id,
                level_name=f.level_name,
                z_bottom=z_bottom,
                z_top=z_top,
                length_m=length,
                flipped=flipped,
                xy_mid=xy_mid,
            )
        )

    # 2. Union-Find greedy por XY
    tol2 = xy_tol_m * xy_tol_m
    parent: list[int] = list(range(len(elements)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    for i in range(len(elements)):
        for j in range(i + 1, len(elements)):
            if _dist2(elements[i].xy_mid, elements[j].xy_mid) <= tol2:
                union(i, j)

    # 3. Juntar por root
    groups: dict[int, list[ElementInStack]] = {}
    for idx, el in enumerate(elements):
        root = find(idx)
        groups.setdefault(root, []).append(el)

    # 4. Construir ColumnStacks ordenados por elevación
    stacks: list[ColumnStack] = []
    stack_idx = 0
    # Ordena groups por XY (más abajo-izq primero) para IDs determinísticos
    sorted_groups = sorted(
        groups.values(),
        key=lambda grp: (
            round(sum(e.xy_mid[1] for e in grp) / len(grp), 2),
            round(sum(e.xy_mid[0] for e in grp) / len(grp), 2),
        ),
    )
    for grp in sorted_groups:
        grp.sort(key=lambda e: e.z_bottom)
        stack_idx += 1
        xy_c = (
            sum(e.xy_mid[0] for e in grp) / len(grp),
            sum(e.xy_mid[1] for e in grp) / len(grp),
        )
        z_bot = min(e.z_bottom for e in grp)
        z_top = max(e.z_top for e in grp)
        stacks.append(
            ColumnStack(
                id=f"STK-{stack_idx:03d}",
                xy=xy_c,
                z_bottom=z_bot,
                z_top=z_top,
                total_height_m=z_top - z_bot,
                elements=grp,
            )
        )

    return stacks
