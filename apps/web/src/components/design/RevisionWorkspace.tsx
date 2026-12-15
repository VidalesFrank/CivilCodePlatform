'use client'

import { Breadcrumb } from '@/components/shell/Breadcrumb'
import {
  type Confianza,
  type Dissipation,
  type DesignTypeDetail,
  type GeomLevel,
  type Project,
  type RevisionFuente,
  type TypeReadiness,
  apiErrorMessage,
  buildings as buildingsApi,
  elementDesigns as designsApi,
  projects as projectsApi,
  readiness as readinessApi,
  designTypes as typesApi,
} from '@/lib/api'
import { DISSIPATIONS, MODULE_BY_TYPE } from '@/lib/design-modules'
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
  PageBody,
  PageHeader,
  Select,
  Skeleton,
  buttonVariants,
  useToast,
} from '@civilcode/ui'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { useEffect, useState } from 'react'
import { ColumnSectionSVG } from './ColumnSectionSVG'
import { DesignResultsList } from './DesignResults'
import { JsonField, SchemaForm, seedValue } from './SchemaForm'
import { type JsonObject, isObj } from './schema-utils'
import { revisionStatusText, useProjectRevisions } from './useProjectRevisions'

type Origen = 'model' | 'manual'

const CONFIANZA_OPTS: { value: Confianza; label: string; tone: string }[] = [
  { value: 'alta', label: 'Alta — captura verificada en campo', tone: 'cc-success' },
  { value: 'normal', label: 'Normal — refuerzo legible en el plano', tone: 'cc-info' },
  { value: 'baja', label: 'Baja — refuerzo ambiguo o parcial', tone: 'cc-warn' },
]

const FUENTE_OPTS: { value: RevisionFuente; label: string }[] = [
  { value: 'manual', label: 'Captura manual' },
  { value: 'import', label: 'Plantilla CSV / JSON' },
  { value: 'plano', label: 'Extracción desde plano (OCR / LLM)' },
]

/**
 * Workspace de REVISIÓN estructural (mode="check" en element_designs).
 *
 * El usuario aporta el refuerzo y la geometría leídos del plano as-built; el motor calcula
 * la capacidad y la contrasta con las demandas (ETABS en modo modelo, o manuales).
 *
 * Diferencias respecto a `ModuleWorkspace` (diseño):
 * - Siempre pide `reinforcement` (variant + SchemaForm sobre reinforcement_variants del motor).
 * - Campos de trazabilidad: confianza (baja/normal/alta), fuente (manual/import/plano), plano_ref.
 * - CTA es "Revisar" (no "Diseñar"); los breadcrumbs llevan a la pestaña "Revisión".
 * - Listado se filtra por `mode=check`.
 */
export function RevisionWorkspace({
  projectId,
  elementType,
}: {
  projectId: string
  elementType: string
}) {
  const search = useSearchParams()
  const { toast } = useToast()
  const meta = MODULE_BY_TYPE[elementType]

  const [project, setProject] = useState<Project | null>(null)
  const [detail, setDetail] = useState<DesignTypeDetail | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const {
    options: revOptions,
    defaultRevisionId,
    loading: revLoading,
  } = useProjectRevisions(projectId)

  const [revId, setRevId] = useState<string | null>(search?.get('rev') ?? null)
  const [origen, setOrigen] = useState<Origen | null>(null)
  const [dissipation, setDissipation] = useState<Dissipation | ''>('')
  const [inherit, setInherit] = useState(true)
  const [label, setLabel] = useState('')
  const [levelId, setLevelId] = useState('')
  const [levels, setLevels] = useState<GeomLevel[]>([])

  // Input (modo manual)
  const [inputVariant, setInputVariant] = useState('')
  const [input, setInput] = useState<JsonObject>({})
  const [demands, setDemands] = useState<JsonObject[]>([])

  // Refuerzo (siempre)
  const [reinVariant, setReinVariant] = useState('')
  const [reinforcement, setReinforcement] = useState<JsonObject>({})

  // Trazabilidad de revisión
  const [confianza, setConfianza] = useState<Confianza | ''>('')
  const [fuente, setFuente] = useState<RevisionFuente | ''>('manual')
  const [planoRef, setPlanoRef] = useState('')

  const [ready, setReady] = useState<TypeReadiness | null>(null)
  const [running, setRunning] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [openId, setOpenId] = useState<string | null>(search?.get('design') ?? null)

  useEffect(() => {
    Promise.all([projectsApi.get(projectId), typesApi.get(elementType)])
      .then(([p, t]) => {
        setProject(p)
        setDetail(t)
        const iv = t.input_variants[0] ?? ''
        setInputVariant(iv)
        if (t.input_schema[iv]) setInput(seedValue(t.input_schema[iv]))
        const rv = t.reinforcement_variants[0] ?? ''
        setReinVariant(rv)
        if (t.reinforcement_schema[rv]) setReinforcement(seedValue(t.reinforcement_schema[rv]))
      })
      .catch((e) => setLoadError(apiErrorMessage(e)))
  }, [projectId, elementType])

  const hasModel = detail?.source === 'model'
  const effectiveRev = revId ?? defaultRevisionId
  const revOpt = revOptions.find((o) => o.revision.id === effectiveRev) ?? null
  const effectiveOrigen: Origen =
    origen ?? (hasModel && effectiveRev && !revLoading ? 'model' : 'manual')

  useEffect(() => {
    if (effectiveOrigen !== 'model' || !revOpt) {
      setLevels([])
      return
    }
    buildingsApi
      .getGeometry(revOpt.building.id, revOpt.revision.id)
      .then((g) => setLevels([...g.levels].sort((a, b) => b.elevation - a.elevation)))
      .catch(() => setLevels([]))
  }, [effectiveOrigen, revOpt])

  useEffect(() => {
    if (!detail) return
    let alive = true
    const q = { types: [elementType], dissipation: dissipation || null }
    const p =
      effectiveOrigen === 'model' && effectiveRev
        ? readinessApi.revision(effectiveRev, q).then((r) => r.types[0] ?? null)
        : readinessApi.project(projectId, q).then((r) => r.types[0] ?? null)
    p.then((r) => alive && setReady(r)).catch(() => alive && setReady(null))
    return () => {
      alive = false
    }
  }, [detail, elementType, dissipation, effectiveOrigen, effectiveRev, projectId])

  async function run() {
    if (!detail) return
    setRunning(true)
    setRunError(null)
    try {
      const base = {
        element_type: elementType,
        label: label.trim(),
        dissipation: dissipation || null,
        inherit_project_settings: inherit,
        reinforcement:
          detail.reinforcement_variants.length > 1
            ? { variant: reinVariant, ...reinforcement }
            : reinforcement,
        confianza: (confianza || null) as Confianza | null,
        fuente: (fuente || 'manual') as RevisionFuente,
        plano_ref: planoRef.trim() || null,
      }
      const body =
        effectiveOrigen === 'model'
          ? {
              ...base,
              building_revision_id: effectiveRev,
              level_id: levelId || null,
            }
          : {
              ...base,
              input:
                detail.input_variants.length > 1 ? { variant: inputVariant, ...input } : input,
              demands: demands.length ? demands : null,
            }
      const res = await designsApi.create(projectId, body)
      toast({
        title: 'Revisión en cola',
        description: 'La capacidad del refuerzo se cruza con las demandas; resultado abajo.',
        variant: 'success',
      })
      setOpenId(res.designs[0]?.id ?? null)
      setRefreshKey((k) => k + 1)
      document.getElementById('revision-resultados')?.scrollIntoView({ behavior: 'smooth' })
    } catch (e) {
      setRunError(apiErrorMessage(e))
    } finally {
      setRunning(false)
    }
  }

  if (loadError) {
    return (
      <PageBody>
        <Alert
          variant="danger"
          title="No se pudo abrir la revisión"
          action={
            <Link
              href={`/projects/${projectId}?tab=revision`}
              className={buttonVariants({ variant: 'outline', size: 'sm' })}
            >
              Volver
            </Link>
          }
        >
          {loadError}
        </Alert>
      </PageBody>
    )
  }

  if (!project || !detail) {
    return (
      <PageBody>
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageBody>
    )
  }

  const title = meta?.label ?? detail.element_type
  const reinSchema = detail.reinforcement_schema[reinVariant]
  const inputSchema = detail.input_schema[inputVariant]
  const blocked = effectiveOrigen === 'model' && ready?.status === 'blocked'

  return (
    <div>
      <PageHeader
        breadcrumb={
          <Breadcrumb
            items={[
              { href: '/dashboard', label: 'Inicio' },
              { href: '/projects', label: 'Proyectos' },
              { href: `/projects/${projectId}`, label: project.code },
              { href: `/projects/${projectId}?tab=revision`, label: 'Revisión' },
              { label: title },
            ]}
          />
        }
        title={`Revisión · ${title}`}
        description="Captura el refuerzo del plano as-built; el motor calcula capacidad y la compara con las demandas de ETABS."
        badges={
          <>
            <Badge variant="neutral" className="font-mono">
              {detail.code} · v{detail.module_version}
            </Badge>
            <Badge variant="info">Modo check</Badge>
          </>
        }
        actions={
          <Link
            href={`/projects/${projectId}?tab=revision`}
            className={buttonVariants({ variant: 'outline', size: 'sm' })}
          >
            Panel de revisión
          </Link>
        }
      />

      <PageBody>
        {/* ── Origen ─────────────────────────────── */}
        <Card>
          <CardContent className="flex flex-wrap items-end gap-4 pt-5">
            {hasModel && (
              <FormField
                id="rev-origen"
                label="Origen de la geometría y las demandas"
                className="min-w-[16rem]"
              >
                <Select
                  value={effectiveOrigen}
                  onChange={(e) => setOrigen(e.target.value as Origen)}
                >
                  <option value="model" disabled={!revOptions.length}>
                    Modelo .e2k + tablas ETABS
                  </option>
                  <option value="manual">Entrada manual (chequeo individual)</option>
                </Select>
              </FormField>
            )}
            {effectiveOrigen === 'model' && (
              <>
                <FormField id="rev-rev" label="Revisión del modelo" className="min-w-[16rem]">
                  <Select value={effectiveRev ?? ''} onChange={(e) => setRevId(e.target.value)}>
                    {revOptions.map((o) => (
                      <option key={o.revision.id} value={o.revision.id}>
                        {o.label} — {revisionStatusText(o.revision.status)}
                      </option>
                    ))}
                  </Select>
                </FormField>
                {levels.length > 0 && (
                  <FormField id="rev-level" label="Nivel (opcional)" className="min-w-[12rem]">
                    <Select value={levelId} onChange={(e) => setLevelId(e.target.value)}>
                      <option value="">Todo el modelo</option>
                      {levels.map((l) => (
                        <option key={l.id} value={l.id}>
                          {l.name}
                        </option>
                      ))}
                    </Select>
                  </FormField>
                )}
              </>
            )}
            <FormField id="rev-diss" label="Disipación" className="min-w-[10rem]">
              <Select
                value={dissipation}
                onChange={(e) => setDissipation(e.target.value as Dissipation | '')}
              >
                <option value="">Heredar del proyecto</option>
                {DISSIPATIONS.map((d) => (
                  <option key={d.value} value={d.value}>
                    {d.label}
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField id="rev-label" label="Etiqueta (opcional)" className="flex-1 min-w-[12rem]">
              <Input
                value={label}
                placeholder="p. ej. C1 — Nivel 2 (plano E-04)"
                onChange={(e) => setLabel(e.target.value)}
              />
            </FormField>
            <label className="flex items-center gap-2 text-sm text-fg">
              <input
                type="checkbox"
                className="size-4 accent-cc-cyan-600"
                checked={inherit}
                onChange={(e) => setInherit(e.target.checked)}
              />
              Heredar datos base del proyecto
            </label>
          </CardContent>
        </Card>

        {/* ── Entrada manual: input + demandas ─────────────────────────────── */}
        {effectiveOrigen === 'manual' && (
          <>
            <Card>
              <CardHeader>
                <CardTitle>Geometría y materiales</CardTitle>
                <CardDescription>
                  Entrada manual al motor (`ColumnInput`, `WallInput`, etc.). Lo que viva en los
                  datos base del proyecto (f'c, fy, suelo) se completa automáticamente.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {detail.input_variants.length > 1 && (
                  <FormField
                    id="rev-ivariant"
                    label="Variante de entrada"
                    className="mb-4 min-w-[12rem]"
                  >
                    <Select
                      value={inputVariant}
                      onChange={(e) => {
                        setInputVariant(e.target.value)
                        const s = detail.input_schema[e.target.value]
                        if (s) setInput(seedValue(s))
                      }}
                    >
                      {detail.input_variants.map((v) => (
                        <option key={v} value={v}>
                          {v}
                        </option>
                      ))}
                    </Select>
                  </FormField>
                )}
                {inputSchema ? (
                  <SchemaForm
                    schema={inputSchema}
                    value={input}
                    onChange={setInput}
                    idPrefix="rev-input"
                  />
                ) : (
                  <Alert variant="info">Este tipo no tiene schema de entrada.</Alert>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Demandas (fuerzas y momentos)</CardTitle>
                <CardDescription>
                  Una fila por combinación. P &gt; 0 compresión. Dejar vacío si el motor las trae
                  del adapter (modo modelo).
                </CardDescription>
              </CardHeader>
              <CardContent>
                <JsonField
                  id="rev-demands"
                  label="Demands (lista JSON)"
                  hint="Array de objetos según demand_schema del motor"
                  rows={6}
                  value={demands}
                  onChange={(v) =>
                    setDemands(Array.isArray(v) ? (v as JsonObject[]) : [])
                  }
                  placeholder='[{"combo":"1.2CM+1.0CV","P":850,"M2":120,"M3":90,"V2":45,"V3":28}]'
                />
              </CardContent>
            </Card>
          </>
        )}

        {/* ── Refuerzo as-built (siempre) ─────────────────────────────── */}
        <Card>
          <CardHeader>
            <CardTitle>Refuerzo as-built</CardTitle>
            <CardDescription>
              Lo que ves en el plano. Bar sizes NSR-10 C.3.5 (`#3`, `#5`, `#8`…). Las unidades son
              las del motor (mm, mm², MPa). Cuando algún campo no aplique para tu variante, déjalo
              vacío y usará el default.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {detail.reinforcement_variants.length > 1 && (
              <FormField id="rev-rvariant" label="Variante de refuerzo" className="min-w-[12rem]">
                <Select
                  value={reinVariant}
                  onChange={(e) => {
                    setReinVariant(e.target.value)
                    const s = detail.reinforcement_schema[e.target.value]
                    if (s) setReinforcement(seedValue(s))
                  }}
                >
                  {detail.reinforcement_variants.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </Select>
              </FormField>
            )}
            {reinSchema ? (
              elementType === 'column' ? (
                <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
                  <SchemaForm
                    schema={reinSchema}
                    value={reinforcement}
                    onChange={setReinforcement}
                    idPrefix="rev-rein"
                  />
                  <div className="lg:sticky lg:top-4 lg:self-start">
                    <ColumnSectionSVG
                      geometry={columnGeometryFromInputs(input, effectiveOrigen)}
                      longitudinal={
                        isObj(reinforcement?.longitudinal)
                          ? (reinforcement.longitudinal as never)
                          : {}
                      }
                      transverse={
                        isObj(reinforcement?.transverse)
                          ? (reinforcement.transverse as never)
                          : null
                      }
                      dissipation={dissipation || undefined}
                    />
                  </div>
                </div>
              ) : (
                <SchemaForm
                  schema={reinSchema}
                  value={reinforcement}
                  onChange={setReinforcement}
                  idPrefix="rev-rein"
                />
              )
            ) : (
              <Alert variant="warning">
                El tipo <code>{elementType}</code> no expone schema de refuerzo. No se puede revisar
                desde la UI hasta que el motor publique uno.
              </Alert>
            )}
          </CardContent>
        </Card>

        {/* ── Trazabilidad ─────────────────────────────── */}
        <Card>
          <CardHeader>
            <CardTitle>Trazabilidad</CardTitle>
            <CardDescription>
              Qué tan confiable es el refuerzo capturado y de dónde viene. Replica el modelo de
              ARCO para tener auditoría de las revisiones.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-3">
            <FormField id="rev-conf" label="Confianza">
              <Select
                value={confianza}
                onChange={(e) => setConfianza(e.target.value as Confianza | '')}
              >
                <option value="">— sin declarar —</option>
                {CONFIANZA_OPTS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField id="rev-fuente" label="Fuente">
              <Select
                value={fuente}
                onChange={(e) => setFuente(e.target.value as RevisionFuente | '')}
              >
                {FUENTE_OPTS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField id="rev-plano" label="Plano / referencia">
              <Input
                value={planoRef}
                placeholder="E-04 Rev. B"
                maxLength={128}
                onChange={(e) => setPlanoRef(e.target.value)}
              />
            </FormField>
          </CardContent>
        </Card>

        {blocked && (
          <Alert variant="warning" title="El motor reporta datos faltantes">
            {ready?.missing.slice(0, 3).map((m) => (
              <div key={m.id}>· {m.label}</div>
            ))}
            {(ready?.missing.length ?? 0) > 3 && <div>…</div>}
            Puedes revisar de todas formas; el worker marcará los chequeos afectados.
          </Alert>
        )}

        {runError && <Alert variant="danger">{runError}</Alert>}

        <div className="flex items-center justify-end gap-3">
          <Link
            href={`/projects/${projectId}?tab=revision`}
            className={buttonVariants({ variant: 'ghost' })}
          >
            Cancelar
          </Link>
          <Button
            onClick={() => void run()}
            loading={running}
            disabled={!reinSchema}
            className="min-w-[8rem]"
          >
            Revisar
          </Button>
        </div>

        {/* ── Resultados de revisiones previas ─────────────────────────────── */}
        <div id="revision-resultados" className="pt-6">
          <h3 className="mb-3 font-semibold text-fg text-base tracking-tight">
            Revisiones de este tipo
          </h3>
          <DesignResultsList
            projectId={projectId}
            elementType={elementType}
            revisionId={effectiveOrigen === 'model' ? effectiveRev : null}
            typeDetail={detail}
            refreshKey={refreshKey}
            openId={openId}
            mode="check"
            emptyTitle="Aún no hay revisiones de este tipo"
            emptyDescription="Al enviar el refuerzo, el motor calcula la capacidad y compara con las demandas. El resultado queda aquí con su estado, chequeos y trazabilidad."
          />
        </div>
      </PageBody>
    </div>
  )
}

/**
 * Extrae geometría de columna para el SVG en vivo, sin importar si la entrada
 * fue manual (`input.geometry`) o si estamos en modo modelo (sin input local).
 * En modo modelo las dimensiones vienen del adapter al ejecutar; mientras tanto
 * el SVG muestra placeholder.
 */
function columnGeometryFromInputs(input: JsonObject, origen: 'model' | 'manual') {
  if (origen !== 'manual') return {}
  const g = isObj(input?.geometry) ? (input.geometry as JsonObject) : input
  if (!isObj(g)) return {}
  return {
    shape: typeof g.shape === 'string' ? g.shape : 'rect',
    t2_mm: numOrNull(g.t2_mm),
    t3_mm: numOrNull(g.t3_mm),
    D_mm: numOrNull(g.D_mm),
    clear_cover_mm: numOrNull(g.clear_cover_mm),
  }
}

function numOrNull(v: unknown): number | null {
  if (v === null || v === undefined || v === '') return null
  const n = typeof v === 'number' ? v : Number.parseFloat(String(v))
  return Number.isFinite(n) ? n : null
}
