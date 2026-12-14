"""Extrae el Apéndice A-4 de NSR-10 (Aa, Av, Ae, Ad y zona de amenaza por municipio) a JSON.

Fuente: NSR-10 Título A (PDF oficial), Apéndice A-4 «Valores de Aa, Av, Ae y Ad y definición de
la zona de amenaza sísmica de los municipios colombianos», págs. A-153 a A-174.

El texto plano del PDF intercala columnas, así que se lee con coordenadas (PyMuPDF): cada fila
de la tabla es una línea con el nombre del municipio (x < 245), el código DIVIPOLA de 5 dígitos
(x ≈ 250), Aa, Av, la zona (Baja/Intermedia/Alta), Ae y Ad. Los encabezados «Departamento de …»
abren cada bloque.

Uso (en el host, requiere `pip install pymupdf`):
    python apps/api/scripts/extract_nsr10_municipios.py ruta/titulo-a.pdf \
        apps/api/src/civilcode_api/reference/nsr10_municipios.json

El script valida lo extraído (rangos, zona coherente con Av según A.2.3, códigos únicos y con
el prefijo del departamento) y falla si algo no cuadra.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pymupdf  # type: ignore[import-not-found]

APPENDIX_TITLE = "Apéndice A-4"
CODE_RE = re.compile(r"^\d{5}$")
VALUE_RE = re.compile(r"^0\.\d{2}$")
ZONES = {"Baja": "baja", "Intermedia": "intermedia", "Alta": "alta"}
HEADERS = {"Departamento", "Archipiélago", "Distrito"}
X_CODE = 245.0  # el nombre del municipio está a la izquierda de esta abscisa


def _lines(page: "pymupdf.Page") -> list[list[tuple[float, str]]]:
    """Agrupa las palabras de la página por renglón (tolerancia vertical de 3 pt)."""
    words = sorted(page.get_text("words"), key=lambda w: (w[1], w[0]))
    rows: list[tuple[float, list[tuple[float, str]]]] = []
    for x0, y0, _x1, _y1, text, *_ in words:
        if rows and abs(rows[-1][0] - y0) <= 3.0:
            rows[-1][1].append((x0, text))
        else:
            rows.append((y0, [(x0, text)]))
    return [sorted(r) for _, r in rows]


def extract(pdf_path: Path) -> list[dict]:
    doc = pymupdf.open(pdf_path)
    out: list[dict] = []
    departamento: str | None = None
    for page in doc:
        if APPENDIX_TITLE not in page.get_text():
            continue
        for line in _lines(page):
            texts = [t for _, t in line]
            if texts[0] in HEADERS and not any(CODE_RE.match(t) for t in texts):
                # «Departamento de Antioquia», «Archipiélago de San Andrés», «Distrito Capital»
                if texts[0] == "Departamento":
                    departamento = re.sub(r"^(de|del)\s+", "", " ".join(texts[1:]))
                    departamento = departamento[:1].upper() + departamento[1:]  # «la Guajira»
                else:
                    departamento = " ".join(texts)
                continue
            code_idx = next((i for i, (x, t) in enumerate(line) if CODE_RE.match(t) and x >= X_CODE - 10), None)
            if code_idx is None:
                continue
            name = " ".join(t for x, t in line[:code_idx] if x < X_CODE)
            rest = [t for _, t in line[code_idx + 1:]]
            if len(rest) != 5 or rest[2] not in ZONES:
                raise ValueError(f"Fila no reconocida en pág. {page.number + 1}: {texts}")
            aa, av, zona, ae, ad = rest
            for v in (aa, av, ae, ad):
                if not VALUE_RE.match(v):
                    raise ValueError(f"Valor no numérico en pág. {page.number + 1}: {texts}")
            if departamento is None or not name:
                raise ValueError(f"Fila sin departamento o sin nombre en pág. {page.number + 1}: {texts}")
            out.append({
                "departamento": departamento,
                "municipio": name,
                "codigo": line[code_idx][1],
                "Aa": float(aa),
                "Av": float(av),
                "Ae": float(ae),
                "Ad": float(ad),
                "zona": ZONES[zona],
            })
    return _dedupe(out)


def _dedupe(rows: list[dict]) -> list[dict]:
    """Bogotá (11001) aparece en Cundinamarca y en «Distrito Capital» con los mismos valores:
    se conserva la fila cuyo departamento comparte el prefijo DIVIPOLA del código."""
    prefixes: dict[str, dict[str, int]] = {}
    for r in rows:
        cnt = prefixes.setdefault(r["departamento"], {})
        cnt[r["codigo"][:2]] = cnt.get(r["codigo"][:2], 0) + 1
    main_prefix = {d: max(c, key=c.get) for d, c in prefixes.items()}
    seen: dict[str, dict] = {}
    for r in rows:
        prev = seen.get(r["codigo"])
        if prev is None:
            seen[r["codigo"]] = r
            continue
        keys = ("Aa", "Av", "Ae", "Ad", "zona")
        if any(prev[k] != r[k] for k in keys):
            raise ValueError(f"Código {r['codigo']} repetido con valores distintos: {prev} / {r}")
        if main_prefix[r["departamento"]] == r["codigo"][:2] != main_prefix[prev["departamento"]]:
            seen[r["codigo"]] = r
    return [r for r in rows if seen[r["codigo"]] is r]


def zona_por_aa_av(aa: float, av: float) -> str:
    """A.2.3: baja si Aa y Av ≤ 0.10; alta si Aa o Av > 0.20; intermedia en otro caso."""
    if aa > 0.20 + 1e-9 or av > 0.20 + 1e-9:
        return "alta"
    if aa <= 0.10 + 1e-9 and av <= 0.10 + 1e-9:
        return "baja"
    return "intermedia"


def validate(rows: list[dict]) -> list[str]:
    errors: list[str] = []
    codes = [r["codigo"] for r in rows]
    if len(set(codes)) != len(codes):
        dup = sorted({c for c in codes if codes.count(c) > 1})
        errors.append(f"códigos repetidos: {dup}")
    if not 1080 <= len(rows) <= 1130:
        errors.append(f"número de municipios fuera de lo esperado: {len(rows)}")
    by_dept: dict[str, set[str]] = {}
    for r in rows:
        by_dept.setdefault(r["departamento"], set()).add(r["codigo"][:2])
        for k in ("Aa", "Av"):
            if not 0.05 <= r[k] <= 0.50:
                errors.append(f"{r['municipio']}: {k}={r[k]} fuera de [0.05, 0.50]")
        for k in ("Ae", "Ad"):
            if not 0.01 <= r[k] <= 0.40:
                errors.append(f"{r['municipio']}: {k}={r[k]} fuera de [0.01, 0.40]")
        if r["Ad"] > r["Ae"] + 1e-9:
            errors.append(f"{r['municipio']}: Ad > Ae")
        if zona_por_aa_av(r["Aa"], r["Av"]) != r["zona"]:
            errors.append(f"{r['municipio']} ({r['codigo']}): zona '{r['zona']}' no coincide con Aa/Av")
    for dept, prefixes in by_dept.items():
        if len(prefixes) != 1:
            errors.append(f"departamento {dept} con varios prefijos DIVIPOLA: {sorted(prefixes)}")
    return errors


# Tabla A.2.3-2 (capitales) → código DIVIPOLA de la capital, para contrastar con el Apéndice A-4.
CAPITALES = {
    "Arauca": "81001", "Armenia": "63001", "Barranquilla": "08001", "Bogotá D. C.": "11001",
    "Bucaramanga": "68001", "Cali": "76001", "Cartagena": "13001", "Cúcuta": "54001",
    "Florencia": "18001", "Ibagué": "73001", "Leticia": "91001", "Manizales": "17001",
    "Medellín": "05001", "Mitú": "97001", "Mocoa": "86001", "Montería": "23001", "Neiva": "41001",
    "Pasto": "52001", "Pereira": "66001", "Popayán": "19001", "Puerto Carreño": "99001",
    "Puerto Inírida": "94001", "Quibdó": "27001", "Riohacha": "44001", "San Andrés, Isla": "88001",
    "Santa Marta": "47001", "San José del Guaviare": "95001", "Sincelejo": "70001", "Tunja": "15001",
    "Valledupar": "20001", "Villavicencio": "50001", "Yopal": "85001",
}


def extract_capitales(pdf_path: Path) -> dict[str, dict]:
    """Tabla A.2.3-2 (Aa, Av y zona de las capitales), por código DIVIPOLA."""
    doc = pymupdf.open(pdf_path)
    out: dict[str, dict] = {}
    for page in doc:
        if "Tabla A.2.3-2" not in page.get_text() or "ciudades capitales" not in page.get_text():
            continue
        for line in _lines(page):
            t = [x for _, x in line]
            if len(t) >= 4 and t[-1] in ZONES and VALUE_RE.match(t[-2]) and VALUE_RE.match(t[-3]):
                name = " ".join(t[:-3])
                if name in CAPITALES:
                    out[CAPITALES[name]] = {"ciudad": name, "Aa": float(t[-3]), "Av": float(t[-2]),
                                            "zona": ZONES[t[-1]]}
    return out


def compare_capitales(rows: list[dict], caps: dict[str, dict]) -> list[dict]:
    """Diferencias entre la Tabla A.2.3-2 y el Apéndice A-4 (la norma trae ambas)."""
    by_code = {r["codigo"]: r for r in rows}
    diffs = []
    for code, c in sorted(caps.items()):
        r = by_code[code]
        if (r["Aa"], r["Av"], r["zona"]) != (c["Aa"], c["Av"], c["zona"]):
            diffs.append({"codigo": code, "municipio": r["municipio"],
                          "apendice_A4": {"Aa": r["Aa"], "Av": r["Av"], "zona": r["zona"]},
                          "tabla_A_2_3_2": {"Aa": c["Aa"], "Av": c["Av"], "zona": c["zona"]}})
    return diffs


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    rows = extract(Path(argv[1]))
    errors = validate(rows)
    caps = extract_capitales(Path(argv[1]))
    if len(caps) != len(CAPITALES):
        errors.append(f"Tabla A.2.3-2: {len(caps)} capitales leídas de {len(CAPITALES)}")
    diffs = compare_capitales(rows, caps)
    for d in diffs:
        print(f"AVISO: {d['municipio']} ({d['codigo']}) A-4 {d['apendice_A4']} ≠ A.2.3-2 {d['tabla_A_2_3_2']}")
    for e in errors:
        print("ERROR:", e, file=sys.stderr)
    payload = {
        "fuente": "NSR-10 Título A, Apéndice A-4 (págs. A-153 a A-174)",
        "descripcion": "Valores de Aa, Av, Ae y Ad y zona de amenaza sísmica de los municipios colombianos",
        "n_municipios": len(rows),
        "nota": "Valores del Apéndice A-4. La Tabla A.2.3-2 (capitales) difiere en algunas ciudades; "
                "se listan en `diferencias_tabla_A_2_3_2` para que el ingeniero decida.",
        "diferencias_tabla_A_2_3_2": diffs,
        "municipios": rows,
    }
    Path(argv[2]).parent.mkdir(parents=True, exist_ok=True)
    # una fila por municipio (diffs legibles en git)
    head = json.dumps({k: v for k, v in payload.items() if k != "municipios"}, ensure_ascii=False, indent=1)
    body = ",\n  ".join(json.dumps(r, ensure_ascii=False) for r in rows)
    text = head[:-2] + ',\n "municipios": [\n  ' + body + "\n ]\n}\n"
    json.loads(text)
    Path(argv[2]).write_text(text, encoding="utf-8")
    print(f"{len(rows)} municipios en {len({r['departamento'] for r in rows})} departamentos → {argv[2]}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
