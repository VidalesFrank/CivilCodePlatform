'use client'

import {
  type Project,
  apiErrorMessage,
  projects as projectsApi,
  designSettings as settingsApi,
} from '@/lib/api'
import {
  Alert,
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  FormField,
  Select,
  useToast,
} from '@civilcode/ui'
import { useEffect, useState } from 'react'

/** Copia los datos base (entrada) de otro proyecto al proyecto destino. */
export function CopySettingsDialog({
  open,
  onOpenChange,
  targetProjectId,
  onCopied,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  targetProjectId: string
  onCopied?: () => void
}) {
  const { toast } = useToast()
  const [list, setList] = useState<Project[]>([])
  const [source, setSource] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    projectsApi
      .list()
      .then((ps) => {
        const others = ps.filter((p) => p.id !== targetProjectId)
        setList(others)
        setSource((s) => s || others[0]?.id || '')
      })
      .catch((e) => setError(apiErrorMessage(e)))
  }, [open, targetProjectId])

  async function copy() {
    if (!source) return
    setBusy(true)
    setError(null)
    try {
      const src = await settingsApi.get(source)
      await settingsApi.put(targetProjectId, src.entrada)
      toast({ title: 'Datos base copiados', variant: 'success' })
      onCopied?.()
      onOpenChange(false)
    } catch (e) {
      setError(apiErrorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Copiar datos base de un proyecto</DialogTitle>
          <DialogDescription>
            Sismo, materiales, suelo y criterios de empresa se copian tal como se digitaron en el
            proyecto de origen; reemplazan los actuales.
          </DialogDescription>
        </DialogHeader>
        {list.length === 0 ? (
          <Alert variant="info">No tiene otros proyectos de los que copiar.</Alert>
        ) : (
          <FormField id="copy-src" label="Proyecto de origen">
            <Select value={source} onChange={(e) => setSource(e.target.value)}>
              {list.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.code} · {p.name}
                </option>
              ))}
            </Select>
          </FormField>
        )}
        {error && (
          <Alert variant="danger" className="mt-3">
            {error}
          </Alert>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button loading={busy} disabled={!source} onClick={() => void copy()}>
            Copiar datos base
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
