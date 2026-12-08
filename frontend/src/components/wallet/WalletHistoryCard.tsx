import { useQuery } from '@tanstack/react-query'
import { LineChart } from '@/components/charts/LineChart'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ApiError, apiGet } from '@/lib/api'
import { formatAmount, formatPct } from '@/lib/format'
import { dailySeries } from '@/lib/series'
import type { WalletHistory } from '@/types/wallet'

/** Évolution de la valeur du compte de l'exchange, à partir des relevés enregistrés par le backend (GET /wallet/history). */
export function WalletHistoryCard() {
  const { data, error } = useQuery({
    queryKey: ['wallet', 'history'],
    queryFn: () => apiGet<WalletHistory>('/wallet/history?days=365'),
    refetchInterval: 300_000,
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  })

  let body
  if (error instanceof ApiError && error.status === 404)
    body = <p className="text-sm text-muted-foreground">Backend pas à jour : redéployer pour enregistrer l'historique.</p>
  else if (error) body = <p className="text-sm text-destructive">Historique indisponible : {error.message}</p>
  else if (!data) body = <p className="text-sm text-muted-foreground">Loading…</p>
  else {
    const series = dailySeries(data.points.map((point) => ({ at: point.taken_at, value: point.total_value })))
    const first = series.values[0]
    const last = series.values.at(-1)
    body =
      series.dates.length > 1 && last !== undefined ? (
        <>
          <p className="mb-4 text-sm text-muted-foreground">
            {formatAmount(first)} → <span className="font-medium text-foreground">{formatAmount(last)} {data.quote}</span>
            {first > 0 && <> ({formatPct(((last - first) / first) * 100)})</>} depuis le {series.dates[0].split('-').reverse().join('/')}
          </p>
          <LineChart
            dates={series.dates}
            series={[{ label: `Valeur du portefeuille (${data.quote})`, values: series.values, color: 'var(--series-1)' }]}
            format={(v) => `${formatAmount(v)} ${data.quote}`}
            height={220}
            ariaLabel={`Valeur du portefeuille en ${data.quote}, jour par jour`}
          />
        </>
      ) : (
        <p className="text-sm text-muted-foreground">
          {data.points.length === 0 ? 'Aucun relevé pour l’instant. ' : 'Un seul jour de relevés pour l’instant. '}
          Le backend enregistre la valeur du portefeuille toutes les heures : la courbe apparaîtra dès le deuxième jour.
        </p>
      )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Évolution du portefeuille</CardTitle>
        <CardDescription>
          Valeur du compte Coinbase réel, dernier relevé de chaque jour. Elle inclut les dépôts, retraits et achats faits
          à la main, pas seulement les bots.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  )
}
