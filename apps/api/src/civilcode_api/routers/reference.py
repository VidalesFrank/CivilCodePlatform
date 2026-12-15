"""Datos de referencia NSR-10 para los datos base del proyecto.

    GET /reference/municipios?q=&departamento=&limit=   búsqueda (nombre sin tildes o código DIVIPOLA)
    GET /reference/municipios/{codigo}                   un municipio (Aa/Av/zona de la hoja de la empresa; Ae/Ad del Apéndice A-4)
    GET /reference/seismic?municipio=&perfil=&grupo_uso= Aa, Av, Ae, Ad, zona + Fa, Fv, I
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..auth.dependencies import get_current_user
from ..models.user import User
from ..reference import municipios
from ..reference.nsr10_a2 import PerfilFError, coeficiente_importancia, disipacion_sugerida, fa, fv
from ..reference.nsr10_a3 import (
    PHI_A_OPTIONS,
    PHI_P_OPTIONS,
    PHI_R_OPTIONS,
    calcular_R,
    get_system,
    list_systems,
    validar_sistema_zona,
)
from ..schemas.design_settings import GrupoUso, MunicipioPublic, PerfilSuelo, SeismicReference

router = APIRouter(prefix="/reference", tags=["reference"])


def _municipio_or_404(ref: str) -> municipios.Municipio:
    """Por código DIVIPOLA o por nombre exacto («Medellín», «Armenia, Quindío»)."""
    m = municipios.get(ref.strip())
    if m is None and not ref.strip().isdigit():
        hits = municipios.search(ref, limit=5)
        exact = [h for h in hits if municipios.normalize(h.municipio) == municipios.normalize(ref.split(",")[0])]
        if len(exact) == 1:
            m = exact[0]
        elif len(exact) > 1:
            opts = ", ".join(f"{h.municipio} ({h.departamento}, {h.codigo})" for h in exact)
            raise HTTPException(status.HTTP_409_CONFLICT, f"Municipio ambiguo: {opts}. Use el código DIVIPOLA.")
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Municipio no encontrado: {ref!r}")
    return m


@router.get("/municipios", response_model=list[MunicipioPublic])
async def search_municipios(
    _: Annotated[User, Depends(get_current_user)],
    q: str = Query(default="", max_length=100, description="Nombre (sin importar tildes), «municipio, departamento» o código"),
    departamento: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=200),
) -> list[dict[str, Any]]:
    return [m.as_dict() for m in municipios.search(q, limit=limit, departamento=departamento)]


@router.get("/municipios/{codigo}", response_model=MunicipioPublic)
async def get_municipio(codigo: str, _: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
    m = municipios.get(codigo)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Municipio no encontrado")
    return m.as_dict()


@router.get("/seismic", response_model=SeismicReference)
async def seismic_reference(
    _: Annotated[User, Depends(get_current_user)],
    municipio: str = Query(min_length=1, max_length=100, description="Código DIVIPOLA o nombre"),
    perfil: PerfilSuelo | None = Query(default=None, description="Perfil de suelo A–F (A.2.4)"),
    grupo_uso: GrupoUso | None = Query(default=None, description="Grupo de uso I–IV (A.2.5)"),
) -> dict[str, Any]:
    m = _municipio_or_404(municipio)
    out: dict[str, Any] = {"municipio": m.as_dict(), "perfil": perfil, "grupo_uso": grupo_uso,
                           "disipacion_sugerida": disipacion_sugerida(m.zona), "notas": []}
    if perfil is not None:
        try:
            out["Fa"], out["Fv"] = fa(perfil, m.Aa), fv(perfil, m.Av)
            out["notas"].append(f"Fa de la Tabla A.2.4-3 y Fv de la Tabla A.2.4-4 (perfil {perfil}), interpolados en Aa/Av")
        except PerfilFError as exc:
            out["notas"].append(str(exc))
    if grupo_uso is not None:
        out["I"] = coeficiente_importancia(grupo_uso)
    out["notas"].append(f"Disipación mínima usual en zona {m.zona} para concreto reforzado (A.3.1.3)")
    a4 = municipios.a4_difference(m.codigo)
    if a4:
        out["notas"].append(
            f"Aa y Av de la hoja de la empresa; el Apéndice A-4 da Aa = {a4['Aa']}, Av = {a4['Av']}"
        )
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Sistemas estructurales NSR-10 Título A (Tablas A.3-1 a A.3-4) y cálculo de R
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/structural-systems")
async def structural_systems(
    _: Annotated[User, Depends(get_current_user)],
    material: str | None = Query(default=None, description="Filtra por material: concreto_reforzado / mamposteria / acero_estructural / madera"),
    disipacion: str | None = Query(default=None, description="Filtra por disipación: DMI / DMO / DES"),
    familia: str | None = Query(default=None, description="Filtra por familia: porticos / muros_carga / combinado / dual"),
    zona: str | None = Query(default=None, description="Filtra por zona de amenaza permitida: baja / intermedia / alta"),
) -> dict[str, Any]:
    """Catálogo de sistemas estructurales (Tablas A.3-1 a A.3-4) + factores φₐ/φₚ/φᵣ (A.3.3)."""
    try:
        systems = list_systems(
            material=material,  # type: ignore[arg-type]
            disipacion=disipacion,  # type: ignore[arg-type]
            familia=familia,  # type: ignore[arg-type]
            zona=zona,  # type: ignore[arg-type]
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    return {
        "systems": [
            {
                "id": s.id,
                "familia": s.familia,
                "material": s.material,
                "disipacion": s.disipacion,
                "R0": s.R0,
                "Omega0": s.Omega0,
                "Cd": s.Cd,
                "altura_max_m": s.altura_max_m,
                "zonas_permitidas": list(s.zonas_permitidas),
                "descripcion": s.descripcion,
                "tabla": s.tabla,
                "notas": list(s.notas),
            }
            for s in systems
        ],
        "phi_a_options": [{"id": o.id, "valor": o.valor, "titulo": o.titulo, "descripcion": o.descripcion} for o in PHI_A_OPTIONS],
        "phi_p_options": [{"id": o.id, "valor": o.valor, "titulo": o.titulo, "descripcion": o.descripcion} for o in PHI_P_OPTIONS],
        "phi_r_options": [{"id": o.id, "valor": o.valor, "titulo": o.titulo, "descripcion": o.descripcion} for o in PHI_R_OPTIONS],
    }


@router.get("/structural-systems/compute-R")
async def structural_systems_compute_R(
    _: Annotated[User, Depends(get_current_user)],
    sistema_id: str = Query(description="ID del sistema (ver /reference/structural-systems)"),
    phi_a: float = Query(default=1.0, ge=0.5, le=1.0),
    phi_p: float = Query(default=1.0, ge=0.5, le=1.0),
    phi_r: float = Query(default=1.0, ge=0.5, le=1.0),
    zona: str | None = Query(default=None, description="Zona de amenaza para validar (opcional)"),
) -> dict[str, Any]:
    """Calcula R = R₀·φₐ·φₚ·φᵣ (A.3.3) y valida la combinación con la zona."""
    try:
        s = get_system(sistema_id)
        R = calcular_R(s.R0, phi_a, phi_p, phi_r)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    warning = validar_sistema_zona(sistema_id, zona) if zona else None  # type: ignore[arg-type]
    return {
        "sistema": {
            "id": s.id,
            "descripcion": s.descripcion,
            "R0": s.R0,
            "disipacion": s.disipacion,
            "material": s.material,
            "tabla": s.tabla,
        },
        "phi_a": phi_a,
        "phi_p": phi_p,
        "phi_r": phi_r,
        "R": R,
        "advertencia_zona": warning,
    }
