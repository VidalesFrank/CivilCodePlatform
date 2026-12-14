'use client'

import { Breadcrumb } from '@/components/shell/Breadcrumb'
import {
  type DesignSettingsPublic,
  type DesignTypeDetail,
  type Dissipation,
  type GeomLevel,
  type Project,
  type TypeReadiness,
  type ValorResuelto,
  apiErrorMessage,
  buildings as buildingsApi,
  combinations as combosApi,
  elementDesigns as designsApi,
  projects as projectsApi,
  readiness as readinessApi,
  designSettings as settingsApi,
  designTypes as typesApi,
} from '@/lib/api'
import { DISSIPATIONS, MODULE_BY_TYPE } from '@/lib/design-modules'
import { isQuickProject } from '@/lib/quick-checks'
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
import { useRouter, useSearchParams } from 'next/navigation'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { CopySettingsDialog } from './CopySettingsDialog'
import { DemandsTable } from './DemandsTable'
import { DesignResultsList } from './DesignResults'
import { ParamsForm } from './ParamsForm'
import { RequirementsPanel } from './RequirementsPanel'
import { JsonField, SchemaForm, seedValue } from './SchemaForm'
import { type JsonObject, isObj } from './schema-utils'
import { revisionStatusText, useProjectRevisions } from './useProjectRevisions'

type Mode = 'model' | 'manual'

/** ¿El ingeniero digitó algún dato base? (hoja no nula en `entrada`). */
function hasAnyValue(v: unknown): boolean {
  if (v == null || v === '') return false
  if (Array.isArray(v)) return v.length > 0
  if (isObj(v)) return Object.values(v).some(hasAnyValue)
  return true
}

/**
 * Página genérica de un módulo de diseño (flujo §4): «Datos requeridos», disipación,
 * parámetros (modelo) o formulario de entrada + demandas (manual), y resultados.
 */
export function ModuleWorkspace({
  projectId,
  elementType,
}: {
  projectId: string
  elementType: string
}) {
  const router = useRouter()
  const search = useSearchParams()
  const { toast } = useToast()
  const meta = MODULE_BY_TYPE[elementType]

  const [project, setProject] = useState<Project | null>(null)
  const [detail, setDetail] = useState<DesignTypeDetail | null>(null)
  const [settings, setSettings] = useState<DesignSettingsPublic | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const {
    options: revOptions,
    defaultRevisionId,
    loading: revLoading,
  } = useProjectRevisions(projectId)

  const [revId, setRevId] = useState<string | null>(search?.get('rev') ?? null)
  const [mode, setMode] = useState<Mode | null>(search?.get('mode') === 'manual' ? 'manual' : null)
  const [dissipation, setDissipation] = useState<Dissipation | ''>('')
  const [inherit, setInherit] = useState(true)
  const [label, setLabel] = useState('')
  const [params, setParams] = useState<Record<string, unknown>>({})
  const [levelId, setLevelId] = useState('')
  const [levels, setLevels] = useState<GeomLevel[]>([])
  const [comboNames, setComboNames] = useState<string[]>([])
  const [variant, setVariant] = useState('')
  const [input, setInput] = useState<JsonObject>({})
  const [inputJson, setInputJson] = useState(false)
  const [formKey, setFormKey] = useState(0)
  const [demands, setDemands] = useState<JsonObject[]>([])
  const [showDemands, setShowDemands] = useState(false)
  const [ready, setReady] = useState<TypeReadiness | null>(null)
  const [readyLoading, setReadyLoading] = useState(false)
  const [running, setRunning] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [openId, setOpenId] = useState<string | null>(search?.get('design') ?? null)
  const [copyOpen, setCopyOpen] = useState(false)

  const loadSettings = useCallback(
    () =>
      settingsApi
        .get(projectId)
        .then(setSettings)
        .catch(() => setSettings(null)),
    [projectId],
  )

  useEffect(() => {
    Promise.all([projectsApi.get(projectId), typesApi.get(elementType)])
      .then(([p, t]) => {
        setProject(p)
        setDetail(t)
        const v = t.input_variants[0] ?? ''
        setVariant(v)
        const sch = t.input_schema[v]
        if (sch) setInput(seedValue(sch))
        setShowDemands(t.demands_required)
      })
      .catch((e) => setLoadError(apiErrorMessage(e)))
    void loadSettings()
  }, [projectId, elementType, loadSettings])

  const quick = project ? isQuickProject(project) : false
  const hasModel = detail?.source === 'model'
  const effectiveRev = revId ?? defaultRevisionId
  const revOpt = revOptions.find((o) => o.revision.id === effectiveRev) ?? null
  const effectiveMode: Mode =
    mode ?? (hasModel && !quick && effectiveRev && !revLoading ? 'model' : 'manual')

  // Combinaciones y niveles de la revisión (modo modelo).
  useEffect(() => {
    if (effectiveMode !== 'model' || !effectiveRev) return
    combosApi
      .list(effectiveRev)
      .then((c) => setComboNames(c.combinations.map((x) => x.name)))
      .catch(() => setComboNames([]))
    if (revOpt) {
      buildingsApi
        .getGeometry(revOpt.building.id, effectiveRev)
        .then((g) => setLevels([...g.levels].sort((a, b) => b.elevation - a.elevation)))
        .catch(() => setLevels([]))
    }
  }, [effectiveMode, effectiveRev, revOpt])

  // Semáforo del tipo (se re-evalúa con la disipación y los parámetros).
  const paramsKey = JSON.stringify(params)
  useEffect(() => {
    if (!detail) return
    let alive = true
    setReadyLoading(true)
    const q = {
      types: [elementType],
      dissipation: dissipation || null,
      params: effectiveMode === 'model' ? (JSON.parse(paramsKey) as Record<string, unknown>) : {},
    }
    const t = setTimeout(() => {
      const p =
        effectiveMode === 'model' && effectiveRev
          ? readinessApi.revision(effectiveRev, q).then((r) => r.types[0] ?? null)
          : readinessApi.project(projectId, q).then((r) => r.types[0] ?? null)
      p.then((r) => alive && setReady(r))
        .catch(() => alive && setReady(null))
        .finally(() => alive && setReadyLoading(false))
    }, 350)
    return () => {
      alive = false
      clearTimeout(t)
    }
  }, [detail, elementType, dissipation, paramsKey, effectiveMode, effectiveRev, projectId])

  const inheritedParams = useMemo(() => {
    const s = new Set<string>()
    for (const r of ready?.requirements ?? [])
      if (
        r.kind === 'project_setting' &&
        r.status === 'satisfied' &&
        r.detail.startsWith('Heredado')
      )
        for (const p of r.params) s.add(p)
    return s
  }, [ready])

  const projectDiss = (settings?.resuelto?.sismo?.disipacion as ValorResuelto | undefined)?.valor as
    | Dissipation
    | undefined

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
      }
      const body =
        effectiveMode === 'model'
          ? {
              ...base,
              building_revision_id: effectiveRev,
              level_id: levelId || null,
              params,
            }
          : {
              ...base,
              input: detail.input_variants.length > 1 ? { variant, ...input } : input,
              demands:
                showDemands || detail.demands_required ? demands : demands.length ? demands : null,
            }
      const res = await designsApi.create(projectId, body)
      toast({
        title: 'Diseño en cola',
        description:
          effectiveMode === 'model'
            ? 'Se arma desde el modelo; los resultados aparecen abajo a medida que terminan.'
            : 'Los resultados aparecen abajo en unos segundos.',
        variant: 'success',
      })
      setOpenId(res.designs[0]?.id ?? null)
      setRefreshKey((k) => k + 1)
      document.getElementById('resultados')?.scrollIntoView({ behavior: 'smooth' })
    } catch (e) {
      setRunError(apiErrorMessage(e))
    } finally {
      setRunning(false)
    }
  }

  if (loadError)
    return (
      <PageBody>
        <Alert
          variant="danger"
          title="No se pudo abrir el módulo"
          action={
            <Link
              href={`/projects/${projectId}?tab=design`}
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

  if (!project || !detail)
    return (
      <PageBody>
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageBody>
    )

  const title = meta?.label ?? detail.element_type
  const schema = detail.input_schema[variant]
  const crumbs = quick
    ? [
        { href: '/dashboard', label: 'Inicio' },
        { href: '/quick-checks', label: 'Chequeos rápidos' },
        { label: title },
      ]
    : [
        { href: '/dashboard', label: 'Inicio' },
        { href: '/projects', label: 'Proyectos' },
        { href: `/projects/${projectId}`, label: project.code },
        { href: `/projects/${projectId}?tab=design`, label: 'Diseño' },
        { label: title },
      ]
  const blockedModel = effectiveMode === 'model' && ready?.status === 'blocked'

  return (
    <div>
      <PageHeader
        breadcrumb={<Breadcrumb items={crumbs} />}
        title={title}
        description={meta?.description ?? detail.description}
        badges={
          <>
            <Badge variant="neutral" className="font-mono">
              {detail.code} · v{detail.module_version}
            </Badge>
            <Badge variant={hasModel ? 'info' : 'neutral'}>
              {hasModel ? 'Desde el modelo o manual' : 'Entrada manual'}
            </Badge>
          </>
        }
        actions={
          quick ? (
            <>
              <Button variant="outline" size="sm" onClick={() => setCopyOpen(true)}>
                Copiar datos base de un proyecto
              </Button>
              <Link
                href={`/projects/${projectId}?tab=base`}
                className={buttonVariants({ variant: 'ghost', size: 'sm' })}
              >
                Editar datos base
              </Link>
            </>
          ) : (
            <Link
              href={`/projects/${projectId}?tab=design`}
              className={buttonVariants({ variant: 'outline', size: 'sm' })}
            >
              Panel de diseño
            </Link>
          )
        }
      />
      <PageBody>
        {/* ── Origen de los datos ─────────────────────────────── */}
        <Card>
          <CardContent className="flex flex-wrap items-end gap-4 pt-5">
            {hasModel && !quick && (
              <FormField
                id="mode"
                label="Origen de la geometría y las fuerzas"
                className="min-w-[16rem]"
              >
                <Select value={effectiveMode} onChange={(e) => setMode(e.target.value as Mode)}>
                  <option value="model" disabled={!revOptions.length}>
                    Modelo .e2k + tablas ETABS
                  </option>
                  <option value="manual">Entrada manual (chequeo individual)</option>
                </Select>
              </FormField>
            )}
            {effectiveMode === 'model' && (
              <>
                <FormField id="rev" label="Revisión del modelo" className="min-w-[16rem]">
                  <Select
                    value={effectiveRev ?? ''}
                    onChange={(e) => {
                      setRevId(e.target.value)
                      router.replace(
                        `/projects/${projectId}/design/${elementType}?rev=${e.target.value}`,
                      )
                    }}
                  >
                    {revOptions.map((o) => (
                      <option
                        key={o.revision.id}
                        value={o.revision.id}
                        disabled={o.revision.status !== 'imported'}
                      >
                        {o.label} — {revisionStatusText(o.revision.status)}
                      </option>
                    ))}
                  </Select>
                </FormField>
                <FormField id="level" label="Alcance" className="min-w-[12rem]">
                  <Select value={levelId} onChange={(e) => setLevelId(e.target.value)}>
                    <option value="">Toda la revisión</option>
                    {levels.map((l) => (
                      <option key={l.id} value={l.id}>
                        {l.name} ({l.elevation.toFixed(2)} m)
                      </option>
                    ))}
                  </Select>
                </FormField>
              </>
            )}
            <FormField
              id="diss"
              label="Disipación de energía"
              className="min-w-[14rem]"
              hint={
                ready?.dissipation_source
                  ? `Fuente: ${ready.dissipation_source}`
                  : 'Define las reglas por nivel del módulo'
              }
            >
              <Select
                value={dissipation}
                onChange={(e) => setDissipation(e.target.value as Dissipation | '')}
              >
                <option value="">
                  Del proyecto{projectDiss ? ` (${projectDiss})` : ' (DES por defecto)'}
                </option>
                {DISSIPATIONS.map((d) => (
                  <option key={d.value} value={d.value}>
                    {d.label}
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField
              id="label"
              label="Etiqueta"
              className="min-w-[12rem] flex-1"
              hint="Opcional; p. ej. «Escalera E1»"
            >
              <Input
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder={meta?.singular ?? ''}
              />
            </FormField>
            <label className="flex items-center gap-2 pb-2.5 text-fg-secondary text-sm">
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

        {hasModel && !quick && !revLoading && !revOptions.length && (
          <Alert
            variant="info"
            title="Este proyecto aún no tiene un modelo importado"
            action={
              <Link
                href={`/projects/${projectId}?tab=model`}
                className={buttonVariants({ variant: 'outline', size: 'sm' })}
              >
                Importar .e2k
              </Link>
            }
          >
            Puede verificar un elemento con entrada manual, o importar el .e2k para diseñar todos
            los elementos del modelo con las tablas de ETABS.
          </Alert>
        )}

        {settings && !hasAnyValue(settings.entrada) ? (
          <Alert
            variant="warning"
            title="El proyecto no tiene datos base de diseño"
            action={
              quick ? (
                <Button size="sm" variant="outline" onClick={() => setCopyOpen(true)}>
                  Copiar de un proyecto
                </Button>
              ) : (
                <Link
                  href={`/projects/${projectId}?tab=base`}
                  className={buttonVariants({ variant: 'outline', size: 'sm' })}
                >
                  Completar datos base
                </Link>
              )
            }
          >
            Sin datos base, los materiales, el suelo y el sismo deben digitarse en el formulario.
          </Alert>
        ) : null}

        {/* ── Datos requeridos ────────────────────────────────── */}
        <RequirementsPanel
          readiness={ready}
          catalog={detail.requirements}
          loading={readyLoading}
          hideModelRequirements={effectiveMode === 'manual'}
          context={
            effectiveMode === 'model' && revOpt
              ? `Evaluado sobre ${revOpt.label}`
              : 'Entrada manual: la geometría y las cargas se digitan abajo.'
          }
          onApplySuggestion={(s) => setParams((p) => ({ ...p, ...s }))}
        />

        {/* ── Entrada ────────────────────────────────────────── */}
        {effectiveMode === 'model' ? (
          <Card>
            <CardHeader>
              <CardTitle>Parámetros del diseño</CardTitle>
              <CardDescription>
                Lo que no venga del modelo ni de los datos base. Vacío = valor heredado o
                automático.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ParamsForm
                type={detail}
                value={params}
                onChange={setParams}
                comboNames={comboNames}
                inherited={inheritedParams}
              />
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <CardTitle>Entrada del módulo</CardTitle>
                  <CardDescription>
                    Geometría, materiales y cargas. Lo que deje vacío se toma de los datos base del
                    proyecto (si los hereda) o del valor por defecto del motor.
                  </CardDescription>
                </div>
                <div className="flex items-center gap-2">
                  {detail.input_variants.length > 1 && (
                    <Select
                      selectSize="sm"
                      aria-label="Variante de entrada"
                      value={variant}
                      onChange={(e) => {
                        setVariant(e.target.value)
                        const sch = detail.input_schema[e.target.value]
                        setInput(sch ? seedValue(sch) : {})
                        setFormKey((k) => k + 1)
                      }}
                    >
                      {detail.input_variants.map((v) => (
                        <option key={v} value={v}>
                          {v}
                        </option>
                      ))}
                    </Select>
                  )}
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => {
                      setInputJson(!inputJson)
                      setFormKey((k) => k + 1)
                    }}
                  >
                    {inputJson ? 'Ver como formulario' : 'Editar como JSON'}
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {inputJson || !schema ? (
                <JsonField
                  key={formKey}
                  id="input-json"
                  label={`input (${variant})`}
                  value={input}
                  rows={14}
                  onChange={(v) => setInput(isObj(v) ? (v as JsonObject) : {})}
                />
              ) : (
                <SchemaForm
                  key={formKey}
                  schema={schema}
                  value={input}
                  onChange={setInput}
                  idPrefix="in"
                />
              )}
            </CardContent>
          </Card>
        )}

        {effectiveMode === 'manual' && (
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>
                    Demandas por combinación{' '}
                    {!detail.demands_required && (
                      <span className="font-normal text-fg-muted text-sm">(opcional)</span>
                    )}
                  </CardTitle>
                  <CardDescription>
                    Fuerzas mayoradas por combinación (P &gt; 0 compresión; kN, kN·m). Digítelas o
                    péguelas desde la tabla de ETABS exportada a Excel.
                  </CardDescription>
                </div>
                {!detail.demands_required && (
                  <Button size="xs" variant="outline" onClick={() => setShowDemands(!showDemands)}>
                    {showDemands ? 'No enviar demandas' : 'Agregar demandas'}
                  </Button>
                )}
              </div>
            </CardHeader>
            {(showDemands || detail.demands_required) && (
              <CardContent>
                <DemandsTable
                  schema={detail.demand_schema}
                  initial={demands}
                  onChange={setDemands}
                />
              </CardContent>
            )}
          </Card>
        )}

        {runError && (
          <Alert variant="danger" title="El API rechazó la solicitud">
            {runError}
          </Alert>
        )}

        <div className="flex flex-wrap items-center justify-end gap-3">
          {blockedModel && (
            <p className="text-cc-danger-600 text-sm dark:text-cc-danger-500">
              Faltan datos obligatorios (ver «Datos requeridos»).
            </p>
          )}
          <Button
            size="lg"
            loading={running}
            disabled={blockedModel || (effectiveMode === 'model' && !effectiveRev)}
            onClick={() => void run()}
          >
            {effectiveMode === 'model' ? `Diseñar ${title.toLowerCase()}` : 'Diseñar'}
          </Button>
        </div>

        {/* ── Resultados ─────────────────────────────────────── */}
        <section id="resultados" className="space-y-3 scroll-mt-4">
          <div>
            <h2 className="font-semibold text-fg text-lg tracking-tight">Resultados</h2>
            <p className="text-fg-muted text-sm">
              Estado por elemento, verificación que gobierna, avisos, refuerzo y memoria de cálculo.
            </p>
          </div>
          <DesignResultsList
            projectId={projectId}
            elementType={elementType}
            revisionId={effectiveMode === 'model' ? effectiveRev : null}
            typeDetail={detail}
            refreshKey={refreshKey}
            openId={openId}
          />
        </section>
      </PageBody>

      <CopySettingsDialog
        open={copyOpen}
        onOpenChange={setCopyOpen}
        targetProjectId={projectId}
        onCopied={() => void loadSettings()}
      />
    </div>
  )
}
