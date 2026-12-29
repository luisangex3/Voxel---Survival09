import { supabase } from './supabase'

export class AdminApiError extends Error {
  code: string
  constructor(code: string, message?: string) {
    super(message || code)
    this.code = code
  }
}

export async function adminCall<T = any>(action: string, args: Record<string, unknown> = {}): Promise<T> {
  const started = performance.now()
  const { data, error } = await supabase.functions.invoke('admin', {
    body: { action, args },
  })
  if (error) {
    let code = error.message || 'ADMIN_API_ERROR'
    try {
      const response = (error as any).context as Response | undefined
      if (response) {
        const payload = await response.clone().json()
        code = payload?.error || code
      }
    } catch { /* Function errors can be plain network errors. */ }
    throw new AdminApiError(code)
  }
  if (data?.error) throw new AdminApiError(String(data.error))
  return { ...(data?.result ?? {}), clientRttMs: Math.round((performance.now() - started) * 10) / 10 } as T
}

export function formatBytes(value: number | null | undefined) {
  const bytes = Number(value ?? 0)
  if (!Number.isFinite(bytes) || bytes < 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB', 'PB']
  let size = bytes / 1024
  let index = 0
  while (size >= 1024 && index < units.length - 1) { size /= 1024; index++ }
  return `${size.toFixed(size >= 100 ? 0 : size >= 10 ? 1 : 2)} ${units[index]}`
}

export function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat('es', { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

export function initials(...parts: Array<string | null | undefined>) {
  const text = parts.filter(Boolean).join(' ').trim()
  return text ? text.split(/[\s._-]+/).slice(0, 2).map(x => x[0]?.toUpperCase()).join('') : 'DU'
}
