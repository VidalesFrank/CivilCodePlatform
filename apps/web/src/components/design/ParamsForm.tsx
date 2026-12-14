'use client'

import type { DesignTypeSummary } from '@/lib/api'
import { Badge, FormField, Input, Select, cn } from '@civilcode/ui'
import { useState } from 'react'
import { JsonField } from './SchemaForm'
import { fieldUnit } from './schema-utils'

/**
 * Parámetros del adapter de modelo (`params` de POST /element-designs), deducidos de
 * `params` (params_doc) y de los `params` de cada requisito del tipo.
 */

type Kind = 'number' | 'combo' | 'combos' | 'bool' | 'enum' | 'json' | 'text'

interface ParamSpec {
  name: string
  doc: string
  kind: Kind
  options?: string[]
}

const COMBO_LISTS = new Set(['combos', 'seismic_combos', 'service_combos', 'factored_combos'])
const JSON_PARAMS = new Set(['soil', 'constraints', 'slenderness', 'input_overrides'])
const ENUMS: Record<string, string[]> = {
  transverse_type: ['ties', 'spiral'],
  eb_method: ['displacement', 'stress', 'both'],
}
const NUMERIC = /(_m|_MPa|_kN_m|_kPa|_deg)$|^Aa$/

function kindOf(name: string): Kind {
  if (COMBO_LISTS.has(name)) return 'combos'
  if (name === 'gravity_combo') return 'combo'
  if (name === 'lateral_system') return 'bool'
  if (ENUMS[name]) return 'enum'
  if (JSON_PARAMS.has(name)) return 'json'
  if (NUMERIC.test(name)) return 'number'
  return 'text'
}

export function paramSpecs(t: DesignTypeSummary): ParamSpec[] {
  const out = new Map<string, ParamSpec>()
  for (const [key, doc] of Object.entries(t.params)) {
    if (key.trim().startsWith('(')) continue // "(body) demands": va en el cuerpo, no en params
    for (const raw of key.split('/')) {
      const name = raw.trim()
      if (!name || out.has(name)) continue
      out.set(name, { name, doc, kind: kindOf(name), options: ENUMS[name] })
    }
  }
  for (const r of t.requirements)
    for (const p of r.params)
      if (!out.has(p)) out.set(p, { name: p, doc: r.label, kind: kindOf(p), options: ENUMS[p] })
  // Orden: combinaciones y datos del ingeniero primero, JSON avanzado al final.
  const order: Kind[] = ['combo', 'number', 'enum', 'bool', 'text', 'combos', 'json']
  return [...out.values()].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind))
}

export function ParamsForm({
  type,
  value,
  onChange,
  comboNames,
  inherited,
}: {
  type: DesignTypeSummary
  value: Record<string, unknown>
  onChange: (v: Record<string, unknown>) => void
  comboNames: string[]
  /** params.* heredados (de la última evaluación / diseño) para marcarlos. */
  inherited?: Set<string>
}) {
  const specs = paramSpecs(type)
  const put = (name: string, v: unknown) => {
    const next = { ...value }
    if (v === undefined || v === '' || (Array.isArray(v) && v.length === 0)) delete next[name]
    else next[name] = v
    onChange(next)
  }
  const simple = specs.filter((s) => s.kind !== 'combos' && s.kind !== 'json')
  const lists = specs.filter((s) => s.kind === 'combos')
  const json = specs.filter((s) => s.kind === 'json')

  return (
    <div className="space-y-5">
      {simple.length > 0 && (
        <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
          {simple.map((s) => (
            <SimpleParam
              key={s.name}
              spec={s}
              value={value[s.name]}
              onChange={(v) => put(s.name, v)}
              comboNames={comboNames}
              inherited={inherited?.has(s.name)}
            />
          ))}
        </div>
      )}
      {lists.map((s) => (
        <ComboPicker
          key={s.name}
          spec={s}
          value={Array.isArray(value[s.name]) ? (value[s.name] as string[]) : []}
          comboNames={comboNames}
          onChange={(v) => put(s.name, v)}
        />
      ))}
      {json.length > 0 && (
        <details className="rounded-lg border border-line px-4 py-3">
          <summary className="cursor-pointer select-none font-semibold text-fg text-sm">
            Parámetros avanzados (JSON)
          </summary>
          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            {json.map((s) => (
              <JsonField
                key={s.name}
                id={`p-${s.name}`}
                label={<span className="font-mono">{s.name}</span>}
                hint={s.doc}
                value={value[s.name]}
                onChange={(v) => put(s.name, v)}
              />
            ))}
          </div>
        </details>
      )}
    </div>
  )
}

function SimpleParam({
  spec,
  value,
  onChange,
  comboNames,
  inherited,
}: {
  spec: ParamSpec
  value: unknown
  onChange: (v: unknown) => void
  comboNames: string[]
  inherited?: boolean
}) {
  const [text, setText] = useState(value == null ? '' : String(value))
  const unit = fieldUnit(spec.name)
  const label = (
    <span className="font-mono text-[12.5px]">
      {spec.name}
      {unit && <span className="font-sans font-normal text-fg-muted"> ({unit})</span>}
    </span>
  )
  const aside = inherited ? <Badge variant="info">heredado</Badge> : undefined
  const id = `p-${spec.name}`

  if (spec.kind === 'combo') {
    return (
      <FormField id={id} label={label} hint={spec.doc} labelAside={aside}>
        {comboNames.length ? (
          <Select
            value={String(value ?? '')}
            onChange={(e) => onChange(e.target.value || undefined)}
          >
            <option value="">— Sin indicar —</option>
            {comboNames.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        ) : (
          <Input value={String(value ?? '')} onChange={(e) => onChange(e.target.value)} />
        )}
      </FormField>
    )
  }
  if (spec.kind === 'bool') {
    return (
      <FormField id={id} label={label} hint={spec.doc} labelAside={aside}>
        <Select
          value={value == null ? '' : value ? 'true' : 'false'}
          onChange={(e) => onChange(e.target.value === '' ? undefined : e.target.value === 'true')}
        >
          <option value="">Por defecto</option>
          <option value="true">Sí</option>
          <option value="false">No</option>
        </Select>
      </FormField>
    )
  }
  if (spec.kind === 'enum') {
    return (
      <FormField id={id} label={label} hint={spec.doc} labelAside={aside}>
        <Select value={String(value ?? '')} onChange={(e) => onChange(e.target.value || undefined)}>
          <option value="">Por defecto</option>
          {spec.options?.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </Select>
      </FormField>
    )
  }
  return (
    <FormField id={id} label={label} hint={spec.doc} labelAside={aside}>
      <Input
        inputMode={spec.kind === 'number' ? 'decimal' : undefined}
        className={cn(spec.kind === 'number' && 'font-mono')}
        value={text}
        placeholder={inherited ? 'heredado del proyecto' : '—'}
        onChange={(e) => {
          setText(e.target.value)
          if (spec.kind === 'number') {
            const n = Number(e.target.value.replace(',', '.'))
            onChange(e.target.value.trim() === '' || !Number.isFinite(n) ? undefined : n)
          } else onChange(e.target.value || undefined)
        }}
      />
    </FormField>
  )
}

function ComboPicker({
  spec,
  value,
  comboNames,
  onChange,
}: {
  spec: ParamSpec
  value: string[]
  comboNames: string[]
  onChange: (v: string[]) => void
}) {
  const [text, setText] = useState(value.join(', '))
  return (
    <fieldset className="rounded-lg border border-line px-4 pt-2 pb-3">
      <legend className="px-1.5 font-mono text-[12.5px] font-semibold text-fg">{spec.name}</legend>
      <p className="mb-2 text-fg-muted text-xs">
        {spec.doc}. Sin selección = automático (clasificación del .e2k).
      </p>
      {comboNames.length ? (
        <div className="flex flex-wrap gap-1.5">
          {comboNames.map((c) => {
            const on = value.includes(c)
            return (
              <button
                key={c}
                type="button"
                aria-pressed={on}
                onClick={() => onChange(on ? value.filter((x) => x !== c) : [...value, c])}
                className={cn(
                  'rounded-md border px-2 py-0.5 font-mono text-[11.5px] transition-colors',
                  on
                    ? 'border-cc-cyan-500/60 bg-cc-cyan-500/12 text-fg'
                    : 'border-line bg-surface text-fg-muted hover:border-line-strong hover:text-fg',
                )}
              >
                {c}
              </button>
            )
          })}
        </div>
      ) : (
        <Input
          aria-label={spec.name}
          className="font-mono"
          placeholder="Nombres separados por coma"
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            onChange(
              e.target.value
                .split(',')
                .map((x) => x.trim())
                .filter(Boolean),
            )
          }}
        />
      )}
    </fieldset>
  )
}
