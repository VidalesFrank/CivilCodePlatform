"""Datos de referencia NSR-10 para los datos base del proyecto.

    GET /reference/municipios?q=&departamento=&limit=   búsqueda (nombre sin tildes o código DIVIPOLA)
    GET /reference/municipios/{codigo}                   un municipio (Apéndice A-4)
    GET /reference/seismic?municipio=&perfil=&grupo_uso= Aa, Av, Ae, Ad, zona + Fa, Fv, I
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..auth.dependencies import get_current_user
from ..models.user import User
from ..reference import municipios
from ..reference.nsr10_a2 import PerfilFError, coeficiente_importancia, disipacion_sugerida, fa, fv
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
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Municipio no encontrado en el Apéndice A-4: {ref!r}")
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
    diff = municipios.table_difference(m.codigo)
    if diff:
        out["notas"].append(
            f"La Tabla A.2.3-2 (capitales) da Aa = {diff['tabla_A_2_3_2']['Aa']}, Av = {diff['tabla_A_2_3_2']['Av']}; "
            "se usan los del Apéndice A-4"
        )
    return out
