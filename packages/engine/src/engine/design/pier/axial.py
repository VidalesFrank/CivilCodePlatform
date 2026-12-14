"""Esfuerzos axiales de la pila: límites de empresa (servicio/último) y tracción (C.9.3.2.1).

[EMPRESA] E3 (ARCO, Form_01_00_PagInfoPilas.vb:121-124): P ≤ coef·f'c·Ag con
coef = 0.25 (servicio gravitacional), 0.33 (servicio sísmico), 0.35 (último gravitacional),
0.35 (último sísmico). No son de NSR-10 Título C (duda 1 de la metodología): se aplican si
`opts.company["pier_axial_coefs"]` no es None (por defecto los de ARCO). Ag = área NETA.

Tracción: φTn = 0.90·fy·Ast (C.9.3.2.1; ARCO citaba C.9.3.2.2).
"""

from __future__ import annotations

from collections.abc import Sequence

from ..common.checks import cd_check
from ..common.materials import Materials
from ..common.phi import PHI_TENSION_CONTROLLED
from ..types import Check, Demand

DEFAULT_COEFS = (0.25, 0.33, 0.35, 0.35)


def company_coefs(company: dict) -> tuple[float, float, float, float] | None:
    v = company.get("pier_axial_coefs", DEFAULT_COEFS)
    return None if v is None else tuple(float(x) for x in v)  # type: ignore[return-value]


def stress_checks(Ag_mm2: float, mat: Materials, service: Sequence[Demand], factored: Sequence[Demand],
                  coefs: tuple[float, float, float, float], umbral: float, prefix: str = "pier") -> list[Check]:
    out: list[Check] = []
    fams = (
        ("service_gravity", "servicio gravitacional", service, False, coefs[0]),
        ("service_seismic", "servicio sísmico", service, True, coefs[1]),
        ("ultimate_gravity", "último gravitacional", factored, False, coefs[2]),
        ("ultimate_seismic", "último sísmico", factored, True, coefs[3]),
    )
    for key, label, ds, seismic, k in fams:
        fam = [d for d in ds if d.seismic == seismic]
        if not fam:
            continue
        dm = max(fam, key=lambda d: d.P)
        if dm.P <= 0:
            continue
        cap = k * mat.fc_MPa * Ag_mm2 / 1e3
        out.append(cd_check(
            f"{prefix}.axial.{key}", "[EMPRESA] E3 (fuente por confirmar, duda 1)", f"Esfuerzo axial {label} ≤ {k}·f'c",
            cap, dm.P, umbral=umbral, unit="kN", combo=dm.combo,
            equation=f"{k}·f'c·Ag = {k}·{mat.fc_MPa:.1f}·{Ag_mm2:.0f}/1000 = {cap:.1f} kN; P = {dm.P:.1f} kN"))
    return out


def tension_check(Ast_mm2: float, mat: Materials, factored: Sequence[Demand], umbral: float,
                  prefix: str = "pier") -> list[Check]:
    if not factored:
        return []
    dmin = min(factored, key=lambda d: d.P)
    if dmin.P >= 0:
        return []
    cap = PHI_TENSION_CONTROLLED * mat.fy_MPa * Ast_mm2 / 1e3
    return [cd_check(
        f"{prefix}.axial.tension", "C.9.3.2.1, C.10.3", "Tracción mayorada φTn = 0.9·fy·Ast", cap, -dmin.P,
        umbral=umbral, unit="kN", combo=dmin.combo,
        equation=f"φTn = 0.9·{mat.fy_MPa:.0f}·{Ast_mm2:.0f}/1000 = {cap:.1f} kN; Tu = {-dmin.P:.1f} kN")]
