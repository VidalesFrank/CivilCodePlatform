"""Anclaje del muro a la estructura con dovelas de barra corrugada — NSR-10 A.9.4.5, A.9.4.9, A.9.4.10
y Apéndice C-D (anclaje al concreto).

Por dovela (cortante perpendicular al muro):
    acero:      φVsa = 0.65·0.6·Ase·futa, futa ≤ min(1.9fya, 860)     (C-D-20, C-D.4.4(a)ii)
    cabeceo:    φVcp = 0.70·kcp·Ncb, kcp = 1 (hef < 65) ó 2             (C-D.6.3.1, C-D-30, C-D.4.4(c)i B)
                Ncb = (ANc/ANco)·ψed,N·Nb, Nb = kc·λ·√f'c·hef^1.5     (C-D-7; kc = 10 preinstalado, 7 posinstalado)
    borde:      φVcb = 0.70·(Avc/Avco)·ψh,V·Vb, Vb = 0.6(le/da)^0.2·√da·λ√f'c·ca1^1.5   (C-D.6.2)
DMO/DES (C-D.3.3): modos del concreto × 0.75 (C-D.3.3.3); si el concreto gobierna sobre el acero
dúctil (C-D.3.3.4) se toma 0.4 × la resistencia del concreto (C-D.3.3.6).
Tipo de anclaje (A.9.4.9): profundo (hef/db > 8, epóxico o vaciado en sitio) ⇒ dúctil (Rp = 6);
superficial ⇒ no dúctil (Rp = 1.5); sin anclaje mecánico ⇒ húmedo (Rp = 0.5).
Concreto agrietado (ψc = 1.0) salvo que se indique lo contrario.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..common.calc import Calc
from ..common.rebar import bar as _bar
from .inputs import AnchorageType, AnchorSlab, Dowel, Installation
from .levels import LevelRules

PHI_STEEL_SHEAR = 0.65  # C-D.4.4(a)ii elemento de acero dúctil
PHI_CONCRETE_SHEAR_B = 0.70  # C-D.4.4(c)i Condición B


def anchorage_type(dowel: Dowel | None) -> AnchorageType:
    if dowel is None:
        return AnchorageType.WET
    return AnchorageType.DUCTILE if dowel.deep else AnchorageType.NON_DUCTILE


@dataclass(frozen=True)
class DowelCapacity:
    phi_V_kN: float  # resistencia de diseño por dovela
    steel_kN: float
    pryout_kN: float
    breakout_kN: float | None
    governs: str
    ductile_controlled: bool
    equation: str
    clause: str


def max_hef_mm(slab: AnchorSlab) -> float | None:
    """C-D.8.5 (posinstalados): hef ≤ max(2/3·ha, ha − 100). Preinstalados: ha − 20 (recubrimiento)."""
    if slab.slab_thickness_mm is None:
        return None
    ha = slab.slab_thickness_mm
    if slab.installation == Installation.POST_INSTALLED:
        return max(2.0 / 3.0 * ha, ha - 100.0)
    return ha - 20.0


def dowel_shear(dowel: Dowel, slab: AnchorSlab, rules: LevelRules) -> DowelCapacity:
    b = _bar(dowel.bar)
    da, hef, s = b.db_mm, dowel.hef_mm, dowel.spacing_m * 1000.0
    lam, sfc = slab.lambda_, math.sqrt(slab.fc_MPa)
    futa = min(slab.futa_MPa, 1.9 * slab.fya_MPa, 860.0)
    Vsa = 0.6 * b.area_mm2 * futa / 1e3
    steel = PHI_STEEL_SHEAR * Vsa

    kc = 10.0 if slab.installation == Installation.CAST_IN else 7.0
    psi_c = 1.0 if slab.cracked else (1.25 if slab.installation == Installation.CAST_IN else 1.4)
    Nb = kc * lam * sfc * hef**1.5 / 1e3
    ca = slab.edge_distance_mm
    across = 3.0 * hef if ca is None else min(ca, 1.5 * hef) + 1.5 * hef
    ANc = min(s, 3.0 * hef) * across
    ANco = 9.0 * hef**2
    psi_ed = 1.0 if ca is None or ca >= 1.5 * hef else 0.7 + 0.3 * ca / (1.5 * hef)
    Ncb = ANc / ANco * psi_ed * psi_c * Nb
    kcp = 1.0 if hef < 65.0 else 2.0
    pry = PHI_CONCRETE_SHEAR_B * kcp * Ncb

    brk: float | None = None
    eq_b = ""
    if ca is not None:
        le = min(hef, 8.0 * da)
        Vb = 0.6 * (le / da) ** 0.2 * math.sqrt(da) * lam * sfc * ca**1.5 / 1e3
        ha = slab.slab_thickness_mm if slab.slab_thickness_mm is not None else math.inf
        Avc = min(s, 3.0 * ca) * min(1.5 * ca, ha)
        Avco = 4.5 * ca**2
        psi_h = max(1.0, math.sqrt(1.5 * ca / ha)) if ha < 1.5 * ca else 1.0
        brk = PHI_CONCRETE_SHEAR_B * Avc / Avco * psi_h * Vb
        eq_b = (f"; borde: Vb = 0.6(le/da)^0.2·√da·λ√f'c·ca1^1.5 = {Vb:.2f} kN, Avc/Avco = {Avc / Avco:.3f}, "
                f"ψh = {psi_h:.2f}, φVcb = {brk:.2f} kN")

    conc = [pry] + ([brk] if brk is not None else [])
    if rules.anchor_seismic:
        conc = [0.75 * c for c in conc]
    conc_min = min(conc)
    ductile = conc_min >= steel
    if ductile:
        cap, gov = steel, "acero (dúctil)"
    elif rules.anchor_seismic:
        cap, gov = min(steel, 0.4 * conc_min), "concreto ×0.4 (C-D.3.3.6)"
    else:
        cap, gov = conc_min, "concreto"
    eq = (f"φVsa = 0.65·0.6·{b.area_mm2:.0f}·{futa:.0f} = {steel:.2f} kN; Nb = {kc:.0f}·λ√f'c·hef^1.5 = "
          f"{kc:.0f}·{lam}·{sfc:.3f}·{hef:.0f}^1.5 = {Nb:.2f} kN, ANc/ANco = {ANc / ANco:.3f}, ψed = {psi_ed:.2f}; "
          f"φVcp = 0.70·{kcp:.0f}·Ncb = {pry:.2f} kN{eq_b}"
          + ("; ×0.75 en modos del concreto (C-D.3.3.3)" if rules.anchor_seismic else "")
          + f"; gobierna {gov}: φVn = {cap:.2f} kN")
    clause = "C-D.6.1.2, C-D.6.3.1" + (", C-D.6.2" if brk is not None else "") + \
        (", " + rules.anchor_clause if rules.anchor_seismic else "")
    return DowelCapacity(cap, steel, pry, brk, gov, ductile, eq, clause)


def dowel_capacity_per_m(dowel: Dowel, slab: AnchorSlab, rules: LevelRules) -> tuple[Calc, DowelCapacity]:
    c = dowel_shear(dowel, slab, rules)
    v = c.phi_V_kN / dowel.spacing_m
    return Calc(v, "kN/m", c.clause, f"{c.equation}; por metro: {c.phi_V_kN:.2f}/{dowel.spacing_m:.2f}"), c
