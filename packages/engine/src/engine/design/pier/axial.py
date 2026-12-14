"""Esfuerzos axiales de la pila: límites NSR-10 C.15.11.3 (servicio/último) y tracción (C.9.3.2.1).

P ≤ coef·f'c·Ag con coef = 0.25 (servicio gravitacional, C.15-2), 0.33 (servicio sísmico
D + L + 0.7E, C.15-4), 0.35 (último gravitacional, C.15-3), 0.35 (último sísmico, C.15-5):
NSR-10 C.15.11.3 (a)(b), iguales en los tres niveles (ARCO los tenía como E3,
Form_01_00_PagInfoPilas.vb:121-124; duda 1 resuelta con el texto oficial). Son NORMATIVOS:
`opts.company["pier_axial_coefs"]` solo puede hacerlos más estrictos (se toma el menor
coeficiente por familia) y no se pueden desactivar. Ag = área NETA.

Tracción: φTn = 0.90·fy·Ast (C.9.3.2.1; ARCO citaba C.9.3.2.2) — C.15-6 de C.15.11.3(c).
"""

from __future__ import annotations

from collections.abc import Sequence

from ..common.checks import cd_check
from ..common.materials import Materials
from ..common.phi import PHI_TENSION_CONTROLLED
from ..types import Check, Demand

DEFAULT_COEFS = (0.25, 0.33, 0.35, 0.35)


def company_coefs(company: dict) -> tuple[float, float, float, float]:
    """Coeficientes de C.15.11.3; un criterio de empresa solo puede reducirlos (más estricto)."""
    v = company.get("pier_axial_coefs")
    if v is None:
        return DEFAULT_COEFS
    vals = tuple(float(x) for x in v)
    if len(vals) != 4:
        raise ValueError("pier_axial_coefs: 4 coeficientes (servicio grav., servicio sísm., último grav., último sísm.)")
    return tuple(min(c, n) for c, n in zip(vals, DEFAULT_COEFS, strict=True))  # type: ignore[return-value]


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
            f"{prefix}.axial.{key}", "C.15.11.3, C.15-2 a C.15-5", f"Esfuerzo axial {label} ≤ {k}·f'c",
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
        f"{prefix}.axial.tension", "C.9.3.2.1, C.15.11.3(c) (C.15-6)", "Tracción mayorada φTn = 0.9·fy·Ast", cap, -dmin.P,
        umbral=umbral, unit="kN", combo=dmin.combo,
        equation=f"φTn = 0.9·{mat.fy_MPa:.0f}·{Ast_mm2:.0f}/1000 = {cap:.1f} kN; Tu = {-dmin.P:.1f} kN")]
