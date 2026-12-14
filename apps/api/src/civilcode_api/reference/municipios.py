"""Municipios de Colombia con Aa, Av, Ae, Ad y zona de amenaza sísmica.

Los datos están en `nsr10_municipios.json` (no se editan a mano):
1. `apps/api/scripts/extract_nsr10_municipios.py` los extrae del Apéndice A-4 (PDF oficial, Título A).
2. `apps/api/scripts/apply_municipios_empresa.py` aplica Aa, Av y zona de la hoja de la empresa
   (AjusteFHE_V02.xlsx), por decisión del ingeniero (2026-12-14). Ae y Ad siguen siendo del A-4.
   Donde difieren, el valor del A-4 queda en `apendice_A4` y la API lo muestra como nota.
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_FILE = Path(__file__).with_name("nsr10_municipios.json")


@dataclass(frozen=True)
class Municipio:
    codigo: str  # DIVIPOLA (5 dígitos)
    municipio: str
    departamento: str
    Aa: float
    Av: float
    Ae: float
    Ad: float
    zona: str  # baja | intermedia | alta

    def as_dict(self) -> dict[str, Any]:
        return {
            "codigo": self.codigo, "municipio": self.municipio, "departamento": self.departamento,
            "Aa": self.Aa, "Av": self.Av, "Ae": self.Ae, "Ad": self.Ad, "zona": self.zona,
        }


def normalize(text: str) -> str:
    """Minúsculas, sin tildes ni puntuación (para buscar «bogota», «cucuta», «san jose del guaviare»)."""
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())


@lru_cache
def _data() -> dict[str, Any]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


@lru_cache
def all_municipios() -> tuple[Municipio, ...]:
    return tuple(Municipio(**{k: r[k] for k in ("codigo", "municipio", "departamento", "Aa", "Av", "Ae", "Ad", "zona")})
                 for r in _data()["municipios"])


@lru_cache
def _by_code() -> dict[str, Municipio]:
    return {m.codigo: m for m in all_municipios()}


def get(codigo: str) -> Municipio | None:
    return _by_code().get(codigo)


def source_notes() -> dict[str, Any]:
    d = _data()
    difs = [{"codigo": r["codigo"], "municipio": r["municipio"], "departamento": r["departamento"],
             "hoja_empresa": {"Aa": r["Aa"], "Av": r["Av"], "zona": r["zona"]}, "apendice_A4": r["apendice_A4"]}
            for r in d["municipios"] if "apendice_A4" in r]
    return {"fuente": d["fuente"], "nota": d["nota"], "diferencias_apendice_A4": difs}


def a4_difference(codigo: str) -> dict[str, Any] | None:
    """Aa, Av y zona del Apéndice A-4 cuando difieren de los de la hoja de la empresa (los que se usan)."""
    r = next((r for r in _data()["municipios"] if r["codigo"] == codigo), None)
    return r.get("apendice_A4") if r else None


def search(q: str, limit: int = 20, departamento: str | None = None) -> list[Municipio]:
    """Busca por nombre de municipio (y opcionalmente departamento), por código DIVIPOLA o por
    «municipio, departamento». Ordena: exacto, empieza por, contiene."""
    q = q.strip()
    rows = all_municipios()
    if departamento:
        nd = normalize(departamento)
        rows = tuple(m for m in rows if nd in normalize(m.departamento))
    if q.isdigit():
        return [m for m in rows if m.codigo.startswith(q)][:limit]
    name, _, dept = q.partition(",")
    nq, ndept = normalize(name), normalize(dept)
    if not nq:
        return list(rows[:limit]) if departamento else []
    scored: list[tuple[int, str, Municipio]] = []
    for m in rows:
        nm = normalize(m.municipio)
        if ndept and ndept not in normalize(m.departamento):
            continue
        if nm == nq:
            rank = 0
        elif nm.startswith(nq):
            rank = 1
        elif nq in nm:
            rank = 2
        else:
            continue
        scored.append((rank, nm, m))
    scored.sort(key=lambda t: (t[0], t[1]))
    return [m for _, _, m in scored[:limit]]
