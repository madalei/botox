import { useQuery } from '@tanstack/react-query'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ApiError, apiGet } from '@/lib/api'
import { formatAmount } from '@/lib/format'
import type { FeeSummary } from '@/types/fees'

const rate = (value: number | null) =>
  value === null ? '—' : `${new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 }).format(value * 100)} %`

/** Résumé des frais du compte Coinbase (GET /fees/summary) : palier, taux, volume, palier suivant. */
export function FeeSummaryCard() {
  const { data, error, isPending } = useQuery({
    queryKey: ['fees', 'summary'],
    queryFn: () => apiGet<FeeSummary>('/fees/summary'),
    staleTime: 300_000,
    retry: (count, err) => !(err instanceof ApiError && [404, 503].includes(err.status)) && count < 2,
  })

  let body
  if (isPending) body = <p className="text-sm text-muted-foreground">Loading…</p>
  else if (error instanceof ApiError && error.status === 404)
    body = <p className="text-sm text-muted-foreground">Backend pas à jour : redéployer pour voir les frais Coinbase.</p>
  else if (error instanceof ApiError && error.status === 503)
    body = (
      <p className="text-sm text-muted-foreground">
        Résumé illisible : clé API Coinbase absente ou sans le droit View. Les frais des ordres simulés sont alors
        estimés à 0,6 %.
      </p>
    )
  else if (error) body = <p className="text-sm text-destructive">Cannot reach the API: {error.message}</p>
  else {
    const next = data.next_tier
    const remaining = next?.volume_from != null ? Math.max(0, next.volume_from - data.total_volume) : null
    body = (
      <dl className="grid gap-x-8 gap-y-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-xs text-muted-foreground">Palier</dt>
          <dd className="mt-1 text-2xl font-semibold">{data.pricing_tier ?? '—'}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Ordre au marché (taker), celui des bots</dt>
          <dd className="mt-1 text-2xl font-semibold tabular-nums">{rate(data.taker_fee_rate)}</dd>
          <dd className="text-xs text-muted-foreground">ordre à cours limité (maker) : {rate(data.maker_fee_rate)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Volume et frais comptés par Coinbase</dt>
          <dd className="mt-1 text-2xl font-semibold tabular-nums">{formatAmount(data.total_volume)} USD</dd>
          <dd className="text-xs text-muted-foreground">frais : {formatAmount(data.total_fees)} USD</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Palier suivant</dt>
          {next ? (
            <>
              <dd className="mt-1 text-2xl font-semibold">{next.pricing_tier}</dd>
              <dd className="text-xs text-muted-foreground">
                taker {rate(next.taker_fee_rate)}
                {remaining !== null && <>, encore {formatAmount(remaining)} USD de volume</>}
              </dd>
            </>
          ) : (
            <dd className="mt-1 text-muted-foreground">aucun</dd>
          )}
        </div>
      </dl>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Frais Coinbase</CardTitle>
        <CardDescription>
          Tarif de ton compte, lu sur Coinbase (transaction summary). Les bots passent des ordres au marché : chaque achat
          et chaque vente paie le taux taker. Les ordres simulés sont estimés à ce taux.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  )
}
