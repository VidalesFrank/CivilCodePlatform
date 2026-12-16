'use client'

import {
  type DesignSettingsInput,
  type DesignSettingsPublic,
  type Familia,
  type Fuente,
  type Municipio,
  type SeismicReference,
  type ValorResuelto,
  apiErrorMessage,
  reference as referenceApi,
  designSettings as settingsApi,
} from '@/lib/api'
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  FormField,
  Input,
  Select,
  Skeleton,
  useToast,
} from '@civilcode/ui'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { SourceBadge } from './SourceBadge'
import { StructuralSystemSelector } from './StructuralSystemSelector'

/**
 * Datos base de diseño del proyecto (flujo §2): sismo, materiales, suelo y criterios de empresa.
 * Lo que el ingeniero no digita lo resuelve el API (municipio → Apéndice A-4, tablas NSR-10,
 * valores por defecto) y cada campo muestra de dónde sale.
 */

const EMPTY: DesignSettingsInput = { sismo: {}, materiales: {}, suelo: {}, empresa: {} }

const FAMILIAS: { id: Familia; label: string }[] = [
  { id: 'cimentacion', label: 'Cimentación' },
  { id: 'columnas', label: 'Columnas' },
  { id: 'vigas', label: 'Vigas' },
  { id: 'muros', label: 'Muros' },
  { id: 'losas', label: 'Losas y nervios' },
]

type Group = 'sismo' | 'materiales' | 'suelo' | 'empresa'

interface NumField {
  key: string
  label: string
  unit?: string
  hint?: string
  step?: string
}

export interface DesignSettingsFormProps {
  projectId: string
  /** Se llama tras guardar con éxito. */
  onSaved?: (s: DesignSettingsPublic) => void
  /** Texto del botón de guardar. */
  submitLabel?: string
  /** Acciones extra junto al botón de guardar (p. ej. «Omitir» en el asistente). */
  extraActions?: React.ReactNode
}

export function DesignSettingsForm({
  projectId,
  onSaved,
  submitLabel = 'Guardar datos base',
  extraActions,
}: DesignSettingsFormProps) {
  const { toast } = useToast()
  const [server, setServer] = useState<DesignSettingsPublic | null>(null)
  const [draft, setDraft] = useState<DesignSettingsInput>(EMPTY)
  const [dirty, setDirty] = useState(false)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [preview, setPreview] = useState<SeismicReference | null>(null)
  const [municipio, setMunicipio] = useState<Municipio | null>(null)

  useEffect(() => {
    settingsApi
      .get(projectId)
      .then((s) => {
        setServer(s)
        setDraft(s.entrada)
        setMunicipio(s.municipio)
      })
      .catch((e) => setError(apiErrorMessage(e)))
      .finally(() => setLoading(false))
  }, [projectId])

  // Vista previa sísmica (sin guardar): municipio + perfil + grupo de uso.
  const codigo = draft.sismo.municipio_codigo ?? null
  const perfil = draft.sismo.perfil_suelo ?? null
  const grupo = draft.sismo.grupo_uso ?? null
  useEffect(() => {
    if (!codigo) {
      setPreview(null)
      return
    }
    let alive = true
    referenceApi
      .seismic(codigo, perfil, grupo)
      .then((r) => alive && setPreview(r))
      .catch(() => alive && setPreview(null))
    return () => {
      alive = false
    }
  }, [codigo, perfil, grupo])

  const set = useCallback(<G extends Group>(group: G, key: string, value: unknown) => {
    setDraft((d) => ({ ...d, [group]: { ...d[group], [key]: value } }))
    setDirty(true)
  }, [])

  const setFamily = useCallback(
    (key: 'fc_MPa' | 'recubrimiento_mm', fam: Familia, value: number | null) => {
      setDraft((d) => ({
        ...d,
        materiales: {
          ...d.materiales,
          [key]: { ...(d.materiales[key] ?? {}), [fam]: value },
        },
      }))
      setDirty(true)
    },
    [],
  )

  /** Valor resuelto a mostrar: el del servidor, o la vista previa sísmica si hay cambios. */
  const resolved = useCallback(
    (group: Group, key: string, fam?: Familia): ValorResuelto | undefined => {
      const g = server?.resuelto?.[group]
      const raw = g?.[key]
      if (fam) {
        const famMap = raw as Record<string, ValorResuelto> | undefined
        return famMap?.[fam]
      }
      return raw as ValorResuelto | undefined
    },
    [server],
  )

  const previewOf = useMemo(() => {
    const out: Record<string, ValorResuelto> = {}
    if (!preview) return out
    const m = preview.municipio
    for (const k of ['Aa', 'Av', 'Ae', 'Ad', 'zona'] as const)
      out[k] = { valor: m[k], fuente: 'municipio' }
    if (preview.Fa != null) out.Fa = { valor: preview.Fa, fuente: 'tabla', nota: 'Tabla A.2.4-3' }
    if (preview.Fv != null) out.Fv = { valor: preview.Fv, fuente: 'tabla', nota: 'Tabla A.2.4-4' }
    if (preview.I != null) out.I = { valor: preview.I, fuente: 'tabla', nota: 'Tabla A.2.5-1' }
    out.disipacion = {
      valor: preview.disipacion_sugerida,
      fuente: 'por defecto',
      nota: `Mínima usual en zona ${m.zona} (A.3.1.3); confirme según el sistema estructural`,
    }
    return out
  }, [preview])

  function sismoResolved(key: string): ValorResuelto | undefined {
    const own = draft.sismo[key as keyof typeof draft.sismo]
    if (own != null && own !== '') return { valor: own, fuente: 'usuario' }
    if (dirty && previewOf[key]) return previewOf[key]
    return resolved('sismo', key)
  }

  async function save() {
    setSaving(true)
    setError(null)
    try {
      const s = await settingsApi.put(projectId, clean(draft))
      setServer(s)
      setDraft(s.entrada)
      setMunicipio(s.municipio)
      setDirty(false)
      toast({ title: 'Datos base guardados', variant: 'success' })
      onSaved?.(s)
    } catch (e) {
      setError(apiErrorMessage(e))
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    )
  }

  const advertencias = server?.advertencias ?? []

  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault()
        void save()
      }}
    >
      <Alert variant="info" title="Se heredan en todos los módulos">
        Lo que deje en blanco se completa al guardar: el municipio da Aa, Av, Ae, Ad y la zona
        (Apéndice A-4); el perfil de suelo da Fa y Fv; el grupo de uso da I. Cada dato muestra su
        fuente y puede sobrescribirse en un módulo o un elemento.
      </Alert>

      {advertencias.length > 0 && (
        <Alert variant="warning" title="Advertencias de los datos base">
          <ul className="list-disc space-y-0.5 pl-4">
            {advertencias.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </Alert>
      )}

      {/* ── Sismo ─────────────────────────────────────────────── */}
      <Section
        title="Amenaza sísmica, suelo y uso"
        description="NSR-10 A.2 y A.3. Empiece por el municipio."
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div className="sm:col-span-2 lg:col-span-3">
            <MunicipioField
              value={municipio}
              onChange={(m) => {
                setMunicipio(m)
                set('sismo', 'municipio_codigo', m?.codigo ?? null)
              }}
            />
          </div>
          {(
            [
              { key: 'Aa', label: 'Aa', hint: 'Aceleración pico efectiva (A.2.2)' },
              { key: 'Av', label: 'Av', hint: 'Velocidad pico efectiva (A.2.2)' },
              { key: 'Ae', label: 'Ae', hint: 'Seguridad limitada (A.10.3)' },
              { key: 'Ad', label: 'Ad', hint: 'Umbral de daño (A.12.2)' },
            ] as NumField[]
          ).map((f) => (
            <NumberSetting
              key={f.key}
              id={`s-${f.key}`}
              field={f}
              value={draft.sismo[f.key as 'Aa']}
              resolved={sismoResolved(f.key)}
              onChange={(v) => set('sismo', f.key, v)}
            />
          ))}
          <SelectSetting
            id="s-zona"
            label="Zona de amenaza"
            hint="A.2.3"
            value={draft.sismo.zona ?? ''}
            resolved={sismoResolved('zona')}
            options={[
              ['baja', 'Baja'],
              ['intermedia', 'Intermedia'],
              ['alta', 'Alta'],
            ]}
            onChange={(v) => set('sismo', 'zona', v || null)}
          />
          <SelectSetting
            id="s-perfil"
            label="Perfil de suelo"
            hint="Tabla A.2.4-1"
            value={draft.sismo.perfil_suelo ?? ''}
            resolved={sismoResolved('perfil_suelo')}
            options={['A', 'B', 'C', 'D', 'E', 'F'].map((p) => [p, `Perfil ${p}`])}
            onChange={(v) => set('sismo', 'perfil_suelo', v || null)}
          />
          <NumberSetting
            id="s-Fa"
            field={{ key: 'Fa', label: 'Fa', hint: 'Tabla A.2.4-3 o microzonificación' }}
            value={draft.sismo.Fa}
            resolved={sismoResolved('Fa')}
            onChange={(v) => set('sismo', 'Fa', v)}
          />
          <NumberSetting
            id="s-Fv"
            field={{ key: 'Fv', label: 'Fv', hint: 'Tabla A.2.4-4 o microzonificación' }}
            value={draft.sismo.Fv}
            resolved={sismoResolved('Fv')}
            onChange={(v) => set('sismo', 'Fv', v)}
          />
          <TextSetting
            id="s-micro"
            label="Microzonificación"
            hint="Estudio usado si Fa/Fv vienen de él"
            value={draft.sismo.microzonificacion ?? ''}
            resolved={sismoResolved('microzonificacion')}
            onChange={(v) => set('sismo', 'microzonificacion', v || null)}
          />
          <SelectSetting
            id="s-grupo"
            label="Grupo de uso"
            hint="A.2.5.1"
            value={draft.sismo.grupo_uso ?? ''}
            resolved={sismoResolved('grupo_uso')}
            options={[
              ['I', 'I · ocupación normal'],
              ['II', 'II · ocupación especial'],
              ['III', 'III · atención a la comunidad'],
              ['IV', 'IV · edificaciones indispensables'],
            ]}
            onChange={(v) => set('sismo', 'grupo_uso', v || null)}
          />
          <NumberSetting
            id="s-I"
            field={{ key: 'I', label: 'Coeficiente de importancia I', hint: 'Tabla A.2.5-1' }}
            value={draft.sismo.I}
            resolved={sismoResolved('I')}
            onChange={(v) => set('sismo', 'I', v)}
          />
          <SelectSetting
            id="s-disipacion"
            label="Capacidad de disipación (override)"
            hint="A.3.1.3 · opcional, heredada del sistema estructural si está vacío"
            value={draft.sismo.disipacion ?? ''}
            resolved={sismoResolved('disipacion')}
            options={[
              ['DES', 'DES · especial'],
              ['DMO', 'DMO · moderada'],
              ['DMI', 'DMI · mínima'],
            ]}
            onChange={(v) => set('sismo', 'disipacion', v || null)}
          />
        </div>
        <div className="mt-4 rounded-lg border border-line bg-surface p-4">
          <h4 className="mb-1 font-semibold text-fg text-sm">
            Sistema estructural (NSR-10 Tabla A.3)
          </h4>
          <p className="mb-3 text-fg-muted text-xs">
            Al elegir el sistema se autocompletan R₀ y la disipación mínima. R se calcula en vivo
            como R₀·φₐ·φₚ·φᵣ (A.3.3).
          </p>
          <StructuralSystemSelector
            value={{
              sistema_id: draft.sismo.sistema_id ?? null,
              phi_a: draft.sismo.phi_a ?? null,
              phi_p: draft.sismo.phi_p ?? null,
              phi_r: draft.sismo.phi_r ?? null,
            }}
            onChange={(next) => {
              setDraft((prev) => ({
                ...prev,
                sismo: {
                  ...prev.sismo,
                  sistema_id: next.sistema_id ?? null,
                  phi_a: next.phi_a ?? null,
                  phi_p: next.phi_p ?? null,
                  phi_r: next.phi_r ?? null,
                },
              }))
            }}
            zona={(sismoResolved('zona')?.valor as 'baja' | 'intermedia' | 'alta' | undefined) ?? null}
            dissipationHint={
              (sismoResolved('disipacion')?.valor as
                | 'DES'
                | 'DMO'
                | 'DMI'
                | undefined) ?? null
            }
          />
        </div>
      </Section>

      {/* ── Materiales ────────────────────────────────────────── */}
      <Section
        title="Materiales por defecto"
        description="NSR-10 Título C. f'c y recubrimiento por familia de elementos."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <NumberSetting
            id="m-fy"
            field={{ key: 'fy_MPa', label: 'fy refuerzo longitudinal', unit: 'MPa' }}
            value={draft.materiales.fy_MPa}
            resolved={resolved('materiales', 'fy_MPa')}
            onChange={(v) => set('materiales', 'fy_MPa', v)}
          />
          <NumberSetting
            id="m-fyt"
            field={{ key: 'fyt_MPa', label: 'fyt refuerzo transversal', unit: 'MPa' }}
            value={draft.materiales.fyt_MPa}
            resolved={resolved('materiales', 'fyt_MPa')}
            onChange={(v) => set('materiales', 'fyt_MPa', v)}
          />
        </div>
        <div className="mt-5 overflow-x-auto">
          <table className="w-full min-w-[520px] text-sm">
            <thead>
              <tr className="border-line border-b">
                <th className="cc-label-mono py-2 text-left">Familia</th>
                <th className="cc-label-mono py-2 text-left">f'c (MPa)</th>
                <th className="cc-label-mono py-2 text-left">Recubrimiento (mm)</th>
              </tr>
            </thead>
            <tbody>
              {FAMILIAS.map((f) => (
                <tr key={f.id} className="border-line border-b last:border-b-0">
                  <td className="py-2 pr-3 font-medium text-fg">{f.label}</td>
                  <td className="py-2 pr-3">
                    <FamilyCell
                      id={`fc-${f.id}`}
                      label={`f'c ${f.label}`}
                      value={draft.materiales.fc_MPa?.[f.id]}
                      resolved={resolved('materiales', 'fc_MPa', f.id)}
                      onChange={(v) => setFamily('fc_MPa', f.id, v)}
                    />
                  </td>
                  <td className="py-2">
                    <FamilyCell
                      id={`rec-${f.id}`}
                      label={`Recubrimiento ${f.label}`}
                      value={draft.materiales.recubrimiento_mm?.[f.id]}
                      resolved={resolved('materiales', 'recubrimiento_mm', f.id)}
                      onChange={(v) => setFamily('recubrimiento_mm', f.id, v)}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      {/* ── Suelo ─────────────────────────────────────────────── */}
      <Section
        title="Estudio de suelos"
        description="NSR-10 Título H. Lo usan zapatas, dados, pilas, muros de contención y de sótano."
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <TextSetting
            id="g-estudio"
            label="Referencia del estudio"
            value={draft.suelo.estudio ?? ''}
            resolved={resolved('suelo', 'estudio')}
            placeholder="Estudio geotécnico ABC-123"
            onChange={(v) => set('suelo', 'estudio', v || null)}
          />
          {(
            [
              { key: 'q_adm_static_kPa', label: 'q admisible estática', unit: 'kPa' },
              { key: 'q_adm_seismic_kPa', label: 'q admisible sísmica', unit: 'kPa' },
              { key: 'gamma_kN_m3', label: 'γ suelo', unit: 'kN/m³' },
              { key: 'gamma_sat_kN_m3', label: 'γ saturado', unit: 'kN/m³' },
              { key: 'mu_base', label: 'μ suelo-base' },
              { key: 'Df_m', label: 'Profundidad de desplante Df', unit: 'm' },
              { key: 'phi_deg', label: "φ' ángulo de fricción", unit: '°' },
              { key: 'K0', label: 'K₀ empuje en reposo' },
              {
                key: 'nivel_freatico_m',
                label: 'Nivel freático',
                unit: 'm',
                hint: 'Bajo el terreno',
              },
              {
                key: 'a_max_g',
                label: 'a máx. del terreno',
                unit: 'g',
                hint: 'Empujes sísmicos (H.6)',
              },
            ] as NumField[]
          ).map((f) => (
            <NumberSetting
              key={f.key}
              id={`g-${f.key}`}
              field={f}
              value={draft.suelo[f.key as 'Df_m']}
              resolved={resolved('suelo', f.key)}
              onChange={(v) => set('suelo', f.key, v)}
            />
          ))}
          <SelectSetting
            id="g-neta"
            label="q admisible es neta"
            hint="Si es neta se descuenta γ·Df"
            value={draft.suelo.q_adm_is_net == null ? '' : draft.suelo.q_adm_is_net ? 'si' : 'no'}
            resolved={resolved('suelo', 'q_adm_is_net')}
            options={[
              ['si', 'Sí, neta'],
              ['no', 'No, bruta'],
            ]}
            onChange={(v) => set('suelo', 'q_adm_is_net', v === '' ? null : v === 'si')}
          />
        </div>
      </Section>

      {/* ── Empresa ───────────────────────────────────────────── */}
      <Section title="Criterios de empresa" description="Umbral C/D y catálogo de barras.">
        <div className="grid gap-4 sm:grid-cols-3">
          <NumberSetting
            id="e-umbral"
            field={{
              key: 'umbral_cd',
              label: 'Umbral C/D',
              hint: 'Aceptación de cada verificación',
            }}
            value={draft.empresa.umbral_cd}
            resolved={resolved('empresa', 'umbral_cd')}
            onChange={(v) => set('empresa', 'umbral_cd', v)}
          />
          <TextSetting
            id="e-bars"
            label="Barras permitidas"
            hint="Separadas por coma; vacío = todas"
            value={(draft.empresa.allowed_bars ?? []).join(', ')}
            resolved={resolved('empresa', 'allowed_bars')}
            placeholder="#4, #5, #6, #7"
            onChange={(v) =>
              set(
                'empresa',
                'allowed_bars',
                v.trim()
                  ? v
                      .split(/[,;\s]+/)
                      .map((b) => b.trim())
                      .filter(Boolean)
                  : null,
              )
            }
          />
          <NumberSetting
            id="e-agg"
            field={{ key: 'aggregate_max_mm', label: 'Agregado máximo', unit: 'mm' }}
            value={draft.empresa.aggregate_max_mm}
            resolved={resolved('empresa', 'aggregate_max_mm')}
            onChange={(v) => set('empresa', 'aggregate_max_mm', v)}
          />
        </div>
      </Section>

      {error && <Alert variant="danger">{error}</Alert>}

      <div className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface/95 px-4 py-3 backdrop-blur">
        <p className="text-fg-muted text-xs">
          {dirty ? (
            <Badge variant="warning">Cambios sin guardar</Badge>
          ) : server?.updated_at ? (
            `Guardado ${new Date(server.updated_at).toLocaleString('es-CO', { hour12: false })}`
          ) : (
            'Sin guardar aún'
          )}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          {extraActions}
          <Button type="submit" loading={saving}>
            {submitLabel}
          </Button>
        </div>
      </div>
    </form>
  )
}

// ----------------------------------------------------------------------------- helpers

/** Quita las cadenas vacías antes del PUT (el API valida con extra="forbid"). */
function clean(d: DesignSettingsInput): DesignSettingsInput {
  const strip = <T extends object>(o: T): T =>
    Object.fromEntries(Object.entries(o).filter(([, v]) => v !== '' && v !== undefined)) as T
  return {
    sismo: strip(d.sismo),
    materiales: {
      ...strip(d.materiales),
      fc_MPa: strip(d.materiales.fc_MPa ?? {}),
      recubrimiento_mm: strip(d.materiales.recubrimiento_mm ?? {}),
    },
    suelo: strip(d.suelo),
    empresa: strip(d.empresa),
  }
}

function fmt(v: unknown): string {
  if (v == null) return ''
  if (typeof v === 'number') return String(Number(v.toFixed(4)))
  if (typeof v === 'boolean') return v ? 'Sí' : 'No'
  if (Array.isArray(v)) return v.join(', ')
  if (typeof v === 'object') return '…'
  return String(v)
}

function parseNum(raw: string): number | null {
  if (raw.trim() === '') return null
  const n = Number(raw.replace(',', '.'))
  return Number.isFinite(n) ? n : null
}

function Section({
  title,
  description,
  children,
}: {
  title: string
  description?: string
  children: React.ReactNode
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  )
}

function hintFor(resolved: ValorResuelto | undefined, base?: string): React.ReactNode {
  const parts = [base, resolved?.nota].filter(Boolean)
  return parts.length ? parts.join(' · ') : undefined
}

function NumberSetting({
  id,
  field,
  value,
  resolved,
  onChange,
}: {
  id: string
  field: NumField
  value: number | null | undefined
  resolved: ValorResuelto | undefined
  onChange: (v: number | null) => void
}) {
  // Texto local para permitir escribir "0," o "0." sin perder el foco.
  const [text, setText] = useState(value == null ? '' : String(value))
  const last = useRef(value)
  useEffect(() => {
    if (value !== last.current) {
      last.current = value
      setText(value == null ? '' : String(value))
    }
  }, [value])
  return (
    <FormField
      id={id}
      label={field.unit ? `${field.label} (${field.unit})` : field.label}
      labelAside={resolved && <SourceBadge fuente={resolved.fuente} nota={resolved.nota} />}
      hint={hintFor(resolved, field.hint)}
    >
      <Input
        inputMode="decimal"
        className="font-mono"
        value={text}
        placeholder={fmt(resolved?.valor) || '—'}
        onChange={(e) => {
          setText(e.target.value)
          const n = parseNum(e.target.value)
          last.current = n
          onChange(n)
        }}
      />
    </FormField>
  )
}

function TextSetting({
  id,
  label,
  hint,
  value,
  resolved,
  placeholder,
  onChange,
}: {
  id: string
  label: string
  hint?: string
  value: string
  resolved: ValorResuelto | undefined
  placeholder?: string
  onChange: (v: string) => void
}) {
  return (
    <FormField
      id={id}
      label={label}
      labelAside={resolved && <SourceBadge fuente={resolved.fuente} nota={resolved.nota} />}
      hint={hintFor(resolved, hint)}
    >
      <Input
        value={value}
        placeholder={fmt(resolved?.valor) || placeholder || '—'}
        onChange={(e) => onChange(e.target.value)}
      />
    </FormField>
  )
}

function SelectSetting({
  id,
  label,
  hint,
  value,
  resolved,
  options,
  onChange,
}: {
  id: string
  label: string
  hint?: string
  value: string
  resolved: ValorResuelto | undefined
  options: string[][]
  onChange: (v: string) => void
}) {
  const auto = resolved && resolved.fuente !== 'usuario' ? fmt(resolved.valor) : ''
  return (
    <FormField
      id={id}
      label={label}
      labelAside={resolved && <SourceBadge fuente={resolved.fuente} nota={resolved.nota} />}
      hint={hintFor(resolved, hint)}
    >
      <Select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{auto ? `Automático (${auto})` : 'Sin definir'}</option>
        {options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </Select>
    </FormField>
  )
}

function FamilyCell({
  id,
  label,
  value,
  resolved,
  onChange,
}: {
  id: string
  label: string
  value: number | null | undefined
  resolved: ValorResuelto | undefined
  onChange: (v: number | null) => void
}) {
  const [text, setText] = useState(value == null ? '' : String(value))
  return (
    <div className="flex items-center gap-2">
      <Input
        id={id}
        aria-label={label}
        inputSize="sm"
        inputMode="decimal"
        className="w-28 font-mono"
        value={text}
        placeholder={fmt(resolved?.valor) || '—'}
        onChange={(e) => {
          setText(e.target.value)
          onChange(parseNum(e.target.value))
        }}
      />
      {resolved && (
        <SourceBadge
          fuente={(value != null ? 'usuario' : resolved.fuente) as Fuente}
          nota={resolved.nota}
        />
      )}
    </div>
  )
}

// ----------------------------------------------------------------------------- municipio

function MunicipioField({
  value,
  onChange,
}: {
  value: Municipio | null
  onChange: (m: Municipio | null) => void
}) {
  const [q, setQ] = useState(value ? `${value.municipio}, ${value.departamento}` : '')
  const [hits, setHits] = useState<Municipio[]>([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)

  useEffect(() => {
    setQ(value ? `${value.municipio}, ${value.departamento}` : '')
  }, [value])

  useEffect(() => {
    if (!open) return
    const term = q.split(',')[0]?.trim() ?? ''
    if (term.length < 2) {
      setHits([])
      return
    }
    let alive = true
    const t = setTimeout(() => {
      referenceApi
        .municipios(term)
        .then((r) => {
          if (alive) {
            setHits(r)
            setActive(0)
          }
        })
        .catch(() => alive && setHits([]))
    }, 180)
    return () => {
      alive = false
      clearTimeout(t)
    }
  }, [q, open])

  function pick(m: Municipio) {
    onChange(m)
    setOpen(false)
  }

  return (
    <FormField
      id="s-municipio"
      label="Municipio"
      hint={
        value
          ? `DIVIPOLA ${value.codigo} · Aa ${value.Aa} · Av ${value.Av} · zona ${value.zona} (Apéndice A-4)`
          : 'Escriba el nombre (sin importar tildes) o el código DIVIPOLA'
      }
      labelAside={value ? <SourceBadge fuente="usuario" /> : <SourceBadge fuente="sin definir" />}
    >
      <div className="relative">
        <Input
          role="combobox"
          aria-expanded={open && hits.length > 0}
          aria-controls="municipio-list"
          aria-autocomplete="list"
          autoComplete="off"
          value={q}
          placeholder="Medellín, Antioquia"
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onChange={(e) => {
            setQ(e.target.value)
            setOpen(true)
            if (!e.target.value.trim()) onChange(null)
          }}
          onKeyDown={(e) => {
            if (!hits.length) return
            if (e.key === 'ArrowDown') {
              e.preventDefault()
              setActive((a) => Math.min(a + 1, hits.length - 1))
            } else if (e.key === 'ArrowUp') {
              e.preventDefault()
              setActive((a) => Math.max(a - 1, 0))
            } else if (e.key === 'Enter' && open) {
              e.preventDefault()
              const h = hits[active]
              if (h) pick(h)
            } else if (e.key === 'Escape') {
              setOpen(false)
            }
          }}
        />
        {open && hits.length > 0 && (
          <div
            id="municipio-list"
            // biome-ignore lint/a11y/useSemanticElements: lista de sugerencias de un combobox (ARIA 1.2)
            role="listbox"
            tabIndex={-1}
            className="absolute z-30 mt-1 max-h-72 w-full overflow-auto rounded-lg border border-line bg-surface py-1 shadow-lg"
          >
            {hits.map((m, i) => (
              <div
                key={m.codigo}
                // biome-ignore lint/a11y/useSemanticElements: opción del combobox de municipios
                role="option"
                tabIndex={-1}
                aria-selected={i === active}
                onMouseDown={(e) => {
                  e.preventDefault()
                  pick(m)
                }}
                onMouseEnter={() => setActive(i)}
                className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 text-sm ${
                  i === active ? 'bg-hover' : ''
                }`}
              >
                <span className="min-w-0 truncate text-fg">
                  {m.municipio}
                  <span className="text-fg-muted">, {m.departamento}</span>
                </span>
                <span className="shrink-0 font-mono text-[11px] text-fg-muted">
                  Aa {m.Aa} · Av {m.Av} · {m.zona}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </FormField>
  )
}
