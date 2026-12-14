"""Fuerza sísmica sobre el elemento no estructural — NSR-10 A.9.4.2 (texto verificado 2026-12-14).

    Fp = (ax·ap/Rp)·g·Mp ≥ (Aa·I/2)·g·Mp                                   (A.9.4-1)
    ax = As + (Sa − As)·hx/heq        si hx ≤ heq                           (A.9.4-2)
    ax = Sa·hx/heq                    si hx > heq
    heq ≈ 0.75·hn;  As = aceleración espectral a T = 0 (= Aa·Fa·I por A.2.6-7)
    A.9.4.8: elementos en la base o por debajo de ella ⇒ ax = Aa·I.

I aparece solo en el mínimo (texto de A.9.4-1; duda D-2 resuelta). Con g·Mp = Wp (peso), Fp en kN/m.
"""

from __future__ import annotations

from ..common.calc import Calc
from .inputs import NSWallSite


def ax_at(site: NSWallSite, hx_m: float) -> Calc:
    """Aceleración en el punto de soporte (fracción de g)."""
    if hx_m <= 0.0:
        v = site.Aa * site.I
        return Calc(v, "g", "A.9.4.8", f"hx = {hx_m:.2f} m ≤ 0 (base o bajo ella): ax = Aa·I = {site.Aa}·{site.I}")
    As, Sa, heq = site.As, site.Sa_g, site.heq
    if hx_m <= heq:
        v = As + (Sa - As) * hx_m / heq
        eq = f"ax = As + (Sa − As)·hx/heq = {As:.4f} + ({Sa:.4f} − {As:.4f})·{hx_m:.2f}/{heq:.2f}"
    else:
        v = Sa * hx_m / heq
        eq = f"ax = Sa·hx/heq = {Sa:.4f}·{hx_m:.2f}/{heq:.2f}"
    return Calc(v, "g", "A.9.4.2.1 (A.9.4-2)", eq)


def fp(site: NSWallSite, ax: float, ap: float, Rp: float, Wp_kN: float) -> tuple[Calc, bool]:
    """Fp por A.9.4-1. Devuelve (Fp, gobierna_mínimo)."""
    main = ax * ap / Rp * Wp_kN
    minimum = site.Aa * site.I / 2.0 * Wp_kN
    gov_min = minimum > main
    v = max(main, minimum)
    eq = (f"Fp = max(ax·ap/Rp·Wp, Aa·I/2·Wp) = max({ax:.4f}·{ap}/{Rp}·{Wp_kN:.3f}, "
          f"{site.Aa}·{site.I}/2·{Wp_kN:.3f}) = max({main:.3f}, {minimum:.3f})")
    return Calc(v, "kN/m", "A.9.4.2 (A.9.4-1)", eq), gov_min
