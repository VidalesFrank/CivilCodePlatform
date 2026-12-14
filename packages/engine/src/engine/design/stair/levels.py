"""Requisitos de escaleras por nivel de disipación (regla 6 del contrato).

Matriz (05_nervios_losas_escaleras.md, "Matriz de requisitos por nivel de disipación"):

| Requisito | DES | DMO | DMI | Numeral |
|---|---|---|---|---|
| Flexión, cortante, retracción, separaciones, h_min, deflexión | igual | igual | igual | C.7.6.5, C.7.12, C.9.5, C.10, C.11 (C.21 no regula escaleras) |
| φ cortante | 0.75 | 0.75 | 0.75 | C.9.3.2.3 (C.9.3.4(a) solo para elementos del sistema sísmico) |
| Compatibilidad de deformaciones (escalera rígida en ambos extremos) | obligatoria: Pu sísmico (deriva) ⇒ verificación axial de la losa | aviso | aviso | C.21.13 (solo DES), A.3 |
| Escalera con junta deslizante | no aplica (desacoplada) | no aplica | no aplica | C.21.13 |

Ninguna rama es "DES o no-DES": cada nivel tiene su rama explícita.
"""

from __future__ import annotations

from ..common.checks import cd_check
from ..common.materials import Materials
from ..common.phi import PHI_COMPRESSION_TIED, PHI_TENSION_CONTROLLED
from ..types import Check, DemandSet, Dissipation, TraceStep
from .inputs import StairInput


def split_demands(demands: DemandSet | None) -> list:
    """Las cargas de gravedad salen de StairLoads; el DemandSet solo puede traer demandas
    sísmicas de compatibilidad (C.21.13). Cualquier otra demanda sería ignorada ⇒ error."""
    if demands is None:
        return []
    other = [d for d in demands.demands if not d.seismic]
    if other:
        raise ValueError(
            "Escaleras: las cargas de gravedad se calculan desde StairLoads; el DemandSet solo "
            f"admite demandas sísmicas (seismic=True) de compatibilidad C.21.13. Recibidas: {sorted({d.combo for d in other})}"
        )
    return [d for d in demands.demands if d.seismic]


def level_checks(level: Dissipation | str, inp: StairInput, demands: DemandSet | None, *,
                 h_mm: float, As_long_mm2: float, mat: Materials, umbral: float,
                 ) -> tuple[list[Check], list[str], list[TraceStep]]:
    lv = Dissipation(level)
    seismic = split_demands(demands)
    checks: list[Check] = []
    warnings: list[str] = []
    trace: list[TraceStep] = []
    if inp.slides_at_one_end:
        trace.append(TraceStep("Interacción con la estructura", "C.21.13",
                               "Junta deslizante en un extremo: la escalera no toma deriva", "no aplica"))
        return checks, warnings, trace

    if lv == Dissipation.DES:
        if not seismic:
            raise ValueError(
                "DES (C.21.13): escalera rígida en ambos extremos sin demandas sísmicas de "
                "compatibilidad. Suministre Demand(seismic=True, P=fuerza axial inducida por la "
                "deriva de diseño en el ancho b) o declare slides_at_one_end=True"
            )
        b_mm = inp.geometry.b_m * 1e3
        Ag = b_mm * h_mm
        phiPt = PHI_TENSION_CONTROLLED * As_long_mm2 * mat.fy_MPa / 1e3
        # C.10.3.6.2 (estribos): φPn,max = 0.80·φ·[0.85f'c(Ag − Ast) + fy·Ast]
        phiPc = 0.80 * PHI_COMPRESSION_TIED * (0.85 * mat.fc_MPa * (Ag - As_long_mm2) + mat.fy_MPa * As_long_mm2) / 1e3
        for d in seismic:
            if d.P < 0:
                checks.append(cd_check(
                    "stair.seismic.axial", "C.21.13.3, C.9.3.2.1 (verificar)",
                    "Tracción inducida por la deriva (compatibilidad de deformaciones)",
                    phiPt, d.P, umbral=umbral, unit="kN", combo=d.combo,
                    equation=f"φTn = 0.9·As·fy = 0.9·{As_long_mm2:.0f}·{mat.fy_MPa:.0f}/1e3 = {phiPt:.1f} kN",
                    note="Solo axial; la interacción con Mu de gravedad queda por verificar",
                ))
            else:
                checks.append(cd_check(
                    "stair.seismic.axial", "C.21.13.3, C.10.3.6.2 (verificar)",
                    "Compresión inducida por la deriva (compatibilidad de deformaciones)",
                    phiPc, d.P, umbral=umbral, unit="kN", combo=d.combo,
                    equation=f"φPn,max = 0.8·0.65·[0.85f'c(Ag − Ast) + fy·Ast] = {phiPc:.1f} kN",
                    note="Solo axial; la interacción con Mu de gravedad queda por verificar",
                ))
        warnings.append("DES: la escalera conecta pisos de forma rígida; se recomienda junta deslizante "
                        "en un extremo para desacoplarla de la deriva (C.21.13)")
        trace.append(TraceStep("Compatibilidad de deformaciones", "C.21.13",
                               f"{len(seismic)} demanda(s) sísmica(s) de deriva verificadas a carga axial", "DES"))
    elif lv == Dissipation.DMO:
        warnings.append("DMO: C.21.13 no es exigible; considere la interacción escalera-estructura "
                        "(rigidización de pórticos, A.3) o una junta deslizante")
        trace.append(TraceStep("Compatibilidad de deformaciones", "C.21.13", "No exigida en DMO", "aviso"))
    elif lv == Dissipation.DMI:
        warnings.append("DMI: C.21.13 no es exigible; considere la interacción escalera-estructura (A.3)")
        trace.append(TraceStep("Compatibilidad de deformaciones", "C.21.13", "No exigida en DMI", "aviso"))
    else:  # pragma: no cover
        raise ValueError(f"Nivel de disipación desconocido: {level}")
    return checks, warnings, trace
