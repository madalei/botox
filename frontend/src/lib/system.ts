import { useQuery } from '@tanstack/react-query'
import { ApiError, apiGet } from '@/lib/api'
import type { SystemStatus } from '@/types/bot'

/** Mode du serveur (GET /system/status) : sandbox ou réel. */
export function useSystemStatus() {
  return useQuery({
    queryKey: ['system', 'status'],
    queryFn: () => apiGet<SystemStatus>('/system/status'),
    staleTime: 60_000,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  })
}

/**
 * Backend antérieur au paper trading par bot : GET /system/status n'existe pas (404). Il ignorerait le champ
 * paper_trading et créerait des bots RÉELS : l'interface ne doit pas y lancer de bot.
 */
export function isOutdatedBackend(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404
}
