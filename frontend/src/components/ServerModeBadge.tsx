import { Badge } from '@/components/ui/badge'
import { isOutdatedBackend, useSystemStatus } from '@/lib/system'

/** Mode du backend choisi : sandbox (tout simulé) ou réel (seuls les bots en paper trading simulent). */
export function ServerModeBadge() {
  const { data, error } = useSystemStatus()
  if (isOutdatedBackend(error)) {
    return (
      <Badge variant="outline" title="GET /system/status introuvable : déployer la dernière version du backend">
        backend pas à jour
      </Badge>
    )
  }
  if (error) return <Badge variant="outline">API injoignable</Badge>
  if (!data) return null
  const exchange = data.exchange.charAt(0).toUpperCase() + data.exchange.slice(1)
  return data.sandbox_mode ? (
    <Badge variant="secondary" title="USE_SANDBOX=True : tous les ordres sont simulés">
      {exchange} · en simulation
    </Badge>
  ) : (
    <Badge variant="destructive" title="USE_SANDBOX=False : les bots réels passent de vrais ordres">
      {exchange} · en réel
    </Badge>
  )
}
