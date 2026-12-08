// Backend appelé par l'interface : local (ton ordinateur) ou serveur (Hetzner), choisi dans l'en-tête et gardé
// dans le navigateur. Adresses dans frontend/.env.local (non commité) :
//   VITE_API_URL=http://localhost:8000              (local, valeur par défaut)
//   VITE_SERVER_API_URL=https://<ip du serveur>/botox (serveur, optionnel)
export type ApiTarget = 'local' | 'server'

const API_URLS: Record<ApiTarget, string | undefined> = {
  local: import.meta.env.VITE_API_URL ?? 'http://localhost:8000',
  server: import.meta.env.VITE_SERVER_API_URL,
}
const STORAGE_KEY = 'botox.apiTarget'

export const SERVER_API_CONFIGURED = Boolean(API_URLS.server)

function readApiTarget(): ApiTarget {
  return localStorage.getItem(STORAGE_KEY) === 'server' && SERVER_API_CONFIGURED ? 'server' : 'local'
}

export const API_TARGET: ApiTarget = readApiTarget()
export const API_URL: string = API_URLS[API_TARGET]!

/** Change de backend : la page est rechargée pour repartir de données propres (bots, ordres, statut). */
export function switchApiTarget(target: ApiTarget) {
  localStorage.setItem(STORAGE_KEY, target)
  window.location.reload()
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`${API_URL}${path}`)
  if (!response.ok) {
    throw new ApiError(`GET ${path} failed: ${response.status} ${response.statusText}`, response.status)
  }
  return response.json() as Promise<T>
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = await response.text()
    throw new ApiError(`POST ${path} failed: ${response.status} ${detail || response.statusText}`, response.status)
  }
  return response.json() as Promise<T>
}

export async function apiDelete<T>(path: string): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { method: 'DELETE' })
  if (!response.ok) {
    const detail = await response.text()
    throw new ApiError(`DELETE ${path} failed: ${response.status} ${detail || response.statusText}`, response.status)
  }
  return response.json() as Promise<T>
}
