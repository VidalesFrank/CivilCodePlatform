'use client'

import { ColumnCrossSection } from '@/components/building/ColumnCrossSection'
import { ColumnInteractionDiagram } from '@/components/building/ColumnInteractionDiagram'
import { ColumnPlanView } from '@/components/building/ColumnPlanView'
import { ColumnStackElevation } from '@/components/building/ColumnStackElevation'
import {
  ApiError,
  type ColumnDesign,
  type ColumnDesignConfig,
  type ColumnStackPublic,
  buildings as buildingsApi,
  columnDesigns as columnDesignsApi,
} from '@/lib/api'
import { ColumnIcon } from '@civilcode/icons'
import {
  Alert,
  Badge,
  Button,
  EmptyState,
  Input,
  Label,
  Select,
  buttonVariants,
  cn,
} from '@civilcode/ui'
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'

const DEFAULT_CONFIG: ColumnDesignConfig = {
  fc_mpa: 28,
  fy_mpa: 420,
  fys_mpa: 420,
  cover_mm: 40,
  ductility: 'DMO',
  rho_long_target: 0.015,
  tributary_area_m2: 20,
  levels_above: 1,
  dead_slab_kN_m2: 5,
  live_kN_m2: 2,
  use_forces: false,
  combo_gravity: [],
  combo_axial_max: [],
  combo_moment_max: [],
  group_by_stack: true,
  xy_tol_m: 0.3,
  default_b_cm: 40,
  default_h_cm: 40,
}

// ═══════════════════════════════════════════════════════════════════════════
// Panel principal
// ═══════════════════════════════════════════════════════════════════════════

export function ColumnDesignPanel({
  buildingId,
  revisionId,
}: {
  buildingId: string
  revisionId: string
}) {
  const [stacks, setStacks] = useState<ColumnStackPublic[]>([])
  const [designs, setDesigns] = useState<ColumnDesign[]>([])
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [config, setConfig] = useState<ColumnDesignConfig>(DEFAULT_CONFIG)
  const [availableCombos, setAvailableCombos] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showConfig, setShowConfig] = useState(false)

  const load = useCallback(async () => {
    try {
      const [stacksResp, ds, forcesSummary] = await Promise.all([
        buildingsApi.getColumnStacks(buildingId, revisionId),
        columnDesignsApi.list(buildingId, revisionId),
        buildingsApi.getForcesSummary(buildingId, revisionId).catch(() => null),
      ])
      setStacks(stacksResp.stacks)
      setDesigns(ds)
      if (forcesSummary?.load_cases) {
        setAvailableCombos(forcesSummary.load_cases)
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Error de red')
    } finally {
      setLoading(false)
    }
  }, [buildingId, revisionId])

  useEffect(() => {
    void load()
  }, [load])

  // Auto-select combos por keyword cuando llegan
  useEffect(() => {
    if (availableCombos.length === 0 || !config.use_forces) return
    const hasCombos =
      (config.combo_gravity?.length ?? 0) > 0 ||
      (config.combo_axial_max?.length ?? 0) > 0 ||
      (config.combo_moment_max?.length ?? 0) > 0
    if (hasCombos) return
    const autoPick = (keywords: string[]) =>
      availableCombos.filter((c) =>
        keywords.some((kw) => c.toLowerCase().includes(kw.toLowerCase())),
      )
    setConfig((prev) => ({
      ...prev,
      combo_gravity: autoPick(['1.2cm', '1.4cm', 'cm+cv', 'gravit']).slice(0, 2),
      combo_axial_max: autoPick(['env', 'sismo', 'eqx', 'eqy']).slice(0, 2),
      combo_moment_max: autoPick(['env', 'flex', 'moment']).slice(0, 2),
    }))
  }, [
    availableCombos,
    config.use_forces,
    config.combo_axial_max?.length,
    config.combo_gravity?.length,
    config.combo_moment_max?.length,
  ])

  // Polling mientras hay diseños activos
  const pollingRef = useRef<ReturnType<typeof setInterval> | null>(null)
  useEffect(() => {
    const active = designs.some((d) => d.status === 'pending' || d.status === 'running')
    if (active && !pollingRef.current) {
      pollingRef.current = setInterval(() => void load(), 1500)
    } else if (!active && pollingRef.current) {
      clearInterval(pollingRef.current)
      pollingRef.current = null
    }
    return () => {
      if (pollingRef.current) {
        clearInterval(pollingRef.current)
        pollingRef.current = null
      }
    }
  }, [designs, load])

  const toggleStack = useCallback((stackId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(stackId)) next.delete(stackId)
      else next.add(stackId)
      return next
    })
  }, [])

  const selectedStacks = useMemo(
    () => stacks.filter((s) => selectedIds.has(s.id)),
    [stacks, selectedIds],
  )

  // Stats para el hero
  const stats = useMemo(() => {
    const totalElements = stacks.reduce((sum, s) => sum + s.elements.length, 0)
    const avgStories =
      stacks.length > 0
        ? (stacks.reduce((sum, s) => sum + s.n_stories, 0) / stacks.length).toFixed(1)
        : '0'
    const completed = designs.filter((d) => d.status.startsWith('completed')).length
    const maxHeight =
      stacks.length > 0 ? Math.max(...stacks.map((s) => s.total_height_m)).toFixed(1) : '0'
    return { totalElements, avgStories, completed, maxHeight, totalStacks: stacks.length }
  }, [stacks, designs])

  // Validación del CTA
  const ctaIssue = useMemo(() => {
    if (selectedIds.size === 0) return 'Selecciona al menos un stack en la planta'
    if (config.use_forces) {
      const totalCombos =
        (config.combo_gravity?.length ?? 0) +
        (config.combo_axial_max?.length ?? 0) +
        (config.combo_moment_max?.length ?? 0)
      if (totalCombos === 0) return 'Modo envolvente activado: selecciona al menos un combo'
    }
    return null
  }, [selectedIds, config])

  async function onRunDesign() {
    if (ctaIssue) {
      setError(ctaIssue)
      return
    }
    setWorking(true)
    setError(null)
    try {
      const elementIds: string[] = []
      for (const st of selectedStacks) {
        for (const el of st.elements) elementIds.push(el.element_id)
      }
      await columnDesignsApi.create(buildingId, revisionId, {
        name: `Diseño de columnas (${selectedStacks.length} stacks)`,
        element_ids: elementIds,
        config,
      })
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Error de red')
    } finally {
      setWorking(false)
    }
  }

  if (loading) {
    return (
      <div className="space-y-3">
        <div className="cc-skeleton h-32 rounded-xl" />
        <div className="cc-skeleton h-96 rounded-xl" />
      </div>
    )
  }

  const hasForces = availableCombos.length > 0
  const hasStacks = stacks.length > 0

  return (
    <div className="space-y-6">
      {/* ── HERO premium ─────────────────────────────────────────────── */}
      <section className="cc-hero-dark cc-fade-up overflow-hidden rounded-2xl p-6 md:p-7">
        <div className="relative">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <span className="cc-hero-pill mb-2">
                <span className="cc-hero-pill-dot" />
                MÓDULO · COLUMNAS NSR-10
              </span>
              <h2 className="cc-hero-headline mt-2 text-2xl md:text-3xl">
                Flexo-compresión biaxial
                <br />
                <span className="cc-hero-gradient-text">+ despiece por stack</span>
              </h2>
              <p className="mt-2 max-w-2xl text-[13px] text-[color:var(--hero-text-muted)]">
                Agrupamiento vertical automático. Envolvente real ETABS o estimación tributaria.
                Despiece con ld, traslapo clase B y zonas de confinamiento NSR-10 C.21.6.4.
              </p>
            </div>
            {/* Mini P-M badge decorativo */}
            <PMBadge />
          </div>

          <div className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-5">
            <HeroStat label="columnas" value={stats.totalElements} />
            <HeroStat label="stacks" value={stats.totalStacks} accent="cyan" />
            <HeroStat label="pisos prom." value={stats.avgStories} />
            <HeroStat label="H máx" value={`${stats.maxHeight} m`} />
            <HeroStat label="diseños OK" value={stats.completed} accent="emerald" />
          </div>
        </div>
      </section>

      {error && (
        <Alert variant="danger" className="cc-fade-up">
          {error}
        </Alert>
      )}

      {!hasStacks && (
        <EmptyState
          className="cc-fade-up"
          size="sm"
          icon={<ColumnIcon />}
          title="Sin columnas en esta revisión"
          description="Importa el modelo E2K/XLSX primero para poder diseñar columnas."
        />
      )}

      {hasStacks && (
        <>
          {/* ── STEP 1: planta ──────────────────────────────────────────── */}
          <section className="cc-fade-up" style={{ animationDelay: '0.05s' }}>
            <StepLabel index={1} title="Selecciona stacks en planta" />
            <div className="mt-2 rounded-xl border border-line bg-surface p-3">
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span className="cc-label-mono text-[10px]">
                    {stats.totalStacks} stacks disponibles
                  </span>
                  {selectedIds.size > 0 && (
                    <Badge variant="info">{selectedIds.size} seleccionados</Badge>
                  )}
                </div>
                <div className="flex gap-1.5">
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => setSelectedIds(new Set(stacks.map((s) => s.id)))}
                  >
                    Todos
                  </Button>
                  <Button size="xs" variant="ghost" onClick={() => setSelectedIds(new Set())}>
                    Ninguno
                  </Button>
                </div>
              </div>
              <ColumnPlanView
                stacks={stacks}
                selectedIds={selectedIds}
                onToggle={toggleStack}
                height={420}
              />
            </div>
          </section>

          {/* ── STEP 2: demandas ────────────────────────────────────────── */}
          <section className="cc-fade-up" style={{ animationDelay: '0.1s' }}>
            <StepLabel index={2} title="Demandas" />
            <div className="mt-2 rounded-xl border border-cc-cyan-500/25 bg-surface p-4">
              <label className="flex cursor-pointer items-center gap-3 text-sm">
                <input
                  type="checkbox"
                  checked={config.use_forces ?? false}
                  onChange={(e) => setConfig({ ...config, use_forces: e.target.checked })}
                  className="h-5 w-5 accent-cc-cyan-600"
                />
                <span className="font-semibold text-fg">Usar demandas reales de ETABS</span>
                <span className="cc-label-mono text-[10px] text-fg-muted">
                  (envolvente P-M-V por combo)
                </span>
                {!hasForces && config.use_forces && (
                  <Badge variant="warning">Sin element_forces · caerá a proxy</Badge>
                )}
              </label>

              {config.use_forces && hasForces && (
                <div className="mt-4 grid gap-3 md:grid-cols-3">
                  <ComboMultiSelect
                    label="▲ Gravitacional"
                    helper="Peso propio + muerta + viva"
                    combos={availableCombos}
                    value={config.combo_gravity ?? []}
                    onChange={(v) => setConfig({ ...config, combo_gravity: v })}
                  />
                  <ComboMultiSelect
                    label="● Axial máximo"
                    helper="Combinación crítica con sismo"
                    combos={availableCombos}
                    value={config.combo_axial_max ?? []}
                    onChange={(v) => setConfig({ ...config, combo_axial_max: v })}
                  />
                  <ComboMultiSelect
                    label="◆ Momento máximo"
                    helper="Envolvente de flexión"
                    combos={availableCombos}
                    value={config.combo_moment_max ?? []}
                    onChange={(v) => setConfig({ ...config, combo_moment_max: v })}
                  />
                </div>
              )}
              {!config.use_forces && (
                <p className="mt-3 text-fg-secondary text-xs">
                  <span className="cc-label-mono text-[10px]">MODO TRIBUTARIA ·</span> Pu estimado
                  por área aferente × niveles encima × cargas. Útil para predimensionado rápido sin
                  análisis previo.
                </p>
              )}
            </div>
          </section>

          {/* ── STEP 3: Parámetros ──────────────────────────────────────── */}
          <section className="cc-fade-up" style={{ animationDelay: '0.15s' }}>
            <StepLabel index={3} title="Parámetros de diseño" />
            <div className="mt-2 flex items-center gap-2">
              <Button
                size="xs"
                variant="outline"
                onClick={() => setShowConfig(!showConfig)}
                aria-expanded={showConfig}
              >
                {showConfig ? '▲ Ocultar' : '▼ Mostrar'} parámetros
              </Button>
              <span className="text-fg-muted text-xs">
                <span className="font-mono">f'c {config.fc_mpa}</span> ·{' '}
                <span className="font-mono">fy {config.fy_mpa}</span> ·{' '}
                <span className="font-mono">{config.ductility}</span> · recubr.{' '}
                <span className="font-mono">{config.cover_mm}</span>mm
              </span>
            </div>

            {showConfig && (
              <div className="cc-fade-up mt-3 grid gap-3 rounded-xl border border-line bg-surface p-4 md:grid-cols-4">
                <ConfigField
                  label="f'c (MPa)"
                  value={config.fc_mpa}
                  onChange={(v) => setConfig({ ...config, fc_mpa: v })}
                />
                <ConfigField
                  label="fy (MPa)"
                  value={config.fy_mpa}
                  onChange={(v) => setConfig({ ...config, fy_mpa: v })}
                />
                <ConfigField
                  label="Recubrimiento (mm)"
                  value={config.cover_mm}
                  onChange={(v) => setConfig({ ...config, cover_mm: v })}
                />
                <div>
                  <Label htmlFor="col-duct" className="text-xs">
                    Ductilidad
                  </Label>
                  <Select
                    id="col-duct"
                    value={config.ductility}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        ductility: e.target.value as ColumnDesignConfig['ductility'],
                      })
                    }
                    className="mt-1"
                  >
                    <option value="DMO">DMO</option>
                    <option value="DES">DES</option>
                    <option value="Ninguna">Ninguna</option>
                  </Select>
                </div>
                {!config.use_forces && (
                  <>
                    <ConfigField
                      label="Área aferente (m²)"
                      value={config.tributary_area_m2}
                      onChange={(v) => setConfig({ ...config, tributary_area_m2: v })}
                    />
                    <ConfigField
                      label="Niveles encima"
                      value={config.levels_above}
                      step={1}
                      onChange={(v) => setConfig({ ...config, levels_above: v })}
                    />
                    <ConfigField
                      label="CM losa (kN/m²)"
                      value={config.dead_slab_kN_m2}
                      onChange={(v) => setConfig({ ...config, dead_slab_kN_m2: v })}
                    />
                    <ConfigField
                      label="CV (kN/m²)"
                      value={config.live_kN_m2}
                      onChange={(v) => setConfig({ ...config, live_kN_m2: v })}
                    />
                  </>
                )}
                <ConfigField
                  label="Tol. XY stack (m)"
                  value={config.xy_tol_m ?? 0.3}
                  step={0.05}
                  onChange={(v) => setConfig({ ...config, xy_tol_m: v })}
                />
                <ConfigField
                  label="b default (cm)"
                  value={config.default_b_cm ?? 40}
                  step={5}
                  onChange={(v) => setConfig({ ...config, default_b_cm: v })}
                />
                <ConfigField
                  label="h default (cm)"
                  value={config.default_h_cm ?? 40}
                  step={5}
                  onChange={(v) => setConfig({ ...config, default_h_cm: v })}
                />
              </div>
            )}
          </section>

          {/* ── STEP 4: CTA ────────────────────────────────────────────── */}
          <section className="cc-fade-up" style={{ animationDelay: '0.2s' }}>
            <div className="flex flex-col gap-2">
              <Button
                size="lg"
                className="w-full"
                onClick={onRunDesign}
                disabled={ctaIssue !== null}
                loading={working}
              >
                {working ? (
                  'Diseñando…'
                ) : (
                  <>
                    <svg
                      aria-hidden="true"
                      width="16"
                      height="16"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <path d="M12 2v10l6 3M12 2v10L6 15" />
                      <circle cx="12" cy="18" r="4" />
                    </svg>
                    Diseñar {selectedIds.size} stack{selectedIds.size === 1 ? '' : 's'}
                  </>
                )}
              </Button>
              {ctaIssue && (
                <p className="text-center text-cc-warn-700 text-xs dark:text-cc-warn-500">
                  ⚠ {ctaIssue}
                </p>
              )}
            </div>
          </section>

          {/* ── Resultados ─────────────────────────────────────────────── */}
          <section className="cc-fade-up" style={{ animationDelay: '0.25s' }}>
            <div className="mb-3 flex items-center justify-between">
              <h3 className="cc-label-mono text-fg-secondary text-xs">
                Diseños ({designs.length})
              </h3>
              {designs.some((d) => d.status === 'pending' || d.status === 'running') && (
                <Badge variant="info">● corriendo</Badge>
              )}
            </div>
            {designs.length === 0 ? (
              <EmptyState
                size="sm"
                title="Aún no hay diseños"
                description='Selecciona stacks en la planta y presiona "Diseñar".'
              />
            ) : (
              <ul className="space-y-3">
                {designs.map((d, i) => (
                  <ColumnDesignItem key={d.id} design={d} delay={i * 0.05} />
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
// Helpers de layout
// ═══════════════════════════════════════════════════════════════════════════

function HeroStat({
  label,
  value,
  accent = 'default',
}: {
  label: string
  value: number | string
  accent?: 'default' | 'cyan' | 'emerald'
}) {
  const accentClass =
    accent === 'cyan'
      ? 'text-cc-cyan-300'
      : accent === 'emerald'
        ? 'text-cc-success-500'
        : 'text-white'
  return (
    <div className="rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2 backdrop-blur">
      <p className="cc-label-mono text-[9.5px] text-[color:var(--hero-text-muted)]">{label}</p>
      <p className={`font-semibold text-xl ${accentClass}`}>{value}</p>
    </div>
  )
}

function StepLabel({ index, title }: { index: number; title: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-cc-cyan-500 to-cc-blue-600 font-mono text-[11px] text-white shadow-cc-cyan-500/30 shadow-lg">
        {index}
      </span>
      <span className="cc-label-mono text-fg-secondary text-xs">{title}</span>
    </div>
  )
}

function ConfigField({
  label,
  value,
  onChange,
  step = 0.1,
}: {
  label: string
  value: number
  onChange: (v: number) => void
  step?: number
}) {
  const id = useId()
  return (
    <div>
      <Label htmlFor={id} className="text-xs">
        {label}
      </Label>
      <Input
        id={id}
        type="number"
        step={step}
        value={value}
        onChange={(e) => {
          const n = Number(e.target.value)
          if (Number.isFinite(n)) onChange(n)
        }}
        className="mt-1"
      />
    </div>
  )
}

function ComboMultiSelect({
  label,
  helper,
  combos,
  value,
  onChange,
}: {
  label: string
  helper?: string
  combos: string[]
  value: string[]
  onChange: (v: string[]) => void
}) {
  const toggle = (c: string) => {
    if (value.includes(c)) onChange(value.filter((x) => x !== c))
    else onChange([...value, c])
  }
  return (
    <fieldset>
      <legend className="font-medium text-fg-secondary text-xs">{label}</legend>
      {helper && <p className="mt-0.5 text-[10px] text-fg-muted">{helper}</p>}
      <div className="mt-1.5 flex flex-wrap gap-1">
        {combos.map((c) => {
          const sel = value.includes(c)
          return (
            <button
              key={c}
              type="button"
              aria-pressed={sel}
              onClick={() => toggle(c)}
              className={cn(
                'rounded-full border px-2 py-0.5 font-mono text-[10px] transition-colors',
                sel
                  ? 'border-transparent bg-gradient-to-r from-cc-cyan-500 to-cc-blue-600 text-white'
                  : 'border-line-strong bg-surface text-fg-secondary hover:border-cc-cyan-500/60 hover:bg-cc-cyan-500/10',
              )}
            >
              {c}
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}

function PMBadge() {
  // Mini decoración P-M para el hero
  return (
    <svg
      aria-hidden="true"
      width="110"
      height="86"
      viewBox="0 0 110 86"
      className="hidden md:block"
    >
      <defs>
        <linearGradient id="heroGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#22d3ee" stopOpacity={0.8} />
          <stop offset="1" stopColor="#6366f1" stopOpacity={0.5} />
        </linearGradient>
      </defs>
      <path
        d="M 12 10 Q 12 10, 42 14 Q 70 22, 92 38 Q 100 50, 102 76 L 12 76 Z"
        fill="url(#heroGrad)"
        opacity="0.25"
      />
      <path
        d="M 12 10 Q 12 10, 42 14 Q 70 22, 92 38 Q 100 50, 102 76"
        fill="none"
        stroke="#22d3ee"
        strokeWidth="1.5"
      />
      <circle cx="52" cy="46" r="4" fill="#10b981" />
      <circle
        cx="52"
        cy="46"
        r="8"
        fill="none"
        stroke="#10b981"
        strokeOpacity="0.3"
        strokeWidth="1"
      />
      <text x="10" y="8" fontSize="8" fill="#94a3b8" fontFamily="var(--font-mono)">
        P
      </text>
      <text x="100" y="84" fontSize="8" fill="#94a3b8" fontFamily="var(--font-mono)">
        M
      </text>
    </svg>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
// Item de diseño (card expandible premium)
// ═══════════════════════════════════════════════════════════════════════════

type ColumnStackResult = {
  stack_id: string
  tag?: string
  ok: boolean
  mode?: string
  xy?: [number, number]
  z_bottom?: number
  z_top?: number
  total_height_m?: number
  n_stories?: number
  section_names?: string[]
  section_name?: string
  geom?: { b_cm: number; h_cm: number; ag_cm2: number; length_m?: number }
  demands?: { Pu_kN: number; Mux_kNm: number; Muy_kNm: number; Vu_kN: number }
  demands_worst?: { Pu_kN: number; Mux_kNm: number; Muy_kNm: number; Vu_kN: number }
  elements?: unknown[]
  longitudinal?: {
    bar: string
    n: number
    as_prov_cm2: number
    as_required_cm2?: number
    rho_prov: number
  }
  capacity?: {
    phi_Pn_max_kN: number
    phi_Mnx_kNm: number
    phi_Mny_kNm: number
    axial_utilization: number
    bresler: number | null
  }
  shear?: {
    phi_Vc_kN: number
    phi_Vn_kN: number
    stirrup: { bar: string; s_conf_mm: number; s_gen_mm: number; lo_mm: number }
  }
  layout?: {
    ld_compression_mm: number
    lap_class_B_mm: number
    stirrup_bands: Array<{
      kind: 'confined_bottom' | 'confined_top' | 'general'
      z_start_m: number
      z_end_m: number
      spacing_mm: number
      bar: string
    }>
    commercial_pieces: Array<{
      bar: string
      position_label: string
      z_start_m: number
      z_end_m: number
      piece_length_m: number
      splice_top: boolean
    }>
    bars_positions: Array<{
      bar: string
      position_label: string
      x_cm: number
      y_cm: number
    }>
    weight_total_kg: number
    weight_long_kg: number
    weight_stirrup_kg: number
  }
  warnings?: string[]
  error?: string
}

type ColumnDesignSummary = {
  ok: boolean
  mode: 'tributary' | 'envelope'
  n_elements: number
  n_stacks?: number
  n_stacks_ok?: number
  n_elements_ok?: number
  total_warnings: number
  stacks?: ColumnStackResult[]
  columns?: ColumnStackResult[]
}

function ColumnDesignItem({ design, delay = 0 }: { design: ColumnDesign; delay?: number }) {
  const [expanded, setExpanded] = useState(false)
  const summary = (design.result_summary ?? null) as ColumnDesignSummary | null
  const canExpand = design.status.startsWith('completed') && summary !== null

  const statusInfo:
    | { color: string; dot: string; label: string }
    | { color: string; dot: string; label: string } = {
    completed: {
      color: 'bg-cc-success-500/10 text-cc-success-700 dark:text-cc-success-500',
      dot: 'bg-cc-success-500',
      label: 'COMPLETADO',
    },
    completed_with_warnings: {
      color: 'bg-cc-warn-500/10 text-cc-warn-700 dark:text-cc-warn-500',
      dot: 'bg-cc-warn-500',
      label: 'CON ADVERTENCIAS',
    },
    failed: {
      color: 'bg-cc-danger-500/10 text-cc-danger-700 dark:text-cc-danger-500',
      dot: 'bg-cc-danger-500',
      label: 'FALLÓ',
    },
    running: {
      color: 'bg-cc-cyan-500/10 text-cc-cyan-700 dark:text-cc-cyan-300',
      dot: 'bg-cc-cyan-500 animate-pulse',
      label: 'CORRIENDO',
    },
    pending: {
      color: 'bg-surface-2 text-fg-secondary',
      dot: 'bg-cc-neutral-500 animate-pulse',
      label: 'PENDIENTE',
    },
  }[design.status] ?? {
    color: 'bg-surface-2 text-fg-secondary',
    dot: 'bg-cc-neutral-500',
    label: design.status.toUpperCase(),
  }

  const dt = (iso: string | null) =>
    iso ? new Date(iso).toLocaleString('es-CO', { hour12: false }) : '—'

  const totalWeight = summary
    ? (summary.stacks ?? summary.columns ?? []).reduce(
        (s, r) => s + (r.layout?.weight_total_kg ?? 0),
        0,
      )
    : 0

  return (
    <li
      className="cc-fade-up overflow-hidden rounded-xl border border-line bg-surface"
      style={{ animationDelay: `${delay}s` }}
    >
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 cc-label-mono text-[10px] ${statusInfo.color}`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${statusInfo.dot}`} />
              {statusInfo.label}
            </span>
            {summary && (
              <Badge variant="info">
                {summary.mode === 'envelope' ? 'ENVOLVENTE' : 'TRIBUTARIA'}
              </Badge>
            )}
            {totalWeight > 0 && <Badge variant="info">{totalWeight.toFixed(0)} kg acero</Badge>}
          </div>
          <p className="mt-1 font-medium text-fg text-sm">{design.name}</p>
          <p className="text-fg-muted text-xs">
            {dt(design.created_at)} ·{' '}
            <span className="font-mono">{design.element_ids.length} columnas</span>
            {summary?.n_stacks != null && (
              <>
                {' · '}
                <span className="font-mono">{summary.n_stacks} stacks</span>
              </>
            )}
            {' · '}f'c <span className="font-mono">{design.config.fc_mpa}</span> MPa
          </p>
        </div>
        {canExpand && (
          <div className="flex items-center gap-1.5">
            <a
              href={columnDesignsApi.dxfUrl(design.id)}
              target="_blank"
              rel="noopener noreferrer"
              className={buttonVariants({ variant: 'outline', size: 'xs' })}
              title="Descargar DXF del despiece"
            >
              <svg
                aria-hidden="true"
                width="12"
                height="12"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3" />
              </svg>
              DXF
            </a>
            <a
              href={columnDesignsApi.pdfUrl(design.id)}
              target="_blank"
              rel="noopener noreferrer"
              className={buttonVariants({ variant: 'outline', size: 'xs' })}
              title="Descargar memoria PDF"
            >
              <svg
                aria-hidden="true"
                width="12"
                height="12"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z M14 2v6h6 M10 13h4 M10 17h4" />
              </svg>
              PDF
            </a>
            <Button
              size="xs"
              variant="ghost"
              onClick={() => setExpanded(!expanded)}
              aria-expanded={expanded}
            >
              {expanded ? '▲ Ocultar' : '▼ Ver detalle'}
            </Button>
          </div>
        )}
      </div>

      {design.status === 'failed' && design.log && (
        <pre className="mx-4 mb-3 max-h-40 overflow-auto rounded-lg border border-cc-danger-500/30 bg-cc-danger-500/8 px-2 py-1 text-cc-danger-700 text-xs dark:text-cc-danger-500">
          {design.log}
        </pre>
      )}

      {expanded && summary && (
        <div className="border-line border-t bg-surface-2 px-4 py-4">
          <ColumnSummaryView summary={summary} ductility={design.config.ductility} />
        </div>
      )}
    </li>
  )
}

function ColumnSummaryView({
  summary,
  ductility,
}: {
  summary: ColumnDesignSummary
  ductility: ColumnDesignConfig['ductility']
}) {
  const results = (summary.mode === 'envelope' ? summary.stacks : summary.columns) ?? []
  const totalWeight = results.reduce((s, r) => s + (r.layout?.weight_total_kg ?? 0), 0)
  return (
    <div className="space-y-3">
      <div className="grid gap-2 md:grid-cols-4">
        <HeroMiniStat
          label={summary.mode === 'envelope' ? 'stacks' : 'columnas'}
          value={summary.n_stacks ?? summary.n_elements}
          color="cyan"
        />
        <HeroMiniStat
          label="OK (sin warnings)"
          value={`${summary.n_stacks_ok ?? summary.n_elements_ok ?? 0} / ${
            summary.n_stacks ?? summary.n_elements
          }`}
          color="emerald"
        />
        <HeroMiniStat
          label="warnings"
          value={summary.total_warnings}
          color={summary.total_warnings > 0 ? 'amber' : 'slate'}
        />
        <HeroMiniStat label="acero total" value={`${totalWeight.toFixed(0)} kg`} color="violet" />
      </div>

      <ul className="space-y-2">
        {results.map((r, i) => (
          <ColumnStackCard
            key={r.stack_id}
            result={r}
            ductility={ductility}
            mode={summary.mode}
            delay={i * 0.03}
          />
        ))}
      </ul>
    </div>
  )
}

function HeroMiniStat({
  label,
  value,
  color,
}: {
  label: string
  value: string | number
  color: 'cyan' | 'emerald' | 'amber' | 'slate' | 'violet'
}) {
  const colorMap = {
    cyan: 'border-cc-cyan-500/30 bg-cc-cyan-500/8 text-cc-cyan-700 dark:text-cc-cyan-300',
    emerald:
      'border-cc-success-500/30 bg-cc-success-500/8 text-cc-success-700 dark:text-cc-success-500',
    amber: 'border-cc-warn-500/35 bg-cc-warn-500/10 text-cc-warn-700 dark:text-cc-warn-500',
    slate: 'border-line bg-surface text-fg-secondary',
    violet: 'border-cc-blue-500/30 bg-cc-blue-500/8 text-cc-blue-700 dark:text-cc-blue-400',
  }
  return (
    <div className={`rounded-lg border px-3 py-2 ${colorMap[color]}`}>
      <p className="cc-label-mono text-[9.5px] opacity-70">{label}</p>
      <p className="mt-0.5 font-semibold text-base">{value}</p>
    </div>
  )
}

function ColumnStackCard({
  result,
  ductility,
  mode,
  delay = 0,
}: {
  result: ColumnStackResult
  ductility: ColumnDesignConfig['ductility']
  mode: 'tributary' | 'envelope'
  delay?: number
}) {
  const [open, setOpen] = useState(false)
  const bCm = result.geom?.b_cm ?? 40
  const hCm = result.geom?.h_cm ?? 40
  const warningCount = result.warnings?.length ?? 0
  const bresler = result.capacity?.bresler ?? null
  const util = result.capacity?.axial_utilization ?? null
  const demands = result.demands_worst ?? result.demands

  const storyHeights = useMemo(() => {
    if (!result.elements || !Array.isArray(result.elements)) return []
    return (result.elements as Array<{ length_m?: number }>)
      .map((e) => e.length_m ?? 0)
      .filter((v) => v > 0)
  }, [result.elements])

  const storyLabels = useMemo(() => {
    if (!result.elements || !Array.isArray(result.elements)) return []
    return (result.elements as Array<{ level_name?: string | null }>).map(
      (e, i) => e.level_name ?? `L${i + 1}`,
    )
  }, [result.elements])

  const hasCritical = (util != null && util > 1) || (bresler != null && bresler > 1)

  return (
    <li
      className="cc-fade-up overflow-hidden rounded-xl border border-line bg-surface transition-colors"
      style={{ animationDelay: `${delay}s` }}
    >
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="group flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-surface-2"
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="cc-label-mono rounded bg-gradient-to-br from-cc-cyan-500 to-cc-blue-600 px-2 py-0.5 text-white">
            {result.stack_id || result.tag}
          </span>
          {result.n_stories != null && (
            <Badge variant="info">
              {result.n_stories} pisos · {result.total_height_m?.toFixed(1)} m
            </Badge>
          )}
          <Badge variant="info">
            {bCm}×{hCm} cm
          </Badge>
          {result.longitudinal && (
            <Badge variant="success">
              <span className="font-mono">
                {result.longitudinal.n}
                {result.longitudinal.bar}
              </span>{' '}
              · ρ=
              {(result.longitudinal.rho_prov * 100).toFixed(2)}%
            </Badge>
          )}
          {util != null && (
            <Badge variant={util > 1 ? 'warning' : 'success'}>P-util {util.toFixed(2)}</Badge>
          )}
          {bresler != null && (
            <Badge variant={bresler > 1 ? 'warning' : 'success'}>
              Bresler {bresler.toFixed(2)}
            </Badge>
          )}
          {warningCount > 0 && <Badge variant="warning">⚠ {warningCount}</Badge>}
          {hasCritical && (
            <span className="cc-label-mono rounded bg-cc-danger-500/10 px-1.5 py-0.5 text-[9px] text-cc-danger-700 dark:text-cc-danger-500">
              CRÍTICO
            </span>
          )}
        </div>
        <span className="font-mono text-fg-subtle text-xs transition-transform group-hover:text-fg-secondary">
          {open ? '▲' : '▼'}
        </span>
      </button>

      {open && (
        <div className="space-y-4 border-line border-t bg-surface-2 px-4 py-4">
          {result.error && (
            <Alert variant="danger" className="text-xs">
              {result.error}
            </Alert>
          )}
          {result.warnings && result.warnings.length > 0 && (
            <ul className="space-y-1">
              {result.warnings.map((w, i) => (
                <li
                  // biome-ignore lint/suspicious/noArrayIndexKey: advertencias de texto, pueden repetirse
                  key={`${i}-${w}`}
                  className="rounded-md border border-cc-warn-500/30 bg-cc-warn-500/10 px-3 py-1.5 text-cc-warn-700 text-xs dark:text-cc-warn-500"
                >
                  ⚠ {w}
                </li>
              ))}
            </ul>
          )}

          {/* Demandas + capacidades */}
          {demands && (
            <div className="grid gap-2 md:grid-cols-4">
              <MiniCard label="Pu máx" value={`${demands.Pu_kN.toFixed(0)} kN`} />
              <MiniCard label="Mux máx" value={`${demands.Mux_kNm.toFixed(0)} kN·m`} />
              <MiniCard label="Muy máx" value={`${demands.Muy_kNm.toFixed(0)} kN·m`} />
              <MiniCard label="Vu máx" value={`${demands.Vu_kN.toFixed(0)} kN`} />
            </div>
          )}
          {result.capacity && (
            <div className="grid gap-2 md:grid-cols-4">
              <MiniCard
                label="φPn_max"
                value={`${result.capacity.phi_Pn_max_kN.toFixed(0)} kN`}
                accent="cyan"
              />
              <MiniCard
                label="φMnx"
                value={`${result.capacity.phi_Mnx_kNm.toFixed(0)} kN·m`}
                accent="cyan"
              />
              <MiniCard
                label="φMny"
                value={`${result.capacity.phi_Mny_kNm.toFixed(0)} kN·m`}
                accent="cyan"
              />
              <MiniCard
                label="φVn"
                value={`${result.shear?.phi_Vn_kN.toFixed(0)} kN`}
                accent="cyan"
              />
            </div>
          )}

          {/* Diagrama P-M + sección */}
          {result.capacity && result.longitudinal && demands && (
            <div className="rounded-xl border border-line bg-surface p-4">
              <div className="mb-2 flex items-center justify-between">
                <h4 className="cc-label-mono text-fg-secondary text-xs">Verificación P-M</h4>
                <span className="cc-label-mono text-[10px] text-fg-muted">
                  P-util {util?.toFixed(2)} · Bresler {bresler?.toFixed(2)}
                </span>
              </div>
              <ColumnInteractionDiagram
                phiPnMaxKN={result.capacity.phi_Pn_max_kN}
                phiMnxKNm={result.capacity.phi_Mnx_kNm}
                phiMnyKNm={result.capacity.phi_Mny_kNm}
                puKN={demands.Pu_kN}
                muxKNm={demands.Mux_kNm}
                muyKNm={demands.Muy_kNm}
                asTotalCm2={result.longitudinal.as_prov_cm2}
                fyMpa={420}
                size={310}
                axis="both"
              />
            </div>
          )}

          {/* Alzado + sección */}
          {result.layout && mode === 'envelope' && storyHeights.length > 0 && (
            <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
              <ColumnStackElevation
                stackId={result.stack_id}
                totalHeightM={result.total_height_m ?? storyHeights.reduce((a, b) => a + b, 0)}
                bCm={bCm}
                hCm={hCm}
                storyHeightsM={storyHeights}
                storyLabels={storyLabels}
                continuousBar={result.longitudinal?.bar ?? '#5'}
                continuousCount={result.longitudinal?.n ?? 4}
                stirrupBands={result.layout.stirrup_bands}
                commercialPieces={result.layout.commercial_pieces}
                height={520}
              />
              <div className="flex flex-col items-center gap-3 rounded-xl border border-line bg-surface p-4">
                <ColumnCrossSection
                  bCm={bCm}
                  hCm={hCm}
                  bars={result.layout.bars_positions}
                  ductility={ductility === 'Ninguna' ? 'DMO' : ductility}
                  label="Sección transversal"
                  size={240}
                />
                <ul className="w-full space-y-1.5 text-xs">
                  <StatRow
                    label="ld compresión"
                    value={`${result.layout.ld_compression_mm.toFixed(0)} mm`}
                  />
                  <StatRow
                    label="Traslapo B"
                    value={`${result.layout.lap_class_B_mm.toFixed(0)} mm`}
                  />
                  <StatRow
                    label="Peso total"
                    value={`${result.layout.weight_total_kg.toFixed(0)} kg`}
                  />
                </ul>
              </div>
            </div>
          )}
          {result.layout && mode === 'tributary' && (
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="flex justify-center rounded-xl border border-line bg-surface p-4">
                <ColumnCrossSection
                  bCm={bCm}
                  hCm={hCm}
                  bars={result.layout.bars_positions}
                  ductility={ductility === 'Ninguna' ? 'DMO' : ductility}
                  size={280}
                />
              </div>
              <div className="rounded-xl border border-line bg-surface p-4">
                <h4 className="cc-label-mono mb-2 text-fg-secondary text-xs">Despiece</h4>
                <ul className="space-y-1.5 text-xs">
                  <StatRow
                    label="ld compresión (C.12.3)"
                    value={`${result.layout.ld_compression_mm.toFixed(0)} mm`}
                  />
                  <StatRow
                    label="Traslapo clase B (C.12.15)"
                    value={`${result.layout.lap_class_B_mm.toFixed(0)} mm`}
                  />
                  <StatRow
                    label="Barras longitudinales"
                    value={`${result.layout.weight_long_kg.toFixed(0)} kg`}
                  />
                  <StatRow
                    label="Estribos"
                    value={`${result.layout.weight_stirrup_kg.toFixed(0)} kg`}
                  />
                  <StatRow
                    label="Peso TOTAL"
                    value={`${result.layout.weight_total_kg.toFixed(0)} kg`}
                    highlight
                  />
                </ul>
              </div>
            </div>
          )}

          {/* Estribos resumen */}
          {result.shear && (
            <div className="rounded-xl border border-line bg-surface px-4 py-3 text-xs">
              <span className="cc-label-mono text-fg-secondary">Estribos · NSR-10 C.21.6.4:</span>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <Badge variant="info">
                  <span className="font-mono">{result.shear.stirrup.bar}</span>
                </Badge>
                <Badge variant="info">
                  confinado{' '}
                  <span className="font-mono">s = {result.shear.stirrup.s_conf_mm} mm</span>
                </Badge>
                <Badge variant="info">
                  general <span className="font-mono">s = {result.shear.stirrup.s_gen_mm} mm</span>
                </Badge>
                <Badge variant="info">
                  lo = <span className="font-mono">{result.shear.stirrup.lo_mm} mm</span>
                </Badge>
              </div>
            </div>
          )}
        </div>
      )}
    </li>
  )
}

function MiniCard({
  label,
  value,
  accent = 'default',
}: {
  label: string
  value: string
  accent?: 'default' | 'cyan'
}) {
  const bg = accent === 'cyan' ? 'bg-cc-cyan-500/8' : 'bg-surface-2'
  return (
    <div className={`rounded-lg px-3 py-2 ${bg}`}>
      <p className="cc-label-mono text-[9.5px] text-fg-muted">{label}</p>
      <p className="mt-0.5 font-mono font-semibold text-fg text-sm">{value}</p>
    </div>
  )
}

function StatRow({
  label,
  value,
  highlight = false,
}: {
  label: string
  value: string
  highlight?: boolean
}) {
  return (
    <li
      className={`flex items-center justify-between gap-2 ${
        highlight ? 'mt-1 rounded bg-cc-cyan-500/10 px-2 py-1 font-semibold' : ''
      }`}
    >
      <span className="text-fg-muted">{label}</span>
      <span className="font-mono text-fg">{value}</span>
    </li>
  )
}
