"""Verificaciones de la viga de fundación / amarre (NSR-10 C.10, C.11, C.12, C.15.13, C.21.12.3).

Ids: GB-AX-T, GB-AX-C (fuerza de amarre sola), GB-PM (flexo-axial por estación y combinación),
GB-V, GB-AVMIN, GB-STIR (separación de estribos), GB-DIM, GB-DIM-MIN (DES), GB-RHO-TOP/BOT,
GB-FIT (separación libre de barras), GB-LD (anclaje en los apoyos).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from ..common.checks import cd_check, min_check, ratio_check
from ..common.cover import min_clear_spacing_mm
from ..common.development import ld_simplified, ldh
from ..common.interaction import PMCurve, RebarPoint, Section, check_uniaxial, pm_curve, rectangle
from ..common.materials import Materials
from ..common.phi import PHI_SHEAR, PHI_TENSION_CONTROLLED
from ..common.rebar import Bar, bar
from ..common.shear import av_min, s_max_shear, vc_with_axial, vs, vs_max
from ..types import Check
from .demand import StationForce
from .inputs import GradeBeamGeometry, GradeBeamInput, GradeBeamReinforcement
from .levels import GradeBeamRules


@dataclass(frozen=True)
class BeamSection:
    """Sección de cálculo: geometría + refuerzo + materiales (mm)."""

    g: GradeBeamGeometry
    r: GradeBeamReinforcement
    mat: Materials
    cover_mm: float

    @property
    def b(self) -> float:
        return self.g.b_m * 1e3

    @property
    def h(self) -> float:
        return self.g.h_m * 1e3

    @property
    def dbt(self) -> float:
        return bar(self.r.stirrups.bar).db_mm

    @property
    def y_top(self) -> float:
        """Distancia de la cara superior al centroide de las barras superiores."""
        return self.cover_mm + self.dbt + bar(self.r.top_bar).db_mm / 2.0

    @property
    def y_bot(self) -> float:
        return self.cover_mm + self.dbt + bar(self.r.bottom_bar).db_mm / 2.0

    @property
    def d_bot(self) -> float:
        """d para momento positivo (tracción abajo)."""
        return self.h - self.y_bot

    @property
    def d_top(self) -> float:
        return self.h - self.y_top

    @property
    def d_shear(self) -> float:
        return min(self.d_bot, self.d_top)

    def _row(self, b: Bar, n: int, y: float) -> list[RebarPoint]:
        w = self.b - 2.0 * (self.cover_mm + self.dbt) - b.db_mm
        return [RebarPoint(-w / 2.0 + w * i / (n - 1), y, b.area_mm2) for i in range(n)]

    @cached_property
    def section(self) -> Section:
        rows = self._row(bar(self.r.top_bar), self.r.n_top, self.h / 2.0 - self.y_top)
        rows += self._row(bar(self.r.bottom_bar), self.r.n_bottom, -self.h / 2.0 + self.y_bot)
        return Section(rectangle(self.b, self.h), tuple(rows))

    @cached_property
    def curve_sag(self) -> PMCurve:
        """Compresión arriba ⇒ momento positivo (tracción abajo)."""
        return pm_curve(self.section, self.mat, 90.0, n=60)

    @cached_property
    def curve_hog(self) -> PMCurve:
        return pm_curve(self.section, self.mat, 270.0, n=60)


# --------------------------------------------------------------------------- axial y P-M


def tie_checks(s: BeamSection, T: float, umbral: float) -> list[Check]:
    fy = s.mat.fy_MPa
    Ast = s.r.Ast_mm2
    phiT = PHI_TENSION_CONTROLLED * fy * Ast / 1e3
    phiC = s.curve_sag.phiPn_max_kN
    P0 = s.curve_sag.P0_kN
    return [
        cd_check("GB-AX-T", "C.15.13 (verificar texto NSR-10), C.9.3.2.1",
                 "Fuerza de amarre en tracción", phiT, T, umbral=umbral, unit="kN",
                 equation=f"φTn = 0.90·fy·Ast = 0.90·{fy:.0f}·{Ast:.0f}/1e3 = {phiT:.1f} kN; T = {T:.1f} kN"),
        cd_check("GB-AX-C", "C.15.13 (verificar texto NSR-10), C.10.3.6.2",
                 "Fuerza de amarre en compresión", phiC, T, umbral=umbral, unit="kN",
                 equation=f"φPn,max = 0.65·0.80·P0 = 0.52·{P0:.1f} = {phiC:.1f} kN; T = {T:.1f} kN",
                 note="Pandeo no verificado: la viga está arriostrada lateralmente por el suelo."),
    ]


def pm_check(s: BeamSection, f: StationForce, umbral: float) -> Check:
    curve = s.curve_sag if f.M_kNm >= 0 else s.curve_hog
    res = check_uniaxial(curve, f.P_kN, f.M_kNm)
    face = "abajo" if f.M_kNm >= 0 else "arriba"
    return Check(
        id="GB-PM", clause="C.10.2, C.10.3, C.9.3.2", description="Flexo-axial (diagrama de interacción)",
        kind="cd", value=res.cd, limit=umbral, passes=res.cd >= umbral,
        demand=abs(f.M_kNm), capacity=res.phiMn_at_Pu_kNm, unit="kN·m", governing_combo=f.combo,
        equation=f"x = {f.x_m:.2f} m, Pu = {f.P_kN:.1f} kN, Mu = {f.M_kNm:.1f} kN·m (tracción {face}) "
                 f"[{f.source}]: {res.equation}",
    )


# --------------------------------------------------------------------------- cortante


def shear_capacity_kN(s: BeamSection, Pu: float) -> tuple[float, str]:
    d = s.d_shear
    Ag = s.b * s.h
    Vc = vc_with_axial(s.b, d, Ag, Pu, s.mat)
    st = s.r.stirrups
    Vs = vs(st.Av_mm2, st.s_mm, d, s.mat).value
    Vsm = vs_max(s.b, d, s.mat).value
    phiVn = PHI_SHEAR * (Vc.value + min(Vs, Vsm))
    eq = (f"φVn = 0.75·(Vc + Vs) = 0.75·({Vc.value:.1f} + {min(Vs, Vsm):.1f}) = {phiVn:.1f} kN "
          f"[{Vc.clause}: Vc con Nu = {Pu:.0f} kN; Vs = Av·fyt·d/s, d = {d:.0f} mm]")
    return phiVn, eq


def shear_check(s: BeamSection, f: StationForce, umbral: float) -> Check:
    cap, eq = shear_capacity_kN(s, f.P_kN)
    return cd_check("GB-V", "C.11.1.1, C.11.2, C.11.4.7", "Cortante", cap, f.V_kN, umbral=umbral, unit="kN",
                    combo=f.combo, equation=f"x = {f.x_m:.2f} m, Vu = {abs(f.V_kN):.1f} kN [{f.source}]; {eq}")


def stirrup_s_max(s: BeamSection, rules: GradeBeamRules, Vu_max: float, Pu_for_vc: float) -> tuple[float, str]:
    """Separación máxima de estribos según el nivel (G4) y C.11.4.5."""
    db_long = min(bar(s.r.top_bar).db_mm, bar(s.r.bottom_bar).db_mm)
    bmin = min(s.b, s.h)
    parts: list[tuple[float, str]] = [
        (min(16.0 * db_long, 48.0 * s.dbt, bmin),
         f"{rules.stirrup_compression_clause}: min(16db = {16 * db_long:.0f}, 48dbe = {48 * s.dbt:.0f}, "
         f"bmin = {bmin:.0f})"),
    ]
    d = s.d_shear
    Vc = vc_with_axial(s.b, d, s.b * s.h, Pu_for_vc, s.mat).value
    vs_req = max(Vu_max / PHI_SHEAR - Vc, 0.0)
    sm = s_max_shear(d, vs_req, s.b, s.mat)
    parts.append((sm.value, f"{sm.clause}: {sm.equation}"))
    if rules.stirrup_half_bmin_300:
        parts.append((min(bmin / 2.0, 300.0), f"{rules.stirrup_half_bmin_300}: min(bmin/2, 300 mm)"))
    val = min(p[0] for p in parts)
    return val, "; ".join(p[1] for p in parts)


def stirrup_checks(s: BeamSection, rules: GradeBeamRules, Vu_max: float, Pu_min: float) -> list[Check]:
    smax, eq = stirrup_s_max(s, rules, Vu_max, Pu_min)
    st = s.r.stirrups
    amin = av_min(s.b, st.s_mm, s.mat)
    return [
        ratio_check("GB-STIR", rules.stirrup_compression_clause, "Separación de estribos cerrados (toda la viga)",
                    st.s_mm, smax, unit="mm", equation=f"s = {st.s_mm:.0f} mm ≤ {smax:.0f} mm; {eq}",
                    note=rules.stirrup_hook),
        min_check("GB-AVMIN", "C.11.4.6.3", "Refuerzo mínimo de cortante", st.Av_mm2, amin.value, unit="mm²",
                  equation=f"Av = {st.Av_mm2:.0f} mm² ≥ {amin.equation} = {amin.value:.0f} mm²"),
    ]


# --------------------------------------------------------------------------- detallado


def dim_checks(g: GradeBeamGeometry, rules: GradeBeamRules) -> list[Check]:
    ln = g.clear_span_m
    req = ln / rules.k_dim
    out = [min_check("GB-DIM", rules.dim_clause, f"Dimensión mayor ≥ ln/{rules.k_dim:.0f}",
                     max(g.b_m, g.h_m), req, unit="m",
                     equation=f"max(b, h) = {max(g.b_m, g.h_m):.2f} m ≥ {ln:.2f}/{rules.k_dim:.0f} = {req:.3f} m")]
    if rules.min_dim_clause:
        req2 = min(ln / 20.0, 0.45)
        out.append(min_check("GB-DIM-MIN", rules.min_dim_clause, "Dimensión menor ≥ min(ln/20, 450 mm)",
                             min(g.b_m, g.h_m), req2, unit="m",
                             equation=f"min(b, h) = {min(g.b_m, g.h_m):.2f} m ≥ min({ln:.2f}/20, 0.45) = {req2:.3f} m"))
    return out


def rho_face_min(mat: Materials, company: dict[str, object]) -> tuple[float, str]:
    if "rho_face_min" in company:
        return float(company["rho_face_min"]), "[EMPRESA] company['rho_face_min']"  # type: ignore[arg-type]
    k = max(0.25 * mat.sqrt_fc / mat.fy_MPa, 1.4 / mat.fy_MPa)
    return k, "C.10.5.1 aplicado a cada cara (la demanda alterna de signo)"


def rho_checks(s: BeamSection, company: dict[str, object]) -> list[Check]:
    k, clause = rho_face_min(s.mat, company)
    out = []
    for cid, As, d, face in (("GB-RHO-TOP", s.r.As_top_mm2, s.d_top, "superior"),
                             ("GB-RHO-BOT", s.r.As_bottom_mm2, s.d_bot, "inferior")):
        req = k * s.b * d
        out.append(min_check(cid, clause, f"Refuerzo mínimo cara {face}", As, req, unit="mm²",
                             equation=f"As = {As:.0f} ≥ {k:.5f}·{s.b:.0f}·{d:.0f} = {req:.0f} mm²"))
    return out


def clear_spacing(s: BeamSection, b: Bar, n: int) -> float:
    w = s.b - 2.0 * (s.cover_mm + s.dbt)
    return (w - n * b.db_mm) / (n - 1)


def fit_checks(s: BeamSection, agg_mm: float) -> list[Check]:
    out = []
    for face, lbl, n in (("superior", s.r.top_bar, s.r.n_top), ("inferior", s.r.bottom_bar, s.r.n_bottom)):
        b = bar(lbl)
        sl = clear_spacing(s, b, n)
        req = min_clear_spacing_mm(b, agg_mm)
        out.append(min_check("GB-FIT", "C.7.6.1, C.3.3.2", f"Separación libre de barras, cara {face}", sl, req,
                             unit="mm", equation=f"{n}{lbl}: s libre = {sl:.0f} mm ≥ {req:.0f} mm"))
    return out


def ld_required(s: BeamSection, inp: GradeBeamInput) -> tuple[float, str]:
    """Longitud de anclaje requerida de la barra longitudinal más gruesa (tracción, C.12)."""
    worst = (0.0, "")
    for lbl, top in ((s.r.top_bar, True), (s.r.bottom_bar, False)):
        b = bar(lbl)
        if inp.anchorage_hooked:
            c = ldh(b, s.mat)
        else:
            # ψt = 1.3 si hay más de 300 mm de concreto fresco debajo (C.12.2.4a)
            c = ld_simplified(b, s.mat, top=top and (s.h - s.y_top) > 300.0)
        if c.value > worst[0]:
            worst = (c.value, f"{lbl}: {c}")
    return worst


def ld_check(s: BeamSection, inp: GradeBeamInput, rules: GradeBeamRules) -> Check | None:
    req, eq = ld_required(s, inp)
    if inp.anchorage_available_mm is None:
        return None
    return min_check("GB-LD", rules.anchorage_clause.split(":")[0], "Anclaje del refuerzo continuo en los apoyos",
                     inp.anchorage_available_mm, req, unit="mm",
                     equation=f"disponible {inp.anchorage_available_mm:.0f} mm ≥ {eq}")
