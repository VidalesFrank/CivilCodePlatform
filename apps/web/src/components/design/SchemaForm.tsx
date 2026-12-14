'use client'

import type { SchemaClass, SchemaField, SchemaType, TypeSchema } from '@/lib/api'
import { Button, FormField, Input, Select, Textarea, cn } from '@civilcode/ui'
import { useEffect, useRef, useState } from 'react'
import { InheritedBadge } from './SourceBadge'
import {
  type JsonObject,
  coerce,
  fieldLabel,
  fieldUnit,
  getIn,
  isObj,
  isScalar,
  refName,
  rootClass,
  setIn,
  typeText,
  unwrap,
} from './schema-utils'

/**
 * Formulario genérico a partir del esquema de una clase de entrada del motor
 * (`input_schema` / `reinforcement_schema` de GET /design-types/{type}).
 * Solo guarda lo que el ingeniero digita: los valores por defecto se ven como placeholder.
 */

type Path = (string | number)[]

export interface SchemaFormProps {
  schema: TypeSchema
  value: JsonObject
  onChange: (v: JsonObject) => void
  /** Rutas heredadas de los datos base («materials.fc_MPa»), de settings_snapshot.origen. */
  inherited?: Record<string, string>
  idPrefix?: string
}

export function SchemaForm({
  schema,
  value,
  onChange,
  inherited,
  idPrefix = 'f',
}: SchemaFormProps) {
  const cls = rootClass(schema)
  if (!cls) return <p className="text-fg-muted text-sm">Esquema no soportado.</p>
  return (
    <ClassFields
      cls={cls}
      defs={schema.definitions}
      path={[]}
      root={value}
      onRoot={onChange}
      inherited={inherited ?? {}}
      idPrefix={idPrefix}
    />
  )
}

/** Valor inicial: objetos obligatorios creados y opcionales-anulables obligatorios en null. */
export function seedValue(schema: TypeSchema): JsonObject {
  const seed = (cls: SchemaClass | undefined, depth: number): JsonObject => {
    const out: JsonObject = {}
    if (!cls || depth > 4) return out
    for (const f of cls.fields) {
      if (!f.required) continue
      const { type, nullable } = unwrap(f.type)
      const ref = refName(type)
      if (nullable) out[f.name] = null
      else if (ref) out[f.name] = seed(schema.definitions[ref], depth + 1)
    }
    return out
  }
  return seed(rootClass(schema) ?? undefined, 0)
}

interface Ctx {
  defs: Record<string, SchemaClass>
  root: JsonObject
  onRoot: (v: JsonObject) => void
  inherited: Record<string, string>
  idPrefix: string
}

function ClassFields({
  cls,
  path,
  defaults,
  ...ctx
}: Ctx & { cls: SchemaClass; path: Path; defaults?: unknown }) {
  const scalars: SchemaField[] = []
  const nested: SchemaField[] = []
  for (const f of cls.fields) {
    const { type } = unwrap(f.type)
    const simple =
      isScalar(type) ||
      (typeof type === 'object' && 'enum' in type) ||
      (typeof type === 'object' && 'array' in type && isScalar(type.array)) ||
      (typeof type === 'object' && 'tuple' in type)
    ;(simple ? scalars : nested).push(f)
  }
  return (
    <div className="space-y-4">
      {cls.doc && path.length === 0 && <p className="text-fg-muted text-xs">{cls.doc}</p>}
      {scalars.length > 0 && (
        <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
          {scalars.map((f) => (
            <ScalarField
              key={f.name}
              field={f}
              path={[...path, f.name]}
              fallback={isObj(defaults) ? defaults[f.name] : undefined}
              {...ctx}
            />
          ))}
        </div>
      )}
      {nested.map((f) => (
        <NestedField
          key={f.name}
          field={f}
          path={[...path, f.name]}
          fallback={isObj(defaults) ? defaults[f.name] : undefined}
          {...ctx}
        />
      ))}
    </div>
  )
}

function idOf(ctx: Ctx, path: Path) {
  return `${ctx.idPrefix}-${path.join('-')}`
}

function inheritedBadge(ctx: Ctx, path: Path) {
  const key = path.join('.')
  const origen = ctx.inherited[key]
  return origen ? <InheritedBadge origen={origen} /> : null
}

function placeholderOf(field: SchemaField, fallback: unknown): string {
  const d = fallback !== undefined ? fallback : field.default
  if (d === undefined || d === null) return field.required ? 'obligatorio' : '—'
  if (Array.isArray(d)) return d.join(', ')
  if (typeof d === 'boolean') return d ? 'Sí' : 'No'
  return String(d)
}

function labelOf(field: SchemaField) {
  const unit = fieldUnit(field.name)
  return (
    <span title={`${field.name}: ${typeText(field.type)}`}>
      {fieldLabel(field.name)}
      {unit && <span className="font-normal text-fg-muted"> ({unit})</span>}
    </span>
  )
}

function ScalarField({
  field,
  path,
  fallback,
  ...ctx
}: Ctx & { field: SchemaField; path: Path; fallback?: unknown }) {
  const { type, nullable } = unwrap(field.type)
  const current = getIn(ctx.root, path)
  const id = idOf(ctx, path)
  const put = (v: unknown) => ctx.onRoot(setIn(ctx.root, path, v))
  const common = {
    id,
    label: labelOf(field),
    required: field.required && !nullable,
    labelAside: inheritedBadge(ctx, path),
    hint: <span className="font-mono text-[10.5px]">{field.name}</span>,
  }

  if (typeof type === 'object' && 'enum' in type) {
    const d = fallback !== undefined ? fallback : field.default
    return (
      <FormField {...common}>
        <Select
          value={current == null ? '' : String(current)}
          onChange={(e) => {
            const raw = e.target.value
            if (raw === '') return put(undefined)
            const opt = type.enum.find((o) => String(o) === raw)
            put(opt)
          }}
        >
          <option value="">{d != null ? `Por defecto (${String(d)})` : '—'}</option>
          {type.enum.map((o) => (
            <option key={String(o)} value={String(o)}>
              {String(o)}
            </option>
          ))}
        </Select>
      </FormField>
    )
  }

  if (type === 'boolean') {
    const d = fallback !== undefined ? fallback : field.default
    return (
      <FormField {...common}>
        <Select
          value={current == null ? '' : current ? 'true' : 'false'}
          onChange={(e) => put(e.target.value === '' ? undefined : e.target.value === 'true')}
        >
          <option value="">{d != null ? `Por defecto (${d ? 'Sí' : 'No'})` : '—'}</option>
          <option value="true">Sí</option>
          <option value="false">No</option>
        </Select>
      </FormField>
    )
  }

  if (typeof type === 'object' && ('array' in type || 'tuple' in type)) {
    const itemType = 'array' in type ? type.array : (type.tuple[0] ?? 'string')
    return (
      <FormField {...common} hint={`${field.name} · separados por coma`}>
        <ListText
          value={Array.isArray(current) ? current : undefined}
          placeholder={placeholderOf(field, fallback)}
          onChange={(raw) => {
            if (!raw.trim()) return put(undefined)
            const items = raw
              .split(/[,;]+/)
              .map((x) => coerce(x, itemType))
              .filter((x) => x !== undefined)
            put(items)
          }}
        />
      </FormField>
    )
  }

  // number / integer / string
  const numeric = type === 'number' || type === 'integer'
  return (
    <FormField {...common}>
      <ScalarText
        numeric={numeric}
        value={current}
        placeholder={placeholderOf(field, fallback)}
        onChange={(raw) => put(raw.trim() === '' ? undefined : coerce(raw, type))}
      />
    </FormField>
  )
}

/** Input de texto que conserva lo digitado ("0," "1e") mientras el valor numérico se actualiza. */
function ScalarText({
  numeric,
  value,
  placeholder,
  onChange,
  ...rest
}: {
  numeric: boolean
  value: unknown
  placeholder: string
  onChange: (raw: string) => void
  id?: string
  'aria-label'?: string
  className?: string
}) {
  const shown = value == null ? '' : String(value)
  const [text, setText] = useState(shown)
  const last = useRef(shown)
  useEffect(() => {
    if (shown !== last.current) {
      last.current = shown
      setText(shown)
    }
  }, [shown])
  return (
    <Input
      {...rest}
      inputMode={numeric ? 'decimal' : undefined}
      className={cn(numeric && 'font-mono', rest.className)}
      value={text}
      placeholder={placeholder}
      onChange={(e) => {
        // Lo que llegará de vuelta como `value`: si coincide no se reescribe el texto.
        last.current = String(coerce(e.target.value, numeric ? 'number' : 'string') ?? '')
        setText(e.target.value)
        onChange(e.target.value)
      }}
    />
  )
}

function ListText({
  value,
  placeholder,
  onChange,
  id,
}: {
  value: unknown[] | undefined
  placeholder: string
  onChange: (raw: string) => void
  id?: string
}) {
  const [text, setText] = useState(value?.join(', ') ?? '')
  return (
    <Input
      id={id}
      className="font-mono"
      value={text}
      placeholder={placeholder}
      onChange={(e) => {
        setText(e.target.value)
        onChange(e.target.value)
      }}
    />
  )
}

function NestedField({
  field,
  path,
  fallback,
  ...ctx
}: Ctx & { field: SchemaField; path: Path; fallback?: unknown }) {
  const { type, nullable } = unwrap(field.type)
  const current = getIn(ctx.root, path)
  const put = (v: unknown) => ctx.onRoot(setIn(ctx.root, path, v))
  const ref = refName(type)

  if (ref && ctx.defs[ref]) {
    const cls = ctx.defs[ref]
    const optional = nullable || (!field.required && field.default === null)
    const present = isObj(current) || (!optional && current !== null)
    const defaults = fallback !== undefined ? fallback : field.default
    return (
      <fieldset className="rounded-lg border border-line px-4 pt-2 pb-4">
        <legend className="flex items-center gap-2 px-1.5">
          {optional ? (
            <label className="flex cursor-pointer items-center gap-2 font-semibold text-fg text-sm">
              <input
                type="checkbox"
                className="size-4 accent-cc-cyan-600"
                checked={isObj(current)}
                onChange={(e) => put(e.target.checked ? {} : field.required ? null : undefined)}
              />
              {labelOf(field)}
            </label>
          ) : (
            <span className="font-semibold text-fg text-sm">{labelOf(field)}</span>
          )}
          {inheritedBadge(ctx, path)}
        </legend>
        {cls.doc && <p className="mb-3 text-fg-muted text-xs">{cls.doc}</p>}
        {present ? (
          <ClassFields cls={cls} path={path} defaults={defaults} {...ctx} />
        ) : (
          <p className="text-fg-muted text-xs">
            {field.required
              ? 'No aplica (se envía vacío). Márquelo para digitarlo.'
              : 'Opcional. Márquelo para incluirlo.'}
          </p>
        )}
      </fieldset>
    )
  }

  if (typeof type === 'object' && 'array' in type) {
    const itemRef = refName(type.array)
    const itemCls = itemRef ? ctx.defs[itemRef] : undefined
    if (itemCls) {
      const rows = Array.isArray(current) ? (current as JsonObject[]) : []
      return (
        <fieldset className="rounded-lg border border-line px-4 pt-2 pb-4">
          <legend className="flex items-center gap-2 px-1.5 font-semibold text-fg text-sm">
            {labelOf(field)}
            <span className="font-normal text-fg-muted text-xs">({rows.length})</span>
            {inheritedBadge(ctx, path)}
          </legend>
          {itemCls.doc && <p className="mb-3 text-fg-muted text-xs">{itemCls.doc}</p>}
          <div className="space-y-3">
            {rows.map((_, i) => (
              <div
                // biome-ignore lint/suspicious/noArrayIndexKey: filas posicionales
                key={i}
                className="rounded-lg border border-line border-dashed p-3"
              >
                <div className="mb-2 flex items-center justify-between">
                  <span className="cc-label-mono text-[10px]">
                    {fieldLabel(itemRef ?? '')} {i + 1}
                  </span>
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => {
                      const next = rows.filter((__, j) => j !== i)
                      put(next.length ? next : nullable ? null : [])
                    }}
                  >
                    Quitar
                  </Button>
                </div>
                <ClassFields cls={itemCls} path={[...path, i]} {...ctx} />
              </div>
            ))}
          </div>
          <Button size="xs" variant="outline" className="mt-3" onClick={() => put([...rows, {}])}>
            Agregar {fieldLabel(itemRef ?? 'elemento').toLowerCase()}
          </Button>
        </fieldset>
      )
    }
  }

  // map / anyOf / any / object → JSON
  return (
    <JsonField
      id={idOf(ctx, path)}
      label={labelOf(field)}
      hint={`${field.name}: ${typeText(field.type)} · JSON`}
      value={current}
      placeholder={field.default !== undefined ? JSON.stringify(field.default) : ''}
      onChange={put}
      aside={inheritedBadge(ctx, path)}
    />
  )
}

export function JsonField({
  id,
  label,
  hint,
  value,
  placeholder,
  onChange,
  aside,
  rows = 3,
}: {
  id: string
  label: React.ReactNode
  hint?: React.ReactNode
  value: unknown
  placeholder?: string
  onChange: (v: unknown) => void
  aside?: React.ReactNode
  rows?: number
}) {
  const [text, setText] = useState(value === undefined ? '' : JSON.stringify(value, null, 2))
  const [err, setErr] = useState<string | null>(null)
  return (
    <FormField id={id} label={label} hint={hint} error={err} labelAside={aside}>
      <Textarea
        rows={rows}
        className="font-mono text-xs"
        value={text}
        placeholder={placeholder}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => {
          if (!text.trim()) {
            setErr(null)
            onChange(undefined)
            return
          }
          try {
            onChange(JSON.parse(text))
            setErr(null)
          } catch {
            setErr('JSON inválido')
          }
        }}
      />
    </FormField>
  )
}

export type { SchemaType }
