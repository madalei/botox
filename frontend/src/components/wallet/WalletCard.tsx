import { useQuery } from '@tanstack/react-query'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ApiError, apiGet, API_TARGET } from '@/lib/api'
import { formatAmount, formatDateTime } from '@/lib/format'
import type { Wallet } from '@/types/wallet'

const DUST = 0.01 // lignes de moins d'1 centime : regroupées
const num = 'text-right tabular-nums'
const quantity = new Intl.NumberFormat('fr-FR', { maximumSignificantDigits: 6 })
const share = new Intl.NumberFormat('fr-FR', { style: 'percent', maximumFractionDigits: 1 })

/** Solde courant du compte de l'exchange (GET /wallet), valorisé en EUR. */
export function WalletCard() {
  const { data, isPending, error } = useQuery({
    queryKey: ['wallet'],
    queryFn: () => apiGet<Wallet>('/wallet'),
    refetchInterval: 60_000,
    retry: (count, err) => !(err instanceof ApiError && [404, 503].includes(err.status)) && count < 2,
  })
  const where = API_TARGET === 'server' ? 'du serveur' : 'local'

  let body
  if (isPending) body = <p className="text-muted-foreground">Loading…</p>
  else if (error instanceof ApiError && error.status === 404)
    body = <p className="text-muted-foreground">Backend pas à jour : GET /wallet n'existe pas encore, redéployer le backend.</p>
  else if (error instanceof ApiError && error.status === 503)
    body = (
      <p className="text-destructive">
        Solde illisible : vérifier les clés API Coinbase du backend {where} (COINBASE_API_KEY_NAME, droit « view »).
      </p>
    )
  else if (error) body = <p className="text-destructive">Cannot reach the API: {error.message}</p>
  else {
    const shown = data.assets.filter((asset) => asset.value === null || asset.value >= DUST)
    const dust = data.assets.length - shown.length
    body = (
      <div className="grid gap-6 md:grid-cols-[220px_1fr]">
        <div>
          <p className="text-3xl font-semibold tabular-nums">
            {formatAmount(data.total_value)} {data.quote}
          </p>
          {data.portfolio?.name && (
            <p className="mt-1 text-sm">
              Portefeuille <span className="font-medium">{data.portfolio.name}</span>
            </p>
          )}
          <p className="mt-1 text-xs text-muted-foreground">mis à jour le {formatDateTime(data.taken_at)}</p>
          {data.unpriced.length > 0 && (
            <p className="mt-2 text-xs text-muted-foreground">Sans prix en {data.quote}, non comptés : {data.unpriced.join(', ')}</p>
          )}
        </div>
        {shown.length === 0 ? (
          <p className="text-muted-foreground">Compte vide.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Devise</TableHead>
                <TableHead className="text-right">Quantité</TableHead>
                <TableHead className="text-right">Disponible</TableHead>
                <TableHead className="text-right">Prix</TableHead>
                <TableHead className="text-right">Valeur</TableHead>
                <TableHead className="text-right">Part</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((asset) => (
                <TableRow key={asset.currency}>
                  <TableCell className="font-medium">{asset.currency}</TableCell>
                  <TableCell className={num}>{quantity.format(asset.total)}</TableCell>
                  <TableCell className={num}>{quantity.format(asset.free)}</TableCell>
                  <TableCell className={num}>{asset.price !== null ? formatAmount(asset.price) : '—'}</TableCell>
                  <TableCell className={num}>
                    {asset.value !== null ? `${formatAmount(asset.value)} ${data.quote}` : '—'}
                  </TableCell>
                  <TableCell className={num}>
                    {asset.value !== null && data.total_value > 0 ? share.format(asset.value / data.total_value) : '—'}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {dust > 0 && (
          <p className="text-xs text-muted-foreground md:col-start-2">
            + {dust} devise{dust > 1 ? 's' : ''} de moins de 0,01 {data.quote}, comptée{dust > 1 ? 's' : ''} dans le total
          </p>
        )}
      </div>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Solde du portefeuille</CardTitle>
        <CardDescription>
          Portefeuille Coinbase réel de la clé du backend {where} (pas tout le compte), valorisé au dernier prix. C'est
          lui que les bots réels utilisent ; les bots en paper trading n'y touchent pas.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  )
}
