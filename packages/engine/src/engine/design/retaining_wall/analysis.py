"""Cargas, estabilidad (servicio) y demandas mayoradas de los elementos del muro, por metro.

Componentes de carga con tipo B.2.4 (D, L, H, E). Convenciones: V > 0 hacia abajo, H > 0 hacia
la puntera (desestabilizante); momentos respecto a la punta de la puntera (x = 0, y = 0).

Estabilidad (servicio, H.6): FS_vol = ΣM_resistente / ΣM_volcante, FS_desl = (μ·N + ca·B +
f·Ep)/ΣH, e = B/2 − x̄, presión lineal o triangular de Meyerhof sobre la longitud de contacto.
La sobrecarga viva NO es estabilizante (B-M5): sus componentes verticales se excluyen de
volcamiento y deslizamiento; para presión de contacto se toma el peor de con/sin sobrecarga.

Diseño interno (B.2.4.2). De las combinaciones con H, B.2.4-2 (1.6H) y B.2.4-7 (0.9D + 1.0E + 1.6H)
lo traen; B.2.4-5 (1.2D + 1.0E + 1.0L) NO incluye H (verificado contra el texto oficial, 2026-12-14),
y B.2.4.2.5 solo regula H en B.2.4-6/-7 (factor 0 si H neutraliza W o E; aquí el empuje activo suma
con E, así que B.2.4-7 conserva 1.6H). El caso sísmico con empuje estático lo cubre B.2.4-7.
Por defecto B.2.4-5 se usa CON 1.6H: criterio [EMPRESA] más estricto que la NSR-10 (decisión del
ingeniero, 2026-12-14). El empuje estático siempre existe y no puede faltar cuando actúa el incremento
sísmico ΔPae (va en E); ASCE 7-10 y posteriores incluyen H con 1.6 donde suma. `company["rw_b245_gamma_H"]`
lo cambia; 0.0 = B.2.4-5 literal de la NSR-10 (sin H). La reacción del suelo
se obtiene de las MISMAS cargas mayoradas (corrige B-M6) y en distribución triangular se reparte
sobre la longitud de contacto 3·(B/2 − e), no sobre B.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property

from .inputs import RetainingWallGeometry, RetainingWallInput, StabilityCase
from .pressure import EarthCoefficients, coefficients, kae, kp_rankine, lateral


@dataclass(frozen=True)
class Load:
    name: str
    kind: str  # "D" | "L" | "H" | "E"
    V: float = 0.0  # kN/m, > 0 hacia abajo
    x: float = 0.0
    H: float = 0.0  # kN/m, > 0 hacia la puntera
    y: float = 0.0
    stabilizing: bool = True  # False ⇒ su V no cuenta como estabilizante (sobrecarga viva)


@dataclass(frozen=True)
class Combo:
    name: str
    D: float
    L: float
    L_on_heel: bool  # la sobrecarga vertical está sobre el talón (si no: solo efecto lateral)
    H: float
    E: float
    clause: str

    @property
    def seismic(self) -> bool:
        return self.E > 0


SERVICE_STATIC = Combo("Servicio estático", 1.0, 1.0, True, 1.0, 0.0, "H.6")
SERVICE_SEISMIC = Combo("Servicio sísmico", 1.0, 1.0, True, 1.0, 1.0, "H.6")


B245_GAMMA_H_NSR10 = 0.0  # B.2.4-5 literal = 1.2D + 1.0E + 1.0L: sin H
B245_GAMMA_H_DEFAULT = 1.6  # [EMPRESA] decisión del ingeniero: B.2.4-5 + 1.6H


def b245_gamma_h(company: dict[str, object] | None) -> float:
    """Factor de H en B.2.4-5: 1.6 por defecto [EMPRESA]; `company["rw_b245_gamma_H"]` = 0 da la NSR-10 literal."""
    g = float((company or {}).get("rw_b245_gamma_H", B245_GAMMA_H_DEFAULT))  # type: ignore[arg-type]
    if g < 0:
        raise ValueError(f"rw_b245_gamma_H = {g} < 0")
    return g


def ultimate_combos(seismic: bool, gamma_h_b245: float = B245_GAMMA_H_DEFAULT) -> list[Combo]:
    out = [
        Combo("1.2D+1.6L+1.6H", 1.2, 1.6, True, 1.6, 0.0, "B.2.4-2"),
        Combo("1.2D+1.6L(lat)+1.6H", 1.2, 1.6, False, 1.6, 0.0, "B.2.4-2 (L fuera del talón)"),
    ]
    if seismic:
        g = gamma_h_b245
        h = f"+{g:g}H" if g > 0 else ""
        cl = ("B.2.4-5" if g == B245_GAMMA_H_NSR10
              else f"B.2.4-5 + {g:g}H [EMPRESA] rw_b245_gamma_H (NSR-10 literal: sin H)")
        out += [
            Combo(f"1.2D+1.0L{h}+1.0E", 1.2, 1.0, True, g, 1.0, cl),
            Combo(f"1.2D+1.0L(lat){h}+1.0E", 1.2, 1.0, False, g, 1.0, f"{cl} (L fuera del talón)"),
            Combo("0.9D+1.6H+1.0E", 0.9, 0.0, False, 1.6, 1.0, "B.2.4-7"),
        ]
    return out


# --------------------------------------------------------------------------- modelo


@dataclass(frozen=True)
class WallModel:
    inp: RetainingWallInput
    g: RetainingWallGeometry

    # ------------------------------------------------------------ geometría derivada
    @property
    def tan_b(self) -> float:
        return math.tan(math.radians(self.inp.backfill.beta_deg))

    @property
    def H(self) -> float:
        """Altura del plano virtual (en el extremo del talón)."""
        g = self.g
        return g.t_base_m + g.H_stem_m + g.heel_m * self.tan_b

    @cached_property
    def co(self) -> EarthCoefficients:
        return coefficients(self.inp.backfill)

    @property
    def q(self) -> float:
        return self.inp.surcharge.q_kPa if self.inp.surcharge else 0.0

    def z_water(self, Hz: float, y_bottom: float) -> float | None:
        """Profundidad del NF desde arriba de un plano de altura Hz con base en y_bottom."""
        w = self.inp.water
        if w is None or w.height_back_m <= y_bottom:
            return None
        return Hz - (w.height_back_m - y_bottom)

    @property
    def gamma_w(self) -> float:
        return self.inp.water.gamma_w_kN_m3 if self.inp.water else 9.81

    def lateral_on(self, Hz: float, y_bottom: float):
        bf = self.inp.backfill
        return lateral(Hz, self.co.K, bf.gamma_kN_m3, bf.gamma_sat_kN_m3, self.z_water(Hz, y_bottom), self.q,
                       self.gamma_w)

    @cached_property
    def kae(self) -> float:
        s = self.inp.seismic
        assert s is not None
        return kae(self.inp.backfill, self.co, s.kh, s.kv) if (s.kh > 0 or s.kv != 0) else self.co.K

    def dK(self) -> float:
        s = self.inp.seismic
        assert s is not None
        return max((1.0 - s.kv) * self.kae - self.co.K, 0.0)

    # ------------------------------------------------------------ pesos
    def weights(self) -> list[Load]:
        g, inp = self.g, self.inp
        gc = inp.gamma_c_kN_m3
        bf = inp.backfill
        ts, Hs = g.t_base_m, g.H_stem_m
        out = [Load("Losa de base", "D", V=gc * g.B_m * ts, x=g.B_m / 2.0, y=ts / 2.0)]
        tt, tb = g.t_top_m, g.t_stem_base_m
        out.append(Load("Vástago (rect.)", "D", V=gc * tt * Hs, x=g.x_back - tt / 2.0, y=ts + Hs / 2.0))
        if tb - tt > 1e-9:
            out.append(Load("Vástago (triáng.)", "D", V=gc * (tb - tt) * Hs / 2.0,
                            x=(g.x_front + 2.0 * (g.x_back - tt)) / 3.0, y=ts + Hs / 3.0))
        if g.has_key:
            out.append(Load("Llave", "D", V=gc * g.key_width_m * g.key_depth_m, x=g.key_x + g.key_width_m / 2.0,
                            y=-g.key_depth_m / 2.0))
        if g.heel_m > 0:
            hw = inp.water.height_back_m if inp.water else 0.0
            sub = min(max(hw - ts, 0.0), Hs)
            dry = Hs - sub
            xc = g.x_back + g.heel_m / 2.0
            if dry > 0:
                out.append(Load("Relleno sobre talón", "D", V=bf.gamma_kN_m3 * g.heel_m * dry, x=xc,
                                y=ts + sub + dry / 2.0))
            if sub > 0:
                assert bf.gamma_sat_kN_m3 is not None
                out.append(Load("Relleno saturado sobre talón", "D", V=bf.gamma_sat_kN_m3 * g.heel_m * sub, x=xc,
                                y=ts + sub / 2.0))
            if self.tan_b > 0:
                ht = g.heel_m * self.tan_b
                out.append(Load("Cuña de relleno (β)", "D", V=bf.gamma_kN_m3 * g.heel_m * ht / 2.0,
                                x=g.x_back + 2.0 * g.heel_m / 3.0, y=ts + Hs + ht / 3.0))
        f = inp.foundation
        if inp.include_front_fill and g.toe_m > 0 and f.Df_front_m > ts:
            h = f.Df_front_m - ts
            out.append(Load("Suelo sobre puntera", "D", V=f.gamma_kN_m3 * g.toe_m * h, x=g.toe_m / 2.0,
                            y=ts + h / 2.0))
        return out

    # ------------------------------------------------------------ cargas completas
    def loads(self) -> list[Load]:
        return list(self._loads)

    @cached_property
    def _loads(self) -> tuple[Load, ...]:
        g, inp, co = self.g, self.inp, self.co
        H = self.H
        weights = self.weights()
        out = list(weights)
        lp = self.lateral_on(H, 0.0)
        out.append(Load("Empuje del relleno", "H", V=lp.soil.F * co.sin_d, x=g.B_m, H=lp.soil.F * co.cos_d,
                        y=lp.soil.arm))
        if lp.water.F > 0:
            out.append(Load("Agua (detrás)", "H", H=lp.water.F, y=lp.water.arm))
        w = inp.water
        if w is not None:
            gw = w.gamma_w_kN_m3
            if w.height_front_m > 0:
                out.append(Load("Agua (delante)", "H", H=-gw * w.height_front_m**2 / 2.0, y=w.height_front_m / 3.0))
            u_heel, u_toe = gw * w.height_back_m, gw * w.height_front_m
            U = (u_toe + u_heel) / 2.0 * g.B_m
            if U > 0:
                xu = g.B_m * (u_toe + 2.0 * u_heel) / (3.0 * (u_toe + u_heel))
                out.append(Load("Subpresión", "H", V=-U, x=xu))
        if self.q > 0:
            out.append(Load("Sobrecarga (lateral)", "L", V=lp.surcharge.F * co.sin_d, x=g.B_m,
                            H=lp.surcharge.F * co.cos_d, y=lp.surcharge.arm, stabilizing=False))
            if g.heel_m > 0:
                out.append(Load("Sobrecarga sobre talón", "L", V=self.q * g.heel_m, x=g.x_back + g.heel_m / 2.0,
                                y=H, stabilizing=False))
        s = inp.seismic
        assert s is not None
        if s.kh > 0 or s.kv != 0:
            dK = self.dK()
            dP = 0.5 * inp.backfill.gamma_kN_m3 * H**2 * dK
            out.append(Load("ΔPae (Mononobe-Okabe)", "E", V=dP * co.sin_d, x=g.B_m, H=dP * co.cos_d,
                            y=s.dPae_height_ratio * H))
            if self.q > 0:
                dPq = self.q * H * dK
                out.append(Load("ΔPae sobrecarga", "E", V=dPq * co.sin_d, x=g.B_m, H=dPq * co.cos_d, y=H / 2.0,
                                stabilizing=False))
            for wl in weights:
                out.append(Load(f"Inercia kh·W: {wl.name}", "E", H=s.kh * wl.V, y=wl.y))
                if s.kv != 0:
                    out.append(Load(f"Inercia kv·W: {wl.name}", "E", V=-s.kv * wl.V, x=wl.x))
        return tuple(out)

    def passive(self) -> tuple[float, float]:
        """(Ep movilizado, profundidad total hp) frente al muro (Rankine, δ = 0)."""
        f = self.inp.foundation
        hp = f.Df_front_m + self.g.key_depth_m
        top = min(f.passive_ignore_top_m, hp)
        Ep = 0.5 * kp_rankine(f.phi_deg) * f.gamma_kN_m3 * (hp**2 - top**2)
        return f.passive_fraction * Ep, hp

    @property
    def mu(self) -> float:
        f = self.inp.foundation
        return f.mu_base if f.mu_base is not None else math.tan(math.radians(2.0 * f.phi_deg / 3.0))


# --------------------------------------------------------------------------- presión de contacto


@dataclass(frozen=True)
class BasePressure:
    N: float
    e: float  # > 0 ⇒ resultante hacia la puntera
    B: float
    q_max: float
    q_min: float
    contact: float  # longitud de contacto (m)

    @property
    def stable(self) -> bool:
        return self.N > 0 and abs(self.e) < self.B / 2.0

    def q_at(self, x: float) -> float:
        """Presión del suelo en x (desde la puntera)."""
        if not self.stable:
            return math.inf
        B, e = self.B, self.e
        if abs(e) <= B / 6.0 + 1e-12:
            return self.N / B + 12.0 * self.N * e * (B / 2.0 - x) / B**3
        s = x if e > 0 else B - x  # distancia desde el borde más cargado
        return max(self.q_max * (1.0 - s / self.contact), 0.0)


def base_pressure(N: float, M_toe: float, B: float) -> BasePressure:
    if N <= 0:
        return BasePressure(N, math.inf, B, math.inf, 0.0, 0.0)
    xbar = M_toe / N
    e = B / 2.0 - xbar
    if abs(e) >= B / 2.0:
        return BasePressure(N, e, B, math.inf, 0.0, 0.0)
    if abs(e) <= B / 6.0 + 1e-12:
        qa, qb = N / B * (1.0 + 6.0 * abs(e) / B), N / B * (1.0 - 6.0 * abs(e) / B)
        return BasePressure(N, e, B, qa, qb, B)
    Lc = 3.0 * (B / 2.0 - abs(e))
    return BasePressure(N, e, B, 2.0 * N / Lc, 0.0, Lc)


# --------------------------------------------------------------------------- estabilidad


def _f(c: Combo, ld: Load) -> float:
    return getattr(c, ld.kind)


def _include(c: Combo, ld: Load) -> bool:
    if ld.kind == "L" and ld.name == "Sobrecarga sobre talón" and not c.L_on_heel:
        return False
    return _f(c, ld) != 0.0


def resultants(loads: list[Load], c: Combo, *, stabilizing_only: bool) -> tuple[float, float, float, float, float]:
    """(N, ΣH, M_resistente, M_volcante, M_neto respecto a la puntera)."""
    N = Hs = MR = MO = 0.0
    for ld in loads:
        if not _include(c, ld):
            continue
        k = _f(c, ld)
        V, H = k * ld.V, k * ld.H
        if stabilizing_only and not ld.stabilizing and V > 0:
            V = 0.0
        N += V
        Hs += H
        if V >= 0:
            MR += V * ld.x
        else:
            MO += -V * ld.x
        if H >= 0:
            MO += H * ld.y
        else:
            MR += -H * ld.y
    return N, Hs, MR, MO, MR - MO


def stability_case(m: WallModel, seismic: bool) -> StabilityCase:
    c = SERVICE_SEISMIC if seismic else SERVICE_STATIC
    loads = m.loads()
    if not seismic:
        loads = [ld for ld in loads if ld.kind != "E"]
    N, Hs, MR, MO, _ = resultants(loads, c, stabilizing_only=True)
    FS_ov = MR / MO if MO > 1e-9 else math.inf
    Ep, _ = m.passive()
    f = m.inp.foundation
    res = max(N, 0.0) * m.mu + f.adhesion_kPa * m.g.B_m + Ep
    FS_sl = res / Hs if Hs > 1e-9 else math.inf
    # presión: peor de con / sin sobrecarga vertical (la sobrecarga no estabiliza pero sí carga)
    worst: BasePressure | None = None
    for stab in (True, False):
        n, _, mr, mo, mnet = resultants(loads, c, stabilizing_only=stab)
        bp = base_pressure(n, mnet, m.g.B_m)
        if worst is None or bp.q_max > worst.q_max or (bp.q_max == worst.q_max and abs(bp.e) > abs(worst.e)):
            worst = bp
    assert worst is not None
    # excentricidad: la del caso sin sobrecarga estabilizante (más desfavorable para volcamiento)
    bp0 = base_pressure(N, MR - MO, m.g.B_m)
    e = bp0.e if abs(bp0.e) >= abs(worst.e) else worst.e
    return StabilityCase(c.name, seismic, N, Hs, MR, MO, FS_ov, FS_sl, e, worst.q_max, worst.q_min, worst.contact)


def quick_stability(m: WallModel) -> tuple[bool, float]:
    """Versión numérica rápida de las verificaciones de estabilidad (para el dimensionamiento):
    (cumple todo, q_max/q_adm del peor caso). Mismas ecuaciones que stability_case + checks."""
    inp, lim, f = m.inp, m.inp.limits, m.inp.foundation
    B = m.g.B_m
    s = inp.seismic
    cases = [False] + ([True] if (s is not None and (s.kh > 0 or s.kv != 0)) else [])
    worst = 0.0
    for seismic in cases:
        sc = stability_case(m, seismic)
        if sc.MO_kNm > 0 and sc.FS_overturning < (lim.overturning_seismic if seismic else lim.overturning_static):
            return False, math.inf
        if sc.FS_sliding < (lim.sliding_seismic if seismic else lim.sliding_static):
            return False, math.inf
        if abs(sc.e_m) > B / (lim.ecc_divisor_seismic if seismic else lim.ecc_divisor_static) * (1 + 1e-9):
            return False, math.inf
        q_adm = f.q_adm_seismic_kPa if (seismic and f.q_adm_seismic_kPa is not None) else f.q_adm_static_kPa
        q = sc.q_max_kPa - (f.gamma_kN_m3 * f.Df_front_m if f.q_adm_is_net else 0.0)
        if q > q_adm * (1 + 1e-12):
            return False, math.inf
        worst = max(worst, q / q_adm)
    return True, worst


# --------------------------------------------------------------------------- demandas mayoradas


@dataclass(frozen=True)
class UltimateState:
    combo: Combo
    bp: BasePressure
    u_toe: float  # subpresión mayorada en la puntera (kPa)
    u_heel: float


def ultimate_state(m: WallModel, c: Combo) -> UltimateState:
    loads = [ld for ld in m.loads() if c.seismic or ld.kind != "E"]
    N, _, _, _, Mnet = resultants(loads, c, stabilizing_only=False)
    bp = base_pressure(N, Mnet, m.g.B_m)
    w = m.inp.water
    ut = uh = 0.0
    if w is not None:
        ut, uh = c.H * w.gamma_w_kN_m3 * w.height_front_m, c.H * w.gamma_w_kN_m3 * w.height_back_m
    return UltimateState(c, bp, ut, uh)


def _up(st: UltimateState, B: float, x: float) -> float:
    return st.bp.q_at(x) + st.u_toe + (st.u_heel - st.u_toe) * x / B


def _integrate(fn, a: float, b: float, n: int = 200) -> tuple[float, float]:
    """(∫f, ∫f·(t − a)) por Simpson (n par)."""
    if b <= a:
        return 0.0, 0.0
    h = (b - a) / n
    F = M = 0.0
    for i in range(n + 1):
        t = a + i * h
        w = 1 if i in (0, n) else (4 if i % 2 else 2)
        v = fn(t)
        F += w * v
        M += w * v * (t - a)
    return F * h / 3.0, M * h / 3.0


def d_factor(m: WallModel, c: Combo) -> float:
    s = m.inp.seismic
    kv = s.kv if (s is not None and c.seismic) else 0.0
    return c.D - c.E * kv


def heel_demand(m: WallModel, st: UltimateState) -> tuple[float, float]:
    """(Mu, Vu) en la cara trasera del vástago. Mu > 0 ⇒ tracción ARRIBA (carga neta hacia abajo)."""
    g, inp, c = m.g, m.inp, st.combo
    if g.heel_m <= 0:
        return 0.0, 0.0
    if not st.bp.stable:
        return math.inf, math.inf
    bf = inp.backfill
    kD = d_factor(m, c)
    ts, Hs = g.t_base_m, g.H_stem_m
    hw = inp.water.height_back_m if inp.water else 0.0
    sub = min(max(hw - ts, 0.0), Hs)
    gs = bf.gamma_sat_kN_m3 or bf.gamma_kN_m3
    w_soil = bf.gamma_kN_m3 * (Hs - sub) + gs * sub
    w_unif = kD * (inp.gamma_c_kN_m3 * ts + w_soil) + (c.L * m.q if c.L_on_heel else 0.0)
    xb, B = g.x_back, g.B_m
    tb = m.tan_b

    def net_down(x: float) -> float:
        wedge = kD * bf.gamma_kN_m3 * (x - xb) * tb
        return w_unif + wedge - _up(st, B, x)

    F, Mx = _integrate(net_down, xb, B)  # Mx = ∫w·(x − xb)
    # componentes verticales de los empujes, aplicadas en el extremo del talón
    co = m.co
    Pv = 0.0
    lp = m.lateral_on(m.H, 0.0)
    Pv += c.H * lp.soil.F * co.sin_d + c.L * lp.surcharge.F * co.sin_d
    if c.seismic:
        Pv += c.E * 0.5 * bf.gamma_kN_m3 * m.H**2 * m.dK() * co.sin_d + c.E * m.q * m.H * m.dK() * co.sin_d
    V = F + Pv
    M = Mx + Pv * g.heel_m
    return M, V


def toe_demand(m: WallModel, st: UltimateState, d_m: float) -> tuple[float, float]:
    """(Mu en la cara frontal, Vu a d de la cara). Mu > 0 ⇒ tracción ABAJO (reacción neta hacia arriba)."""
    g, inp, c = m.g, m.inp, st.combo
    if g.toe_m <= 0:
        return 0.0, 0.0
    if not st.bp.stable:
        return math.inf, math.inf
    kD = d_factor(m, c)
    down = kD * inp.gamma_c_kN_m3 * g.t_base_m
    f = inp.foundation
    if inp.include_front_fill and f.Df_front_m > g.t_base_m:
        down += kD * f.gamma_kN_m3 * (f.Df_front_m - g.t_base_m)
    B = g.B_m

    def net_up(x: float) -> float:
        return _up(st, B, x) - down

    F, _ = _integrate(net_up, 0.0, g.toe_m)
    # momento respecto a la cara: ∫ w·(toe − x) dx
    _, Mx_rel0 = _integrate(net_up, 0.0, g.toe_m)
    M = F * g.toe_m - Mx_rel0
    Vd, _ = _integrate(net_up, 0.0, max(g.toe_m - d_m, 0.0))
    return M, Vd


def stem_demand(m: WallModel, c: Combo, z: float, d_base_m: float | None = None) -> tuple[float, float]:
    """(Mu, Vu) en una sección a profundidad z bajo la corona del vástago. Tracción en la cara del suelo."""
    g, inp = m.g, m.inp
    if z <= 0:
        return 0.0, 0.0
    y_bot = g.t_base_m + g.H_stem_m - z
    lp = m.lateral_on(z, y_bot)
    co = m.co
    Fh = [(c.H * lp.soil.F * co.cos_d, lp.soil.arm), (c.L * lp.surcharge.F * co.cos_d, lp.surcharge.arm),
          (c.H * lp.water.F, lp.water.arm)]
    if c.seismic:
        s = inp.seismic
        assert s is not None
        dK = m.dK()
        Fh.append((c.E * 0.5 * inp.backfill.gamma_kN_m3 * z**2 * dK * co.cos_d, s.dPae_height_ratio * z))
        if m.q > 0:
            Fh.append((c.E * m.q * z * dK * co.cos_d, z / 2.0))
        # inercia del vástago sobre la sección (trapecio t_top → t(z))
        tt = g.t_top_m
        tz = tt + (g.t_stem_base_m - tt) * z / g.H_stem_m
        A = (tt + tz) / 2.0 * z
        yc = z * (tz + 2.0 * tt) / (3.0 * (tt + tz))  # centroide medido desde la sección hacia arriba
        Fh.append((c.E * s.kh * inp.gamma_c_kN_m3 * A, yc))
    V = sum(f for f, _ in Fh)
    M = sum(f * a for f, a in Fh)
    return M, V


def key_demand(m: WallModel) -> tuple[float, float]:
    """(Mu, Vu) en el arranque de la llave por el pasivo movilizado, mayorado con 1.6 (H)."""
    g, f = m.g, m.inp.foundation
    if not g.has_key:
        return 0.0, 0.0
    Kp = kp_rankine(f.phi_deg) * f.passive_fraction
    kd, Df = g.key_depth_m, f.Df_front_m
    zt = min(max(f.passive_ignore_top_m, Df), Df + kd)  # profundidad (desde la superficie) del inicio
    p1, p2 = Kp * f.gamma_kN_m3 * zt, Kp * f.gamma_kN_m3 * (Df + kd)
    ln = Df + kd - zt
    V = (p1 + p2) / 2.0 * ln
    arm = ln * (p1 + 2.0 * p2) / (3.0 * (p1 + p2)) if (p1 + p2) > 0 else 0.0
    return 1.6 * V * arm, 1.6 * V
