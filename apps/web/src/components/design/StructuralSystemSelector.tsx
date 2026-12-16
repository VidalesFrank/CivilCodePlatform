'use client'

import {
  type Dissipation,
  type FactorOption,
  type SeismicZone,
  type StructuralFamily,
  type StructuralMaterial,
  type StructuralSystem,
  apiErrorMessage,
  reference as referenceApi,
} from '@/lib/api'
import { Alert, Badge, FormField, Select, Skeleton } from '@civilcode/ui'
import { useEffect, useMemo, useState } from 'react'

/**
 * Selector del sistema estructural NSR-10 Título A con cálculo en vivo de R.
 *
 * Carga el catálogo de `/reference/structural-systems` y presenta tres filtros
 * en cascada (material → disipación → sistema) + los tres factores
 * (φₐ/φₚ/φᵣ) como opciones discretas de A.3.3. Muestra R₀ del sistema y
 * R = R₀·φₐ·φₚ·φᵣ en vivo. Advierte si el sistema no se permite en la zona
 * de amenaza del proyecto.
 */

export interface StructuralSystemValue {
  sistema_id: string | null
  phi_a: number | null
  phi_p: number | null
  phi_r: number | null
}

export interface StructuralSystemSelectorProps {
  value: StructuralSystemValue
  onChange: (next: StructuralSystemValue) => void
  /** Zona de amenaza actual del proyecto para validar la selección. */
  zona?: SeismicZone | null
  /** Si viene disipación resuelta externamente (p. ej. heredada), la precarga. */
  dissipationHint?: Dissipation | null
  disabled?: boolean
}

const MATERIAL_LABELS: Record<StructuralMaterial, string> = {
  concreto_reforzado: 'Concreto reforzado',
  mamposteria: 'Mampostería',
  acero_estructural: 'Acero estructural',
  madera: 'Madera',
}

const FAMILY_LABELS: Record<StructuralFamily, string> = {
  porticos: 'Pórticos resistentes a momentos',
  muros_carga: 'Muros de carga',
  combinado: 'Sistema combinado',
  dual: 'Sistema dual',
}

export function StructuralSystemSelector({
  value,
  onChange,
  zona,
  dissipationHint,
  disabled,
}: StructuralSystemSelectorProps) {
  const [catalog, setCatalog] = useState<StructuralSystem[]>([])
  const [phiAOptions, setPhiAOptions] = useState<FactorOption[]>([])
  const [phiPOptions, setPhiPOptions] = useState<FactorOption[]>([])
  const [phiROptions, setPhiROptions] = useState<FactorOption[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [material, setMaterial] = useState<StructuralMaterial | ''>('concreto_reforzado')
  const [disipacion, setDisipacion] = useState<Dissipation | ''>(dissipationHint ?? '')

  useEffect(() => {
    let alive = true
    setLoading(true)
    referenceApi
      .structuralSystems()
      .then((res) => {
        if (!alive) return
        setCatalog(res.systems)
        setPhiAOptions(res.phi_a_options)
        setPhiPOptions(res.phi_p_options)
        setPhiROptions(res.phi_r_options)
        setError(null)
      })
      .catch((e) => alive && setError(apiErrorMessage(e)))
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [])

  // Si el usuario ya tiene un sistema seleccionado, precargar material + disipación.
  useEffect(() => {
    if (!value.sistema_id || catalog.length === 0) return
    const s = catalog.find((x) => x.id === value.sistema_id)
    if (s) {
      setMaterial(s.material)
      setDisipacion(s.disipacion)
    }
  }, [value.sistema_id, catalog])

  const filteredSystems = useMemo(() => {
    return catalog.filter(
      (s) => (!material || s.material === material) && (!disipacion || s.disipacion === disipacion),
    )
  }, [catalog, material, disipacion])

  const currentSystem = catalog.find((s) => s.id === value.sistema_id) ?? null

  // R = R0·φa·φp·φr
  const R = useMemo(() => {
    if (!currentSystem) return null
    const a = value.phi_a ?? 1.0
    const p = value.phi_p ?? 1.0
    const r = value.phi_r ?? 1.0
    return Math.round(currentSystem.R0 * a * p * r * 1000) / 1000
  }, [currentSystem, value.phi_a, value.phi_p, value.phi_r])

  const zonaWarning =
    zona && currentSystem && !currentSystem.zonas_permitidas.includes(zona)
      ? `${currentSystem.descripcion} no se permite en zona de amenaza '${zona}'; sólo en ${currentSystem.zonas_permitidas.join(', ')}.`
      : null

  const materials = Array.from(new Set(catalog.map((s) => s.material)))
  const dissipations: Dissipation[] = ['DES', 'DMO', 'DMI']

  if (loading) {
    return <Skeleton className="h-48 w-full" />
  }
  if (error) {
    return <Alert variant="danger">{error}</Alert>
  }

  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <FormField id="ss-material" label="Material estructural">
          <Select
            value={material}
            onChange={(e) => {
              const next = e.target.value as StructuralMaterial | ''
              setMaterial(next)
              onChange({ ...value, sistema_id: null })
            }}
            disabled={disabled}
          >
            <option value="">— seleccionar —</option>
            {materials.map((m) => (
              <option key={m} value={m}>
                {MATERIAL_LABELS[m] ?? m}
              </option>
            ))}
          </Select>
        </FormField>
        <FormField id="ss-disipacion" label="Capacidad de disipación">
          <Select
            value={disipacion}
            onChange={(e) => {
              const next = e.target.value as Dissipation | ''
              setDisipacion(next)
              onChange({ ...value, sistema_id: null })
            }}
            disabled={disabled}
          >
            <option value="">— cualquiera —</option>
            {dissipations.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </Select>
        </FormField>
        <FormField id="ss-system" label="Sistema estructural (Tabla A.3)">
          <Select
            value={value.sistema_id ?? ''}
            onChange={(e) => onChange({ ...value, sistema_id: e.target.value || null })}
            disabled={disabled || filteredSystems.length === 0}
          >
            <option value="">— seleccionar —</option>
            {filteredSystems.map((s) => (
              <option key={s.id} value={s.id}>
                {FAMILY_LABELS[s.familia] ?? s.familia} · {s.disipacion} · R₀ = {s.R0}
              </option>
            ))}
          </Select>
        </FormField>
      </div>

      {currentSystem && (
        <div className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-xs">
          <p className="font-medium text-fg">{currentSystem.descripcion}</p>
          <p className="text-fg-muted">
            Tabla NSR-10 {currentSystem.tabla} · Material {currentSystem.material} · R₀ ={' '}
            {currentSystem.R0} · Ω₀ = {currentSystem.Omega0} · Cd = {currentSystem.Cd}
            {currentSystem.altura_max_m
              ? ` · Altura máx ${currentSystem.altura_max_m} m`
              : ' · Sin límite de altura'}{' '}
            · Zonas: {currentSystem.zonas_permitidas.join(', ')}
          </p>
          {currentSystem.notas.length > 0 && (
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-fg-muted">
              {currentSystem.notas.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {zonaWarning && <Alert variant="warning">{zonaWarning}</Alert>}

      <div className="grid gap-3 sm:grid-cols-3">
        <FormField id="ss-phia" label="φₐ · irregularidad en altura (A.3.3.1)">
          <Select
            value={String(value.phi_a ?? '')}
            onChange={(e) => onChange({ ...value, phi_a: e.target.value ? Number(e.target.value) : null })}
            disabled={disabled}
          >
            <option value="">— por defecto (1.00) —</option>
            {phiAOptions.map((o) => (
              <option key={o.id} value={String(o.valor)}>
                {o.valor.toFixed(2)} — {o.titulo}
              </option>
            ))}
          </Select>
        </FormField>
        <FormField id="ss-phip" label="φₚ · irregularidad en planta (A.3.3.2)">
          <Select
            value={String(value.phi_p ?? '')}
            onChange={(e) => onChange({ ...value, phi_p: e.target.value ? Number(e.target.value) : null })}
            disabled={disabled}
          >
            <option value="">— por defecto (1.00) —</option>
            {phiPOptions.map((o) => (
              <option key={o.id} value={String(o.valor)}>
                {o.valor.toFixed(2)} — {o.titulo}
              </option>
            ))}
          </Select>
        </FormField>
        <FormField id="ss-phir" label="φᵣ · redundancia (A.3.3.3)">
          <Select
            value={String(value.phi_r ?? '')}
            onChange={(e) => onChange({ ...value, phi_r: e.target.value ? Number(e.target.value) : null })}
            disabled={disabled}
          >
            <option value="">— por defecto (1.00) —</option>
            {phiROptions.map((o) => (
              <option key={o.id} value={String(o.valor)}>
                {o.valor.toFixed(3)} — {o.titulo}
              </option>
            ))}
          </Select>
        </FormField>
      </div>

      {currentSystem && R !== null && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-cc-cyan-500/30 bg-cc-cyan-500/5 px-4 py-2.5">
          <Badge variant="info" className="font-mono">
            R₀ = {currentSystem.R0}
          </Badge>
          <span className="font-mono text-fg-muted text-xs">×</span>
          <Badge variant="neutral" className="font-mono">
            φₐ = {(value.phi_a ?? 1).toFixed(2)}
          </Badge>
          <span className="font-mono text-fg-muted text-xs">×</span>
          <Badge variant="neutral" className="font-mono">
            φₚ = {(value.phi_p ?? 1).toFixed(2)}
          </Badge>
          <span className="font-mono text-fg-muted text-xs">×</span>
          <Badge variant="neutral" className="font-mono">
            φᵣ = {(value.phi_r ?? 1).toFixed(3)}
          </Badge>
          <span className="font-mono text-fg-muted text-xs">=</span>
          <Badge variant="success" className="font-mono font-bold">
            R = {R.toFixed(2)}
          </Badge>
          <span className="text-fg-muted text-xs">(A.3.3)</span>
        </div>
      )}
    </div>
  )
}
