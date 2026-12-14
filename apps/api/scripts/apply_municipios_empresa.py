"""Aplica los Aa, Av y zona de la hoja de la empresa (AjusteFHE, hoja «Municipios») a
`nsr10_municipios.json`.

Decisión del ingeniero (2026-12-14): Aa, Av y zona de amenaza salen de la hoja de la empresa;
Ae y Ad (que la hoja no trae) siguen saliendo del Apéndice A-4. Donde la hoja y el A-4 difieren,
el valor del A-4 queda guardado en `apendice_A4` de la fila y la API lo muestra como nota.

Uso (desde la raíz del repo):
    py -3.12 apps/api/scripts/apply_municipios_empresa.py "<ruta>/AjusteFHE_V02.xlsx"

Idempotente: parte siempre de los valores del A-4 (los de `apendice_A4` si ya se aplicó antes).
"""

from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

import openpyxl

JSON = Path(__file__).resolve().parents[1] / "src/civilcode_api/reference/nsr10_municipios.json"


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())


def _zona(Aa: float, Av: float) -> str:  # noqa: N803 — A.2.3
    m = max(Aa, Av)
    return "alta" if m > 0.20 + 1e-9 else "intermedia" if m > 0.10 + 1e-9 else "baja"


def main(xlsx: str) -> None:
    data = json.loads(JSON.read_text(encoding="utf-8"))
    rows = data["municipios"]
    # Volver a la base A-4 si el script ya se aplicó.
    for r in rows:
        a4 = r.pop("apendice_A4", None)
        if a4:
            r.update(a4)
    by_code = {r["codigo"]: r for r in rows}
    by_name: dict[str, list[dict]] = {}
    for r in rows:
        by_name.setdefault(_norm(r["municipio"]), []).append(r)

    ws = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)["Municipios"]
    seen: set[str] = set()
    seen_rows: dict[str, tuple[float, float, str]] = {}
    codigo_corregido: list[dict] = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[1] is None:
            continue
        name, code = str(row[0]).strip(), f"{int(row[1]):05d}"
        Aa, Av, zona = float(row[2]), float(row[3]), str(row[4]).strip().lower()  # noqa: N806
        if code in seen_rows:
            if seen_rows[code] != (Aa, Av, zona):
                raise SystemExit(f"Municipio repetido con valores distintos en la hoja: {name} ({code})")
            continue  # fila repetida idéntica (p. ej. Bogotá D. C.)
        seen_rows[code] = (Aa, Av, zona)
        r = by_code.get(code)
        if r is None:  # código errado en la hoja: emparejar por nombre
            cands = [c for c in by_name.get(_norm(name), []) if c["codigo"] not in seen]
            if len(cands) != 1:
                raise SystemExit(f"No se pudo emparejar {name} ({code}) con el Apéndice A-4")
            codigo_corregido.append({"municipio": name, "codigo_hoja": code, "codigo_divipola": cands[0]["codigo"]})
            r = cands[0]
        if r["codigo"] in seen:
            raise SystemExit(f"Municipio repetido en la hoja: {name} ({code})")
        seen.add(r["codigo"])
        if not (0.05 <= Aa <= 0.50 and 0.05 <= Av <= 0.50) or _zona(Aa, Av) != zona:
            raise SystemExit(f"Valores incoherentes en la hoja: {name} Aa={Aa} Av={Av} zona={zona}")
        if (Aa, Av, zona) != (r["Aa"], r["Av"], r["zona"]):
            r["apendice_A4"] = {"Aa": r["Aa"], "Av": r["Av"], "zona": r["zona"]}
            r.update({"Aa": Aa, "Av": Av, "zona": zona})
    faltan = [r["codigo"] for r in rows if r["codigo"] not in seen]
    if faltan:
        raise SystemExit(f"La hoja no trae {len(faltan)} municipios del A-4: {faltan[:10]}")

    difs = [r for r in rows if "apendice_A4" in r]
    data["fuente"] = ("Aa, Av y zona: hoja de la empresa AjusteFHE_V02.xlsx (decisión del ingeniero); "
                      "Ae y Ad: NSR-10 Título A, Apéndice A-4 (págs. A-153 a A-174)")
    data["nota"] = (f"Aa, Av y zona de la hoja de la empresa. En {len(difs)} municipios difieren del "
                    "Apéndice A-4; el valor del A-4 queda en `apendice_A4` de cada fila.")
    data.pop("diferencias_tabla_A_2_3_2", None)
    data["codigos_corregidos_en_hoja"] = codigo_corregido
    # Mismo formato que extract_nsr10_municipios.py: una fila por municipio.
    head = json.dumps({k: v for k, v in data.items() if k != "municipios"}, ensure_ascii=False, indent=1)
    body = ",\n  ".join(json.dumps(r, ensure_ascii=False) for r in rows)
    text = head[:-2] + ',\n "municipios": [\n  ' + body + "\n ]\n}\n"
    json.loads(text)
    JSON.write_text(text, encoding="utf-8")
    print(f"{len(seen)} municipios; {len(difs)} difieren del A-4; códigos corregidos: {codigo_corregido}")


if __name__ == "__main__":
    main(sys.argv[1])
