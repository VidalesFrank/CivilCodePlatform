"""Adapter que delega el despiece profesional de vigas a `PlataformaDespieceVigas` (TS).

El motor TypeScript que corre en `http://127.0.0.1:3001` (ver
`C:/00_Desarrollo/PlataformaDespieceVigas/backend`) produce el despiece completo con
ejes, membrete, cotas, bastones zigzag, zonas de confinamiento, cuadros de ganchos,
etc. — hoy aproximadamente 600 KB de DWG por pliego. Este servicio Studio delega a
ese backend en lugar de reimplementarlo.

Flujo:
    1. Recupera el `.xlsx` de ETABS desde S3/MinIO (``source_file_key`` de la revisión).
    2. ``POST /api/upload`` (multipart) → agrupa frames colineales en beam groups.
    3. ``POST /api/design`` con todos los ``beamGroupIds`` y el config derivado del
       proyecto (``design_settings``: disipación, fy, fys, recubrimiento, combos).
    4. ``POST /api/design/export/dxf/pliego`` o ``/api/design/export/dxf`` → DWG.

El TS backend es stateful (mantiene ``currentModel``/``lastDesignResults`` en memoria),
así que todo el flujo debe hacerse en un solo trayecto por request Studio.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx

from ..config import get_settings
from ..storage import get_s3_client

DESPIECE_TS_URL = "http://127.0.0.1:3001"
DESPIECE_TIMEOUT_S = 180.0


class DespieceServiceError(RuntimeError):
    """Error delegando al servicio TS (upload/design/export)."""


@dataclass
class DespieceResult:
    """Salida del adapter: bytes del DWG/DXF + metadatos para headers."""

    content: bytes
    content_type: str
    filename: str
    n_groups: int
    n_results: int
    n_beams: int = 0
    n_joists: int = 0


def _download_source_xlsx(bucket: str, key: str) -> bytes:
    """Lee el `.xlsx` de ETABS desde S3/MinIO."""
    client = get_s3_client()
    obj = client.get_object(Bucket=bucket, Key=key)
    body = obj["Body"].read()
    if not body:
        raise DespieceServiceError(f"S3 devolvió un cuerpo vacío para {key!r}")
    return body


def _config_from_project(design_settings: dict[str, Any]) -> dict[str, Any]:
    """Traduce ``projects.design_settings`` al ``ProjectConfig`` esperado por el TS backend.

    Defaults coherentes con el proyecto CDI-Toledo (DMO, fy=420, cover=40, Envolvente),
    pero cada campo se sobreescribe desde los datos base del proyecto cuando existen.
    """
    sismo = (design_settings or {}).get("sismo", {}) or {}
    materiales = (design_settings or {}).get("materiales", {}) or {}
    covers = (materiales.get("recubrimiento_mm") or {}) if isinstance(materiales, dict) else {}

    ductility = sismo.get("disipacion") or "DMO"
    fy = materiales.get("fy_MPa") or 420
    fys = materiales.get("fyt_MPa") or fy
    cover_vigas = covers.get("vigas") if isinstance(covers, dict) else None
    cover = cover_vigas or 40

    return {
        "ductility": ductility,
        "fy": fy,
        "fys": fys,
        "cover": cover,
        "selectedCases": ["Envolvente"],
    }


# Patrones del nombre de un combo que indican que incluye sismo. El motor
# ETABS suele etiquetarlos con "EX"/"EY" (cargas sísmicas) o "/R=" (ya
# reducidos por el coeficiente de disipación). Un combo que no contenga
# ninguno de estos es combo de gravedad pura (CM+CV) y es el adecuado para
# el diseño de nervios según NSR-10 C.9.2.1.
_SEISMIC_PATTERNS = ("EX", "EY", "SX", "SY", "SISM", "/R", "ESP")


def _is_gravity_only(case_name: str) -> bool:
    upper = (case_name or "").upper()
    return not any(p in upper for p in _SEISMIC_PATTERNS)


def _classify_section(
    section_name: str,
    section_width_m: float,
    overrides: dict[str, str] | None,
) -> str:
    """Devuelve 'joist' o 'beam' para una sección dada.

    Orden de prioridad:
      1. Override explícito del proyecto (``design_settings.section_classification``).
      2. Prefijo del sectionName (`V_...` → beam, `N_...` → joist).
      3. Fallback por ancho: < 0.15 m → joist.
    """
    if overrides:
        v = overrides.get(section_name)
        if v in ("beam", "joist"):
            return v
    name = (section_name or "").strip()
    if name.upper().startswith(("V_", "V-", "V ")):
        return "beam"
    if name.upper().startswith(("N_", "N-", "N ")):
        return "joist"
    return "joist" if section_width_m < 0.15 else "beam"


def _combos_by_type(load_cases: list[str]) -> dict[str, list[str]]:
    """Combos recomendados por tipo según los casos del modelo ETABS.

    - Vigas: usa la ``Envolvente`` si existe (trae sismo reducido); si no,
      la lista completa de casos de diseño.
    - Nervios: combos de gravedad (sin ``EX``/``EY``/``/R``), NSR-10 C.9.2.1.
    """
    cases = list(load_cases or [])
    envelope = next((c for c in cases if c.strip().lower().startswith("envolvente")), None)
    beam_cases = [envelope] if envelope else cases
    joist_cases = [c for c in cases if _is_gravity_only(c)]
    if not joist_cases:
        joist_cases = beam_cases  # fallback: si no hay combos sin sismo, usar envolvente
    return {"beam": beam_cases, "joist": joist_cases}


async def fetch_sections_catalog(
    *,
    source_file_key: str,
    source_filename: str,
    design_settings: dict[str, Any] | None,
) -> dict[str, Any]:
    """Devuelve el catálogo de secciones del modelo + la clasificación actual.

    Pensado para que la UI muestre al ingeniero qué secciones son viga / nervio /
    columna y permita cambiar la clasificación (que termina en
    ``design_settings.section_classification``). Hace un upload al TS backend —
    no barato (24 MB subiendo el XLSX), así que la UI debería cachearlo por
    sesión.

    Formato devuelto::

        {
          "sections": [
            {"name": "V_0.35x0.50_21MPa", "width_m": 0.35, "depth_m": 0.50,
             "fc_mpa": 21, "design_type": "Beam", "kind": "beam",
             "source": "override|prefix|default"},
            ...
          ],
          "section_classification": {"V_0.35x0.50_21MPa": "beam", ...},
          "load_cases": [...],
          "stories": [...]
        }
    """
    settings = get_settings()
    xlsx_bytes = _download_source_xlsx(settings.s3_bucket_sources, source_file_key)

    async with httpx.AsyncClient(base_url=DESPIECE_TS_URL, timeout=DESPIECE_TIMEOUT_S) as client:
        files = {
            "file": (
                source_filename or "input_modelo.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        }
        r = await client.post("/api/upload", files=files)
        if r.status_code != 200:
            raise DespieceServiceError(
                f"Upload al servicio TS falló ({r.status_code}): {r.text[:500]}"
            )
        upload = r.json()

    overrides = (design_settings or {}).get("section_classification") or {}
    sections_raw = (upload.get("model") or {}).get("sections") or []
    sections_out: list[dict[str, Any]] = []
    classification: dict[str, str] = {}

    for s in sections_raw:
        name = s.get("name") or ""
        width = float(s.get("width") or 0.0)
        design_type = s.get("designType") or "Beam"
        if design_type == "Column":
            # Columnas no van por este flujo; se marca y la UI las muestra aparte.
            kind, source = "column", "etabs"
        elif name in overrides:
            kind, source = overrides[name], "override"
        elif name.upper().startswith(("V_", "V-", "V ")):
            kind, source = "beam", "prefix"
        elif name.upper().startswith(("N_", "N-", "N ")):
            kind, source = "joist", "prefix"
        else:
            kind = "joist" if width < 0.15 else "beam"
            source = "default"
        classification[name] = kind
        sections_out.append({
            "name": name,
            "width_m": width,
            "depth_m": float(s.get("depth") or 0.0),
            "fc_mpa": s.get("fc") or 21,
            "design_type": design_type,
            "kind": kind,
            "source": source,
        })

    return {
        "sections": sections_out,
        "section_classification": classification,
        "load_cases": upload.get("loadCases") or [],
        "stories": (upload.get("model") or {}).get("stories") or [],
    }


async def generate_despiece_pro(
    *,
    source_file_key: str,
    source_filename: str,
    design_settings: dict[str, Any] | None,
    axis_labels_x: dict[str, str] | None = None,
    axis_labels_y: dict[str, str] | None = None,
    layout: str = "pliego",
    kind_filter: str = "all",
) -> DespieceResult:
    """Ejecuta el flujo completo contra el TS backend y devuelve bytes DWG.

    Parameters
    ----------
    source_file_key: key del ``.xlsx`` en el bucket de sources (``source_file_key``
        de la ``BuildingRevision``).
    source_filename: nombre original (se envía como ``file.name`` al TS backend).
    design_settings: ``projects.design_settings`` (dict). Si es ``None`` se usan defaults.
    layout: ``"pliego"`` (filas de 40 m piso a piso) o ``"detalle"`` (con etiquetas de ejes).
    """
    if layout not in ("pliego", "detalle"):
        raise DespieceServiceError(f"Layout no soportado: {layout!r}")
    if kind_filter not in ("beam", "joist", "all"):
        raise DespieceServiceError(f"kind_filter no soportado: {kind_filter!r}")

    settings = get_settings()
    xlsx_bytes = _download_source_xlsx(settings.s3_bucket_sources, source_file_key)

    async with httpx.AsyncClient(base_url=DESPIECE_TS_URL, timeout=DESPIECE_TIMEOUT_S) as client:
        # 1) Upload
        files = {
            "file": (
                source_filename or "input_modelo.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        }
        r = await client.post("/api/upload", files=files)
        if r.status_code != 200:
            raise DespieceServiceError(
                f"Upload al servicio TS falló ({r.status_code}): {r.text[:500]}"
            )
        upload = r.json()
        beam_groups = upload.get("beamGroups") or []
        if not beam_groups:
            raise DespieceServiceError(
                "El servicio TS no devolvió beamGroups — ¿el XLSX no es un modelo ETABS válido?"
            )
        # Nombres asignados por el TS (V-A, V-B, V-2, N-1, N-A…). Si por alguna
        # razón un grupo no tiene `name`, fallback al id.
        beam_names: dict[str, str] = {
            g["id"]: (g.get("name") or g["id"])
            for g in beam_groups
        }
        # Derivados: ejes ETABS del proyecto → axisLabelsX/Y para el pliego DWG.
        grid_lines = upload.get("gridLines") or {}
        auto_axis_labels_x: dict[str, str] = {}
        auto_axis_labels_y: dict[str, str] = {}
        for gx in grid_lines.get("x", []) or []:
            auto_axis_labels_x[str(gx.get("ordinate"))] = str(gx.get("id") or "")
        for gy in grid_lines.get("y", []) or []:
            auto_axis_labels_y[str(gy.get("ordinate"))] = str(gy.get("id") or "")
        beam_ids = [g["id"] for g in beam_groups]

        # Clasificación viga/nervio por sección. Prioriza el override que haya
        # guardado el usuario en `project.design_settings.section_classification`;
        # fallback a la heurística por prefijo del sectionName.
        section_overrides = (design_settings or {}).get("section_classification") or {}
        load_cases = upload.get("loadCases") or []
        combos_by_type = _combos_by_type(load_cases)
        cases_by_group_id: dict[str, list[str]] = {}
        classification_counts = {"beam": 0, "joist": 0}
        group_kinds: dict[str, str] = {}
        for g in beam_groups:
            section_name = g.get("sectionName") or ""
            width = float(g.get("sectionWidth") or 0.0)
            kind = _classify_section(section_name, width, section_overrides)
            classification_counts[kind] = classification_counts.get(kind, 0) + 1
            cases_by_group_id[g["id"]] = combos_by_type.get(kind) or combos_by_type["beam"]
            group_kinds[g["id"]] = kind

        # Filtro por tipo: si el ingeniero pide solo vigas o solo nervios,
        # restringimos los beamIds que se mandan al TS para que el DWG salga
        # con un único tipo (plano separado por tipo de elemento).
        if kind_filter == "beam":
            beam_ids = [bid for bid in beam_ids if group_kinds.get(bid) == "beam"]
        elif kind_filter == "joist":
            beam_ids = [bid for bid in beam_ids if group_kinds.get(bid) == "joist"]
        if not beam_ids:
            raise DespieceServiceError(
                f"No hay grupos de tipo {kind_filter!r} para despiezar. "
                f"Revise la clasificación de secciones del proyecto."
            )

        # 2) Design — se pasan los nombres automáticos así el TS los devuelve
        #    en los resultados y los pinta en el DXF. Y las combinaciones por
        #    grupo (vigas: envolvente; nervios: gravedad).
        design_req = _config_from_project(design_settings or {})
        design_req["selectedBeamIds"] = beam_ids
        design_req["beamNames"] = beam_names
        design_req["casesByGroupId"] = cases_by_group_id
        r = await client.post("/api/design", json=design_req)
        if r.status_code != 200:
            raise DespieceServiceError(
                f"Diseño en servicio TS falló ({r.status_code}): {r.text[:500]}"
            )
        results = r.json()
        if not isinstance(results, list) or not results:
            raise DespieceServiceError("El servicio TS no devolvió resultados de diseño")

        # 3) Export DWG (DXF → ODA → DWG internamente en el TS backend)
        export_path = "/api/design/export/dxf/pliego" if layout == "pliego" else "/api/design/export/dxf"
        export_body = {
            "axisLabelsX": axis_labels_x or auto_axis_labels_x,
            "axisLabelsY": axis_labels_y or auto_axis_labels_y,
            "beamNames": beam_names,
        }
        r = await client.post(export_path, json=export_body)
        if r.status_code != 200:
            raise DespieceServiceError(
                f"Export DWG en servicio TS falló ({r.status_code}): {r.text[:500]}"
            )
        dwg_bytes = r.content

    kind_suffix = f"_{kind_filter}" if kind_filter != "all" else ""
    base_name = "pliego" if layout == "pliego" else "detalle"
    base = f"despiece_{base_name}{kind_suffix}"
    return DespieceResult(
        content=dwg_bytes,
        content_type="application/acad",
        filename=f"{base}.dwg",
        n_groups=len(beam_ids),
        n_results=len(results),
        n_beams=classification_counts.get("beam", 0),
        n_joists=classification_counts.get("joist", 0),
    )
