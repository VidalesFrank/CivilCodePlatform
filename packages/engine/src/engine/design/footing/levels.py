"""Requisitos de zapatas que dependen del nivel de disipación — matriz §3.1.1 de 06_cimentaciones.md.

Una rama explícita por nivel (DES / DMO / DMI) para cada fila que varía (N1–N5, N9); las
filas que no varían (N6–N8, N10, N11) se implementan una sola vez en los demás módulos y se
dejan documentadas aquí. Prohibido el atajo "DES o no-DES" (regla 6 del contrato).

Alcance verificado contra el texto NSR-10 (2026-12): C.21.12 rige SOLO para DES (C.21.12.1.1).
En DMO, N1 y N2 conservan el criterio DES como decisión [EMPRESA] conservadora (no es exigencia
normativa); N3 en DMO sí es normativo: C.21.3.5.3 (empalmes de columnas DMO solo en la mitad
central y a tracción).

N1 anclaje de barras de columna   N2 área de dovelas            N3 empalme dovela–columna (FTG-SPLICE)
N4 confinamiento en la zapata (FTG-CONF-*)   N5 refuerzo superior por levantamiento
N9 vigas de amarre (solo se reporta: es otro módulo)
"""

from __future__ import annotations

import math

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import Exposure, Member, min_clear_cover_mm
from ..common.development import (
    SpliceClass,
    ld_simplified,
    ldc,
    ldh,
    splice_compression,
    splice_tension,
)
from ..common.flexure import phi_mn_rect, rho_temperature
from ..common.materials import Materials
from ..common.phi import PHI_BEARING
from ..common.rebar import Bar, bar
from ..types import Check, Dissipation
from .detailing import bearing_capacity_kN
from .inputs import Column, ColumnTies, DirectionBars, FootingGeometry, FootingReinforcement, LevelDetail

PHI_TENSION_DOWEL = 0.90  # C.9.3.2.1: refuerzo a tracción


def _level(level: Dissipation | str) -> Dissipation:
    lv = Dissipation(level)
    if lv not in (Dissipation.DES, Dissipation.DMO, Dissipation.DMI):  # pragma: no cover
        raise ValueError(f"Nivel de disipación desconocido: {level}")
    return lv


def avail_vertical_mm(g: FootingGeometry, r: FootingReinforcement, cover_mm: float) -> float:
    """Longitud vertical recta disponible para dovelas/barras de columna (apoyadas en la parrilla)."""
    return g.h_m * 1e3 - cover_mm - bar(r.x.bar).db_mm - bar(r.y.bar).db_mm


def column_steel_mm2(col: Column) -> float | None:
    if col.bar and col.n_bars:
        return col.n_bars * bar(col.bar).area_mm2
    return None


# --------------------------------------------------------------------------- N2 área de dovelas


def dowel_area_required_mm2(level: Dissipation | str, Pu_max: float, Pu_min: float, g: FootingGeometry,
                            col: Column, mat: Materials) -> tuple[float, str, str]:
    """(As requerida, ecuación, numeral). Parte común (no varía) + rama por nivel."""
    lv = _level(level)
    phiBn, _ = bearing_capacity_kN(g, col, mat)
    a_min = 0.005 * col.area_m2 * 1e6  # C.15.8.2.1
    a_exc = max(Pu_max - phiBn, 0.0) * 1e3 / (PHI_BEARING * mat.fy_MPa)  # C.15.8.1.2
    a_ten = max(-Pu_min, 0.0) * 1e3 / (PHI_TENSION_DOWEL * mat.fy_MPa)  # C.15.8.1.2(b): tracción en la interfaz
    req = max(a_min, a_exc, a_ten)
    eq = f"max(0.005·Ag = {a_min:.0f}, (Pu − φBn)/(φfy) = {a_exc:.0f}, |Pu,min|/(0.9fy) = {a_ten:.0f})"
    clause = "C.15.8.2.1, C.15.8.1.2(a)(b)"
    a_col = column_steel_mm2(col)
    if lv == Dissipation.DES:
        if a_col is not None:
            req = max(req, a_col)
            eq += f", As,columna = {a_col:.0f} (C.21.12.2.1)"
        clause += ", C.21.12.2.1"
    elif lv == Dissipation.DMO:
        if a_col is not None:
            req = max(req, a_col)
            eq += f", As,columna = {a_col:.0f} ([EMPRESA] criterio DES)"
        clause += ", [EMPRESA] criterio conservador de C.21.12.2.1 (que rige solo DES, C.21.12.1.1)"
    else:  # DMI: solo C.15.8
        pass
    return req, f"As,req = {eq} = {req:.0f} mm²", clause


def dowel_checks(level: Dissipation | str, r: FootingReinforcement, Pu_max: float, Pu_min: float,
                 g: FootingGeometry, col: Column, mat: Materials, cover_mm: float) -> tuple[list[Check], list[str]]:
    lv = _level(level)
    req, eq, clause = dowel_area_required_mm2(lv, Pu_max, Pu_min, g, col, mat)
    prov = r.dowels.area_mm2 if r.dowels else 0.0
    warnings: list[str] = []
    if lv in (Dissipation.DES, Dissipation.DMO) and column_steel_mm2(col) is None:
        warnings.append(f"{lv}: barra/número de barras de la columna no informados; no se pudo exigir "
                        "As,dovelas ≥ As,columna (C.21.12.2.1).")
    out = [min_check("FTG-DOWEL", clause, f"Dovelas columna-zapata ({lv})", prov, req, unit="mm²",
                     equation=f"{eq}; As,prov = {prov:.0f} mm²",
                     note="" if r.dowels else "Sin dovelas: no cumple (nunca se reporta 'cumple' sin acero).")]
    avail = avail_vertical_mm(g, r, cover_mm)
    if r.dowels:  # compresión: no varía (C.15.8.2, C.12.3) — los ganchos no cuentan (C.12.5.5)
        b = bar(r.dowels.bar)
        base = ldc(b, mat)
        # C.12.3.3(a) con el área que exige la transferencia a COMPRESIÓN (C.15.8.1.2, C.15.8.2.1) — no
        # varía por nivel; el desarrollo a tracción de DES/DMO se verifica aparte en FTG-COL-LDH (N1).
        req_c, _, _ = dowel_area_required_mm2(Dissipation.DMI, Pu_max, max(Pu_min, 0.0), g, col, mat)
        red = min(req_c / prov, 1.0)
        need = max(base.value * red, 200.0)
        out.append(min_check(
            "FTG-DOWEL-LD", "C.15.8.2, C.12.3.2, C.12.3.3", "Desarrollo a compresión de dovelas en la zapata",
            avail, need, unit="mm",
            equation=(f"Disponible = h − rec − db,x − db,y = {avail:.0f} mm ≥ ldc·As,req/As,prov = "
                      f"{base.value:.0f}·{red:.2f} = {need:.0f} mm; {base.equation}"),
        ))
    return out, warnings


# --------------------------------------------------------------------------- N1 anclaje de la columna


def anchorage_checks(level: Dissipation | str, g: FootingGeometry, col: Column, r: FootingReinforcement,
                     mat: Materials, cover_mm: float, Pu_min: float) -> tuple[list[Check], list[str]]:
    lv = _level(level)
    avail = avail_vertical_mm(g, r, cover_mm)
    anchor_bar = col.bar or (r.dowels.bar if r.dowels else None)
    if lv == Dissipation.DES:
        if anchor_bar is None:
            return [], ["DES: sin barra de columna ni dovelas; no se verificó C.21.12.2.1."]
        c = ldh(bar(anchor_bar), mat, side_cover_ok=True)
        return [min_check(
            "FTG-COL-LDH", "C.21.12.2.1, C.21.12.2.2, C.12.5",
            "DES: barras de columna desarrolladas a tracción en la zapata (gancho 90° al fondo, hacia el centro)",
            avail, c.value, unit="mm",
            equation=f"Disponible = {avail:.0f} mm ≥ ldh({anchor_bar}) = {c.value:.0f} mm; {c.equation}")], []
    if lv == Dissipation.DMO:
        if anchor_bar is None:
            return [], ["DMO: sin barra de columna ni dovelas; no se verificó C.21.12.2.1."]
        c = ldh(bar(anchor_bar), mat, side_cover_ok=True)
        return [min_check(
            "FTG-COL-LDH", "[EMPRESA] criterio de C.21.12.2.1 (rige solo DES, C.21.12.1.1), C.12.5",
            "DMO: barras de columna desarrolladas a tracción en la zapata (criterio conservador)",
            avail, c.value, unit="mm",
            equation=f"Disponible = {avail:.0f} mm ≥ ldh({anchor_bar}) = {c.value:.0f} mm; {c.equation}")], []
    # DMI: compresión (FTG-DOWEL-LD). Tracción solo si hay levantamiento calculado (no varía).
    if Pu_min < 0 and r.dowels:
        c = ldh(bar(r.dowels.bar), mat, side_cover_ok=True)
        return [min_check(
            "FTG-DOWEL-LDH", "C.15.8.1.2(b), C.12.5",
            "DMI: dovelas a tracción por levantamiento (gancho)", avail, c.value, unit="mm",
            equation=f"Pu,min = {Pu_min:.1f} kN < 0; disponible = {avail:.0f} ≥ ldh = {c.value:.0f} mm")], []
    return [], []


# --------------------------------------------------------------------------- N5 levantamiento


def top_depths_mm(g: FootingGeometry, r: FootingReinforcement) -> tuple[float, float]:
    """d de la parrilla superior (recubrimiento C.7.7.1(b): expuesto al suelo)."""
    h = g.h_m * 1e3
    tx, ty = r.top_x, r.top_y
    bx = bar(tx.bar) if tx else bar("#5")
    by = bar(ty.bar) if ty else bar("#5")
    cov = max(min_clear_cover_mm(Exposure.EXPOSED, Member.SLAB_WALL_JOIST, bx),
              min_clear_cover_mm(Exposure.EXPOSED, Member.SLAB_WALL_JOIST, by))
    return h - cov - bx.db_mm / 2, h - cov - bx.db_mm - by.db_mm / 2


def top_moments_kNm(T: float, g: FootingGeometry, col: Column) -> dict[str, float]:
    """Flexión negativa en la cara por levantamiento T (kN): la carga neta hacia abajo sobre los
    voladizos es T/A (peso propio y relleno menos la reacción del suelo, que se reduce en T)."""
    cx, cy = col.eq_dims
    w = T / g.area_m2
    lx = max(g.col_x_m - cx / 2 + g.B_m / 2, g.B_m / 2 - g.col_x_m - cx / 2, 0.0)
    ly = max(g.col_y_m - cy / 2 + g.L_m / 2, g.L_m / 2 - g.col_y_m - cy / 2, 0.0)
    return {"x": w * g.L_m * lx**2 / 2, "y": w * g.B_m * ly**2 / 2}


def uplift_checks(level: Dissipation | str, T: float, combo: str, g: FootingGeometry, col: Column,
                  r: FootingReinforcement, mat: Materials, umbral: float) -> list[Check]:
    """FTG-FLEX-TOP (no varía, C.15.4.1) y, solo DES, FTG-ASMIN-TOP (C.21.12.2.4 → C.10.5)."""
    lv = _level(level)
    if T <= 0:
        return []
    out: list[Check] = []
    Mu = top_moments_kNm(T, g, col)
    d = dict(zip(("x", "y"), top_depths_mm(g, r), strict=True))
    tops = {"x": r.top_x, "y": r.top_y}
    for dr in ("x", "y"):
        b = (g.L_m if dr == "x" else g.B_m) * 1e3
        As = tops[dr].area_mm2 if tops[dr] else 0.0
        cap = phi_mn_rect(As, b, d[dr], mat).value if As > 0 else 0.0
        out.append(cd_check(
            f"FTG-FLEX-TOP-{dr.upper()}", "C.15.4.1, C.10.2", f"Flexión negativa por levantamiento ({dr})",
            cap, Mu[dr], umbral=umbral, unit="kN·m", combo=combo,
            equation=f"Mu⁻ = (T/A)·ancho·l²/2 = {Mu[dr]:.1f} kN·m; As,sup = {As:.0f} mm², d = {d[dr]:.0f} mm",
        ))
        if lv == Dissipation.DES:
            req = rho_temperature(mat.fy_MPa) * b * g.h_m * 1e3
            out.append(min_check(
                f"FTG-ASMIN-TOP-{dr.upper()}", "C.21.12.2.4, C.10.5.4",
                f"DES: refuerzo superior mínimo con levantamiento ({dr})", As, req, unit="mm²",
                equation=f"As,sup ≥ 0.0018·b·h = {req:.0f} mm²; provisto {As:.0f} mm²",
            ))
        elif lv == Dissipation.DMO:
            pass  # solo la flexión calculada (C.15.4.1); C.21.12.2.4 rige solo DES (C.21.12.1.1)
        else:
            pass  # DMI: solo la flexión calculada (C.15.4.1)
    return out


def top_bars_for(level: Dissipation | str, T: float, g: FootingGeometry, col: Column, mat: Materials,
                 cands: tuple[Bar, ...], dr: str) -> DirectionBars | None:
    """Parrilla superior para levantamiento (design): As = máx(As,req, As,min si DES)."""
    from ..common.flexure import as_required_rect

    lv = _level(level)
    if T <= 0:
        return None
    Mu = top_moments_kNm(T, g, col)[dr]
    b = (g.L_m if dr == "x" else g.B_m) * 1e3
    s_max = min(3 * g.h_m * 1e3, 450.0)
    for bb in cands:
        d = g.h_m * 1e3 - 50.0 - bb.db_mm * (1.5 if dr == "y" else 0.5)
        need = as_required_rect(Mu, b, d, mat).value if Mu > 0 else 0.0
        if not math.isfinite(need):
            continue
        if lv == Dissipation.DES:
            need = max(need, rho_temperature(mat.fy_MPa) * b * g.h_m * 1e3)
        n = max(math.ceil(need / bb.area_mm2 - 1e-9), math.ceil((b - 150.0) / s_max) + 1, 2)
        return DirectionBars(bb.label, n)
    return None


# --------------------------------------------------------------------------- N3, N4, N9 reportados


def level_detail(level: Dissipation | str, g: FootingGeometry, col: Column, r: FootingReinforcement,
                 mat: Materials, Pu_max: float, Pu_min: float, T_uplift: float, Aa: float | None,
                 bars_compression: bool = False) -> tuple[LevelDetail, list[str]]:
    lv = _level(level)
    warnings: list[str] = []
    sb = col.bar or (r.dowels.bar if r.dowels else None)
    ld = ld_simplified(bar(sb), mat).value if sb else None
    tension_lap = splice_tension(ld, SpliceClass.B).value if ld else None
    bx, by = col.dims
    edge = min(g.col_x_m - bx / 2 + g.B_m / 2, g.B_m / 2 - g.col_x_m - bx / 2,
               g.col_y_m - by / 2 + g.L_m / 2, g.L_m / 2 - g.col_y_m - by / 2)
    # C.15.13.1(a) → A.3.6.4.2: T ≥ 0.25·Aa·P del elemento más cargado de los que se interconectan
    # (aquí con el Pu mayorado de ESTA zapata; la viga de amarre usa el mayor de los conectados).
    tie_force = 0.25 * Aa * Pu_max if Aa is not None else None
    if lv == Dissipation.DES:
        anchorage = "Barras de la columna a tracción, gancho 90° al fondo hacia el centro (C.21.12.2.1-2)"
        splice = ("Sin traslapo en la base: solo en la mitad central de la columna, a tracción clase B "
                  "(C.21.6.3.2, C.12.15)")
        conf = edge < g.h_m / 2
        conf_depth = min(g.h_m * 1e3, ld) if (conf and ld) else (g.h_m * 1e3 if conf else None)
        if conf:
            warnings.append(f"DES: borde de la columna a {edge * 1e3:.0f} mm < h/2 del borde de la zapata: "
                            f"estribos de C.21.6.4.2-4 dentro de la zapata en {conf_depth:.0f} mm (C.21.12.2.3).")
        tie = "Requeridas en dos direcciones (C.21.12.3, C.15.13; fuerza por A.3.6.4.2: T ≥ 0.25·Aa·Pu)"
    elif lv == Dissipation.DMO:
        anchorage = ("Barras de la columna a tracción, gancho 90° hacia el centro ([EMPRESA] criterio "
                     "conservador de C.21.12.2.1-2, que rige solo DES)")
        splice = ("Sin traslapo en la base: solo en la mitad central de la columna, a tracción clase B "
                  "(C.21.3.5.3, C.12.15)")
        conf, conf_depth = False, None
        tie = "Requeridas (A.3.6.4.2, C.15.13; T ≥ 0.25·Aa·Pu)"
    else:
        anchorage = "Dovelas a compresión, desarrollo recto ldc (C.15.8.2, C.12.3)"
        if bars_compression and sb:
            splice = "Traslapo a compresión sobre la zapata (C.12.16.1)"
            lap = splice_compression(bar(sb), mat).value
        else:
            splice = "Traslapo a tracción clase B (C.12.17.2): hay combinaciones con tracción o sin barra"
            lap = tension_lap
        conf, conf_depth = False, None
        tie = ("Requeridas también en DMI y en zona de amenaza baja (A.3.6.4.2 no distingue zona; "
               "C.15.13, C.15.13.3.1 ln/40; T ≥ 0.25·Aa·Pu)")
        tension_lap = lap
    if T_uplift > 0 and lv != Dissipation.DES:
        warnings.append(f"{lv}: levantamiento de {T_uplift:.0f} kN: parrilla superior por flexión calculada "
                        "(C.15.4.1); el mínimo de C.21.12.2.4 es solo DES.")
    return LevelDetail(str(lv), anchorage, splice, tension_lap, conf, conf_depth, tie, tie_force,
                       T_uplift > 0), warnings


# --------------------------------------------------------------------------- N3 empalme dovela–columna


def lap_required_mm(level: Dissipation | str, col: Column, r: FootingReinforcement, mat: Materials,
                    bars_compression: bool) -> tuple[float, str, str]:
    """Longitud que deben sobresalir las dovelas de la zapata (traslapo con la columna)."""
    lv = _level(level)
    sb = col.bar or (r.dowels.bar if r.dowels else None)
    if sb is None:
        return math.inf, "Sin barra de columna ni dovelas", "C.12.15"
    b = bar(sb)
    ld = ld_simplified(b, mat)  # sin reducción por exceso de refuerzo (C.12.15.1)
    lap_t = splice_tension(ld, SpliceClass.B)
    if lv in (Dissipation.DES, Dissipation.DMO):
        # Misma regla, artículo propio por nivel: DES C.21.6.3.2; DMO C.21.3.5.3 ("los empalmes por traslapo
        # se permiten únicamente en la mitad central de la longitud del elemento", diseñados a tracción).
        art = "C.21.6.3.2" if lv == Dissipation.DES else "C.21.3.5.3"
        if col.clear_height_m is None:
            return (math.inf, f"{lv}: luz libre de la columna no informada; no se puede ubicar el empalme en la "
                    f"mitad central ({art})", f"{art}, C.12.15.1")
        lu4 = col.clear_height_m * 1e3 / 4
        return (lu4 + lap_t.value,
                f"Empalme solo en la mitad central: Lu/4 + ls(B) = {lu4:.0f} + 1.3·{ld.value:.0f} = "
                f"{lu4 + lap_t.value:.0f} mm; {ld.equation}",
                f"{art}, C.12.15.1")
    # DMI: según la demanda
    if bars_compression:
        c = splice_compression(b, mat)
        return c.value, f"Barras siempre a compresión ⇒ traslapo a compresión: {c.equation}", "C.12.16.1, C.12.17.2"
    return (lap_t.value, f"Hay tracción en las barras ⇒ clase B: 1.3·ld = {lap_t.value:.0f} mm; {ld.equation}",
            "C.12.17.2, C.12.15.1")


def splice_check(level: Dissipation | str, col: Column, g: FootingGeometry, r: FootingReinforcement,
                 mat: Materials, cover_mm: float, bars_compression: bool) -> list[Check]:
    if r.dowels is None:
        return []  # FTG-DOWEL ya no cumple
    req, eq, clause = lap_required_mm(level, col, r, mat, bars_compression)
    prov = r.dowels.projection_mm or 0.0
    b = bar(r.dowels.bar)
    emb = avail_vertical_mm(g, r, cover_mm)
    total = emb + 12 * b.db_mm + prov  # C.7.1.2: gancho de 90° con extensión 12db apoyado en la parrilla
    return [min_check(
        "FTG-SPLICE", clause, f"Empalme dovela–columna ({_level(level)}): proyección sobre la zapata",
        prov, req, unit="mm",
        equation=(f"{eq}; proyección provista = {prov:.0f} mm. Dovela: {emb:.0f} (embebida) + "
                  f"{12 * b.db_mm:.0f} (gancho 12db) + {prov:.0f} = {total:.0f} mm"),
        note="" if r.dowels.projection_mm is not None else "Proyección no informada: no cumple.",
    )]


def required_projection_mm(level: Dissipation | str, col: Column, r: FootingReinforcement, mat: Materials,
                           bars_compression: bool) -> float | None:
    req = lap_required_mm(level, col, r, mat, bars_compression)[0]
    return math.ceil(req / 50.0) * 50.0 if math.isfinite(req) else None


# --------------------------------------------------------------------------- N4 confinamiento


def confinement_required(level: Dissipation | str, g: FootingGeometry, col: Column, mat: Materials,
                         dowel_bar: str | None) -> tuple[bool, float | None]:
    """(requerido, profundidad mm). DES: borde de la columna a < h/2 del borde ⇒ min(h, ld) (C.21.12.2.3)."""
    lv = _level(level)
    if lv == Dissipation.DES:
        bx, by = col.dims
        edge = min(g.col_x_m - bx / 2 + g.B_m / 2, g.B_m / 2 - g.col_x_m - bx / 2,
                   g.col_y_m - by / 2 + g.L_m / 2, g.L_m / 2 - g.col_y_m - by / 2)
        if edge >= g.h_m / 2:
            return False, None
        sb = col.bar or dowel_bar
        ld = ld_simplified(bar(sb), mat).value if sb else math.inf
        return True, min(g.h_m * 1e3, ld)
    if lv == Dissipation.DMO:
        return False, None  # C.21.12.2.3 rige solo DES (C.21.12.1.1)
    return False, None  # DMI: no exigido


def _tie_demand(col: Column, mat: Materials, tie: Bar, legs_x: int, legs_y: int, s_mm: float,
                long_db_mm: float) -> tuple[float, float, float, str]:
    """(Ash,req ramas ∥ x, Ash,req ramas ∥ y, s_max, ecuación) — C.21.6.4.3 y C.21.6.4.4(b)."""
    bx, by = (d * 1e3 for d in col.dims)
    bcx, bcy = bx - 2 * col.cover_mm, by - 2 * col.cover_mm  # núcleo al borde exterior del estribo
    Ag = col.area_m2 * 1e6
    Ach = bcx * bcy
    fc = col.fc_MPa or mat.fc_MPa
    k1, k2 = 0.3 * (Ag / Ach - 1), 0.09
    k = max(k1, k2) * fc / mat.fyt
    hx = max(bcx / (legs_y - 1), bcy / (legs_x - 1))
    so = min(max(100.0 + (350.0 - hx) / 3.0, 100.0), 150.0)
    s_max = min(min(bx, by) / 4, 6 * long_db_mm, so)
    eq = (f"bc = {bcx:.0f}×{bcy:.0f} mm, Ag/Ach = {Ag / Ach:.3f}; Ash/(s·bc) = max(0.3(Ag/Ach−1), 0.09)·f'c/fyt "
          f"= max({k1:.4f}, {k2})·{fc:.0f}/{mat.fyt:.0f} = {k:.5f}; hx = {hx:.0f} ⇒ so = {so:.0f}; "
          f"s_max = min(b/4, 6db, so) = {s_max:.0f} mm")
    return k * s_mm * bcy, k * s_mm * bcx, s_max, eq


def confinement_checks(level: Dissipation | str, g: FootingGeometry, col: Column, r: FootingReinforcement,
                       mat: Materials) -> list[Check]:
    req, depth = confinement_required(level, g, col, mat, r.dowels.bar if r.dowels else None)
    if not req:
        return []
    clause = "C.21.12.2.3, C.21.6.4.2-4"
    long_db = bar(col.bar or (r.dowels.bar if r.dowels else "#5")).db_mm
    t = r.col_ties
    if t is None:
        ax, _, s_max, eq = _tie_demand(col, mat, bar("#3"), 2, 2, 100.0, long_db)
        return [min_check("FTG-CONF-AREA-X", clause, "DES: estribos de la columna dentro de la zapata",
                          0.0, ax, unit="mm²", equation=f"Sin estribos en la zapata; {eq}",
                          note="Requeridos: borde de la columna a menos de h/2 del borde de la zapata.")]
    tb = bar(t.bar)
    ax, ay, s_max, eq = _tie_demand(col, mat, tb, t.legs_x, t.legs_y, t.spacing_mm, long_db)
    px, py = t.legs_x * tb.area_mm2, t.legs_y * tb.area_mm2
    ext = t.n_sets * t.spacing_mm
    return [
        min_check("FTG-CONF-AREA-X", clause, "DES: Ash de estribos en la zapata (ramas ∥ x)", px, ax, unit="mm²",
                  equation=f"{eq}; Ash,req = {ax:.0f} mm² (s = {t.spacing_mm:.0f}); provisto {t.legs_x}·{tb.area_mm2:.0f}"),
        min_check("FTG-CONF-AREA-Y", clause, "DES: Ash de estribos en la zapata (ramas ∥ y)", py, ay, unit="mm²",
                  equation=f"Ash,req = {ay:.0f} mm²; provisto {t.legs_y}·{tb.area_mm2:.0f}"),
        ratio_check("FTG-CONF-S", "C.21.6.4.3", "DES: separación de estribos en la zapata", t.spacing_mm / s_max,
                    1.0, unit="mm", equation=f"s = {t.spacing_mm:.0f} ≤ {s_max:.0f} mm"),
        min_check("FTG-CONF-EXT", "C.21.12.2.3", "DES: extensión de los estribos dentro de la zapata",
                  ext, depth, unit="mm",
                  equation=f"n·s = {t.n_sets}·{t.spacing_mm:.0f} = {ext:.0f} ≥ min(h, ld) = {depth:.0f} mm"),
    ]


def propose_ties(level: Dissipation | str, g: FootingGeometry, col: Column, mat: Materials,
                 dowel_bar: str | None) -> ColumnTies | None:
    """design(): estribos mínimos que cumplen C.21.6.4 (#3 hasta barras #10, #4 para #11+, C.7.10.5.1)."""
    req, depth = confinement_required(level, g, col, mat, dowel_bar)
    if not req:
        return None
    lb = bar(col.bar or dowel_bar or "#5")
    tb = bar("#3") if lb.number <= 10 else bar("#4")
    for legs in range(2, 9):
        _, _, s_max, _ = _tie_demand(col, mat, tb, legs, legs, 100.0, lb.db_mm)
        s = max(50.0, math.floor(s_max / 25.0) * 25.0)
        ax, ay, _, _ = _tie_demand(col, mat, tb, legs, legs, s, lb.db_mm)
        if legs * tb.area_mm2 >= max(ax, ay):
            return ColumnTies(tb.label, s, math.ceil(depth / s - 1e-9), legs, legs)
    return None
