'use client'

import type { SchemaField, TypeSchema } from '@/lib/api'
import { Button, Input, Select } from '@civilcode/ui'
import { useState } from 'react'
import { type JsonObject, coerce, fieldUnit, rootClass, unwrap } from './schema-utils'

/**
 * Demandas por combinación (convención del motor: P > 0 compresión), editables y pegables
 * desde Excel: copie un rango (con o sin fila de encabezados con los nombres de columna) y
 * péguelo en cualquier celda.
 */
export function DemandsTable({
  schema,
  initial,
  onChange,
}: {
  schema: TypeSchema
  initial?: JsonObject[] | null
  onChange: (rows: JsonObject[]) => void
}) {
  const cls = rootClass(schema)
  const cols: SchemaField[] = cls?.fields ?? []
  const [grid, setGrid] = useState<string[][]>(() =>
    initial?.length
      ? initial.map((r) => cols.map((c) => (r[c.name] == null ? '' : String(r[c.name]))))
      : [cols.map(() => '')],
  )

  function emit(next: string[][]) {
    setGrid(next)
    const rows: JsonObject[] = []
    for (const line of next) {
      if (line.every((c) => c.trim() === '')) continue
      const row: JsonObject = {}
      cols.forEach((c, j) => {
        const v = coerce(line[j] ?? '', c.type)
        if (v !== undefined) row[c.name] = v as JsonObject[string]
      })
      rows.push(row)
    }
    onChange(rows)
  }

  function setCell(i: number, j: number, v: string) {
    emit(grid.map((line, a) => (a === i ? line.map((c, b) => (b === j ? v : c)) : line)))
  }

  function onPaste(e: React.ClipboardEvent, i: number, j: number) {
    const text = e.clipboardData.getData('text/plain')
    if (!/[\t\n]/.test(text.trim())) return
    e.preventDefault()
    let lines = text
      .replace(/\r/g, '')
      .split('\n')
      .filter((l) => l.trim() !== '')
      .map((l) => l.split('\t'))
    // ¿Primera fila = encabezados? Mapea por nombre de columna.
    const head = lines[0]?.map((h) => h.trim().toLowerCase()) ?? []
    const byName = head.map((h) => cols.findIndex((c) => c.name.toLowerCase() === h))
    const next = grid.map((l) => [...l])
    if (byName.filter((x) => x >= 0).length >= 2) {
      lines = lines.slice(1)
      const start = grid.every((l) => l.every((c) => !c.trim())) ? 0 : next.length
      lines.forEach((cells, k) => {
        const row = next[start + k] ?? cols.map(() => '')
        cells.forEach((v, idx) => {
          const col = byName[idx]
          if (col !== undefined && col >= 0) row[col] = v.trim()
        })
        next[start + k] = row
      })
    } else {
      lines.forEach((cells, k) => {
        const row = next[i + k] ?? cols.map(() => '')
        cells.forEach((v, idx) => {
          if (j + idx < cols.length) row[j + idx] = v.trim()
        })
        next[i + k] = row
      })
    }
    emit(next)
  }

  if (!cols.length) return null

  return (
    <div className="space-y-2">
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[640px] text-sm">
          <thead className="border-line border-b bg-surface-2/60">
            <tr>
              <th className="w-8 px-2 py-2" />
              {cols.map((c) => (
                <th
                  key={c.name}
                  className="px-2 py-2 text-left font-mono font-semibold text-[10.5px] text-fg-muted uppercase tracking-wider"
                  title={c.required ? 'Obligatorio' : `Por defecto: ${String(c.default ?? '—')}`}
                >
                  {c.name}
                  {fieldUnit(c.name) && <span className="normal-case"> ({fieldUnit(c.name)})</span>}
                  {c.required && <span className="text-cc-danger-500"> *</span>}
                </th>
              ))}
              <th className="w-10" />
            </tr>
          </thead>
          <tbody>
            {grid.map((line, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: filas posicionales de la tabla
              <tr key={i} className="border-line border-b last:border-b-0">
                <td className="px-2 text-center font-mono text-[11px] text-fg-subtle">{i + 1}</td>
                {cols.map((c, j) => {
                  const { type } = unwrap(c.type)
                  const label = `${c.name} fila ${i + 1}`
                  if (type === 'boolean') {
                    return (
                      <td key={c.name} className="px-1 py-1">
                        <Select
                          selectSize="sm"
                          aria-label={label}
                          value={
                            /^(1|true|s[ií]|x)$/i.test(line[j] ?? '')
                              ? 'true'
                              : line[j]
                                ? 'false'
                                : ''
                          }
                          onChange={(e) => setCell(i, j, e.target.value)}
                        >
                          <option value="">—</option>
                          <option value="true">Sí</option>
                          <option value="false">No</option>
                        </Select>
                      </td>
                    )
                  }
                  return (
                    <td key={c.name} className="px-1 py-1">
                      <Input
                        inputSize="sm"
                        aria-label={label}
                        className={type === 'string' ? '' : 'font-mono'}
                        value={line[j] ?? ''}
                        placeholder={c.default != null ? String(c.default) : ''}
                        onChange={(e) => setCell(i, j, e.target.value)}
                        onPaste={(e) => onPaste(e, i, j)}
                      />
                    </td>
                  )
                })}
                <td className="px-1 text-center">
                  <Button
                    size="icon-sm"
                    variant="ghost"
                    aria-label={`Quitar fila ${i + 1}`}
                    onClick={() =>
                      emit(grid.length > 1 ? grid.filter((_, a) => a !== i) : [cols.map(() => '')])
                    }
                  >
                    ×
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-fg-muted text-xs">
          Pegue un rango de Excel en cualquier celda. Si la primera fila trae los nombres de columna
          (<span className="font-mono">combo, P, V2…</span>) se ubican por nombre.
        </p>
        <div className="flex gap-2">
          <Button size="xs" variant="ghost" onClick={() => emit([cols.map(() => '')])}>
            Limpiar
          </Button>
          <Button size="xs" variant="outline" onClick={() => emit([...grid, cols.map(() => '')])}>
            Agregar fila
          </Button>
        </div>
      </div>
    </div>
  )
}
