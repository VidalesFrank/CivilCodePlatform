"""Desarrollo, anclaje y empalmes del refuerzo — NSR-10 C.12 y C.21.7.5.

Unidades: MPa y mm. Todas las funciones devuelven `Calc` con la ecuación sustituida.
Ninguno de los dos programas de origen tenía esto bien: ARCO solo calcula ld en
dados (coeficiente 0.055 en vez de 1/2.1, ~8× corto) y CivilCode no lo tenía.
"""

from __future__ import annotations

from enum import StrEnum

from .calc import Calc
from .materials import Materials
from .rebar import Bar


class Coating(StrEnum):
    NONE = "none"
    EPOXY = "epoxy"  # cualquier recubrimiento epóxico
    EPOXY_LOW_COVER = "epoxy_low_cover"  # epóxico con rec < 3db o separación libre < 6db


def _psi_e(coating: Coating) -> float:
    return {Coating.NONE: 1.0, Coating.EPOXY: 1.2, Coating.EPOXY_LOW_COVER: 1.5}[coating]


def _psi_t_psi_e(top: bool, coating: Coating) -> tuple[float, float, float]:
    psi_t = 1.3 if top else 1.0  # C.12.2.4(a): > 300 mm de concreto fresco debajo
    psi_e = _psi_e(coating)
    return psi_t, psi_e, min(psi_t * psi_e, 1.7)  # C.12.2.4: ψt·ψe ≤ 1.7


def ld_simplified(
    b: Bar,
    mat: Materials,
    *,
    favorable: bool = True,
    top: bool = False,
    coating: Coating = Coating.NONE,
) -> Calc:
    """C.12.2.2 — longitud de desarrollo a tracción, barra recta, método simplificado.

    favorable=True: separación libre ≥ db, recubrimiento libre ≥ db y estribos ≥ mínimo
    (o separación libre ≥ 2db y recubrimiento ≥ db).
    """
    _, _, pte = _psi_t_psi_e(top, coating)
    small = b.number <= 6
    if favorable:
        k = 2.1 if small else 1.7
    else:
        k = 1.4 if small else 1.1
    raw = mat.fy_MPa * pte / (k * mat.lambda_ * mat.sqrt_fc) * b.db_mm
    val = max(raw, 300.0)
    eq = (
        f"ld = fy·ψtψe/({k}·λ·√f'c)·db = {mat.fy_MPa:.0f}·{pte:.2f}/({k}·{mat.lambda_:.2f}·"
        f"{mat.sqrt_fc:.3f})·{b.db_mm:.1f} = {raw:.0f} mm ≥ 300 mm"
    )
    return Calc(val, "mm", "C.12.2.2", eq)


def ld_general(
    b: Bar,
    mat: Materials,
    *,
    cb_mm: float,
    ktr_mm: float = 0.0,
    top: bool = False,
    coating: Coating = Coating.NONE,
) -> Calc:
    """C.12.2.3 — ld = fy/(1.1λ√f'c) · ψtψeψs/((cb+Ktr)/db) · db, con (cb+Ktr)/db ≤ 2.5.

    Ktr = 40·Atr/(s·n) (C.12.2.3); se permite Ktr = 0 como simplificación.
    """
    _, _, pte = _psi_t_psi_e(top, coating)
    psi_s = 0.8 if b.number <= 6 else 1.0
    conf = min((cb_mm + ktr_mm) / b.db_mm, 2.5)
    raw = mat.fy_MPa / (1.1 * mat.lambda_ * mat.sqrt_fc) * (pte * psi_s / conf) * b.db_mm
    val = max(raw, 300.0)
    eq = (
        f"ld = fy/(1.1λ√f'c)·ψtψeψs/((cb+Ktr)/db)·db = {mat.fy_MPa:.0f}/(1.1·{mat.lambda_:.2f}·"
        f"{mat.sqrt_fc:.3f})·{pte * psi_s:.2f}/{conf:.2f}·{b.db_mm:.1f} = {raw:.0f} mm ≥ 300 mm"
    )
    return Calc(val, "mm", "C.12.2.3", eq)


def ktr(atr_mm2: float, s_mm: float, n_bars: int) -> float:
    """C.12.2.3: Ktr = 40·Atr/(s·n)."""
    return 40.0 * atr_mm2 / (s_mm * n_bars)


def ldc(b: Bar, mat: Materials) -> Calc:
    """C.12.3.2 — desarrollo a compresión: max(0.24fy/(λ√f'c), 0.043fy)·db ≥ 200 mm."""
    k = max(0.24 * mat.fy_MPa / (mat.lambda_ * mat.sqrt_fc), 0.043 * mat.fy_MPa)
    raw = k * b.db_mm
    val = max(raw, 200.0)
    eq = f"ldc = max(0.24fy/(λ√f'c), 0.043fy)·db = {k:.2f}·{b.db_mm:.1f} = {raw:.0f} mm ≥ 200 mm"
    return Calc(val, "mm", "C.12.3.2", eq)


def ldh(
    b: Bar,
    mat: Materials,
    *,
    coating: Coating = Coating.NONE,
    side_cover_ok: bool = False,
    enclosed_by_ties: bool = False,
) -> Calc:
    """C.12.5 — gancho estándar a tracción: ldh = 0.24·ψe·fy/(λ√f'c)·db ≥ max(8db, 150).

    side_cover_ok: ×0.7 (C.12.5.3a; #11 y menores, rec. lateral ≥ 65 mm y, en 90°, ≥ 50 mm en la extensión).
    enclosed_by_ties: ×0.8 (C.12.5.3b).
    """
    psi_e = 1.2 if coating != Coating.NONE else 1.0  # C.12.5.2
    raw = 0.24 * psi_e * mat.fy_MPa / (mat.lambda_ * mat.sqrt_fc) * b.db_mm
    factors = 1.0
    if side_cover_ok and b.number <= 11:
        factors *= 0.7
    if enclosed_by_ties and b.number <= 11:
        factors *= 0.8
    reduced = raw * factors
    val = max(reduced, 8.0 * b.db_mm, 150.0)
    eq = (
        f"ldh = 0.24ψe·fy/(λ√f'c)·db·{factors:.2f} = 0.24·{psi_e:.1f}·{mat.fy_MPa:.0f}/"
        f"({mat.lambda_:.2f}·{mat.sqrt_fc:.3f})·{b.db_mm:.1f}·{factors:.2f} = {reduced:.0f} mm"
        f" ≥ max(8db, 150)"
    )
    return Calc(val, "mm", "C.12.5", eq)


def ldh_seismic(b: Bar, mat: Materials) -> Calc:
    """C.21.7.5.1 — gancho en nudos DES (#3 a #11): ldh = fy·db/(5.4λ√f'c) ≥ max(8db, 150)."""
    raw = mat.fy_MPa * b.db_mm / (5.4 * mat.lambda_ * mat.sqrt_fc)
    val = max(raw, 8.0 * b.db_mm, 150.0)
    eq = (
        f"ldh = fy·db/(5.4λ√f'c) = {mat.fy_MPa:.0f}·{b.db_mm:.1f}/(5.4·{mat.lambda_:.2f}·"
        f"{mat.sqrt_fc:.3f}) = {raw:.0f} mm ≥ max(8db, 150)"
    )
    return Calc(val, "mm", "C.21.7.5.1", eq)


def ld_seismic_straight(b: Bar, mat: Materials, *, top: bool) -> Calc:
    """C.21.7.5.2 — barra recta en nudo DES: 2.5·ldh (≤ 300 mm de concreto debajo) o 3.25·ldh."""
    base = ldh_seismic(b, mat)
    k = 3.25 if top else 2.5
    val = k * base.value
    return Calc(val, "mm", "C.21.7.5.2", f"ld = {k}·ldh = {k}·{base.value:.0f} = {val:.0f} mm")


class SpliceClass(StrEnum):
    A = "A"
    B = "B"


def splice_class(as_prov_over_req: float, fraction_spliced: float) -> SpliceClass:
    """C.12.15.2: clase A solo si As,prov/As,req ≥ 2 y se empalma ≤ 50 % del refuerzo."""
    return SpliceClass.A if as_prov_over_req >= 2.0 and fraction_spliced <= 0.5 else SpliceClass.B


def splice_tension(ld_mm: Calc | float, klass: SpliceClass = SpliceClass.B) -> Calc:
    """C.12.15.1 — traslapo a tracción: A = 1.0·ld, B = 1.3·ld, ≥ 300 mm.

    ld debe calcularse SIN la reducción por exceso de refuerzo de C.12.2.5.
    """
    ld = float(ld_mm)
    k = 1.0 if klass == SpliceClass.A else 1.3
    val = max(k * ld, 300.0)
    return Calc(val, "mm", "C.12.15.1", f"Clase {klass}: {k}·ld = {k}·{ld:.0f} = {k * ld:.0f} mm ≥ 300")


def splice_compression(b: Bar, mat: Materials) -> Calc:
    """C.12.16.1 — traslapo a compresión ≥ 300 mm; ×4/3 si f'c < 21 MPa."""
    fy = mat.fy_MPa
    raw = 0.071 * fy * b.db_mm if fy <= 420 else (0.13 * fy - 24.0) * b.db_mm
    if mat.fc_MPa < 21.0:
        raw *= 4.0 / 3.0
    val = max(raw, 300.0)
    eq = (
        f"ls = 0.071·fy·db = 0.071·{fy:.0f}·{b.db_mm:.1f}"
        if fy <= 420
        else f"ls = (0.13fy−24)·db = ({0.13 * fy - 24:.1f})·{b.db_mm:.1f}"
    )
    return Calc(val, "mm", "C.12.16.1", f"{eq} = {raw:.0f} mm ≥ 300")
