import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { LineChart } from '@/components/charts/LineChart'
import { Memo } from '@/components/Memo'
import { WalletHistoryCard } from '@/components/wallet/WalletHistoryCard'
import { FeeSummaryCard } from '@/components/fees/FeeSummaryCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { API_URL, apiGet } from '@/lib/api'
import { cn } from '@/lib/utils'
import { formatAmount, formatDateTime, formatPct } from '@/lib/format'
import { dailySeries } from '@/lib/series'
import { strategyLabel } from '@/lib/strategies'
import type { FeeSource, Reporting, ReportingMode, ReportingOrder, ReportingTotals } from '@/types/reporting'

const MODE_LABEL: Record<ReportingMode, string> = { paper: 'Simulé', real: 'Réel' }
const num = 'text-right tabular-nums'
const signed = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2, minimumFractionDigits: 2, signDisplay: 'exceptZero' })
const quantity = new Intl.NumberFormat('fr-FR', { maximumSignificantDigits: 4 })

function money(value: number, quote: string): string {
  return `${signed.format(value)} ${quote}`
}

function Tile({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="rounded-lg border border-t-3 border-t-(--section) bg-card p-4">
      <p className="text-xs font-medium tracking-wide text-(--section-ink) uppercase">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {detail && <p className="mt-1 text-xs text-muted-foreground">{detail}</p>}
    </div>
  )
}

/** Choix exclusif sous forme de boutons (mode, devise). */
function Segmented<T extends string>({ options, value, onChange, label }: {
  options: { id: T; label: string }[]
  value: T
  onChange: (id: T) => void
  label: string
}) {
  return (
    <div className="flex gap-1" role="radiogroup" aria-label={label}>
      {options.map((option) => (
        <Button
          key={option.id}
          type="button"
          role="radio"
          aria-checked={option.id === value}
          size="sm"
          variant={option.id === value ? 'default' : 'outline'}
          onClick={() => onChange(option.id)}
        >
          {option.label}
        </Button>
      ))}
    </div>
  )
}

/**
 * Résultats des bots à partir des ordres en base (GET /reporting) : totaux, gain réalisé cumulé, détail par bot,
 * historique des ordres. Simulé et réel, et les devises (EUR, USDT...), ne sont jamais mélangés.
 */
const feeFormat = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 4 })

const FEE_HINT: Record<FeeSource, string> = {
  real: 'Frais réellement payés, renvoyés par Coinbase',
  estimated: 'Ordre simulé : frais estimés au taux du palier Coinbase',
  pending: 'Frais réels pas encore renvoyés par Coinbase (relus toutes les 15 min) : estimés en attendant',
  default: 'Ordre ancien, sans frais enregistrés : estimés au taux du palier Coinbase',
}

/** Frais d'un ordre : exact si payé, ≈ si estimé. */
function Fee({ order }: { order: ReportingOrder }) {
  if (order.fee === null || order.fee_source === null) return <span className="text-muted-foreground">—</span>
  const exact = order.fee_source === 'real'
  return (
    <span title={FEE_HINT[order.fee_source]} className={cn(!exact && 'text-muted-foreground')}>
      {exact ? '' : '≈ '}
      {feeFormat.format(order.fee)} {order.fee_currency}
      {order.fee_source === 'pending' && <span className="block text-xs">en attente</span>}
    </span>
  )
}

export function ReportingPage() {
  const { data, isPending, error } = useQuery({
    queryKey: ['reporting'],
    queryFn: () => apiGet<Reporting>('/reporting'),
    refetchInterval: 60_000,
  })
  const [chosenMode, setMode] = useState<ReportingMode | null>(null)
  const [chosenQuote, setQuote] = useState<string | null>(null)

  if (isPending) return <p className="text-muted-foreground">Loading…</p>
  if (error) return <p className="text-destructive">Cannot reach the API: {error.message}</p>

  const botCount = (mode: ReportingMode) => Object.values(data.totals[mode]).reduce((sum, t) => sum + t.bots, 0)
  // Par défaut : le mode qui a des bots, simulé en priorité (phase de paper trading)
  const mode = chosenMode ?? (botCount('paper') > 0 || botCount('real') === 0 ? 'paper' : 'real')
  const quotes = Object.keys(data.totals[mode]).sort((a, b) => (a === 'EUR' ? -1 : b === 'EUR' ? 1 : a.localeCompare(b)))
  const quote = chosenQuote && quotes.includes(chosenQuote) ? chosenQuote : (quotes[0] ?? 'EUR')
  const totals: ReportingTotals | undefined = data.totals[mode][quote]
  const bots = data.bots.filter((bot) => bot.paper === (mode === 'paper') && bot.quote === quote)
  const orders = data.orders.filter((order) => order.paper === (mode === 'paper') && order.quote === quote)
  const series = dailySeries(
    (data.pnl_series[mode][quote] ?? []).map((point) => ({ at: point.date, value: point.cumulative_pnl })),
    0,
  )

  return (
    <div className="space-y-6">
      <WalletHistoryCard />
      <FeeSummaryCard />
      <div className="flex flex-wrap items-center gap-4">
        <Segmented
          label="Mode"
          value={mode}
          onChange={setMode}
          options={(['paper', 'real'] as const).map((id) => ({ id, label: `${MODE_LABEL[id]} (${botCount(id)} bot${botCount(id) > 1 ? 's' : ''})` }))}
        />
        {quotes.length > 1 && (
          <Segmented label="Devise" value={quote} onChange={setQuote} options={quotes.map((id) => ({ id, label: id }))} />
        )}
        <p className="ml-auto text-xs text-muted-foreground">Mis à jour le {formatDateTime(data.generated_at)} · rafraîchi chaque minute</p>
      </div>

      {!totals ? (
        <Card>
          <CardContent className="py-6 text-muted-foreground">
            Aucun bot {mode === 'paper' ? 'simulé' : 'réel'} pour l'instant. Lance-en un depuis l'onglet Bots.
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Tile
              label="Résultat réalisé"
              value={money(totals.realized_pnl, quote)}
              detail="trades clôturés, net de frais"
            />
            <Tile
              label="Résultat latent"
              value={money(totals.unrealized_pnl, quote)}
              detail={
                totals.unpriced_positions
                  ? `${totals.unpriced_positions} position(s) sans prix actuel, non comptée(s)`
                  : `${totals.open_positions} position(s) ouverte(s), au prix actuel`
              }
            />
            <Tile
              label="Trades clôturés"
              value={String(totals.trades)}
              detail={totals.trades ? `${totals.wins} gagnant${totals.wins > 1 ? 's' : ''} sur ${totals.trades}` : 'aucune vente pour l\'instant'}
            />
            <Tile
              label="Bots actifs"
              value={`${totals.running_bots} / ${totals.bots}`}
              detail={`${totals.orders} ordre${totals.orders > 1 ? 's' : ''}${totals.failed_orders ? `, dont ${totals.failed_orders} en échec` : ''}`}
            />
            <Tile
              label="Frais"
              value={`${feeFormat.format(totals.fees)} ${quote}`}
              detail={
                mode === 'paper'
                  ? `estimés au taux du compte (${formatAmount(data.fee_rate * 100)} %)`
                  : totals.estimated_fees > 0
                    ? `${feeFormat.format(totals.real_fees)} payés, ${feeFormat.format(totals.estimated_fees)} estimés`
                    : 'réellement payés à Coinbase'
              }
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Résultat réalisé cumulé</CardTitle>
              <CardDescription>Gain ou perte des trades clôturés, en {quote}, au jour de chaque vente</CardDescription>
            </CardHeader>
            <CardContent>
              {series.dates.length > 1 ? (
                <LineChart
                  dates={series.dates}
                  series={[{ label: `Résultat réalisé (${MODE_LABEL[mode].toLowerCase()})`, values: series.values, color: 'var(--series-1)' }]}
                  format={(v) => `${signed.format(v)} ${quote}`}
                  baseline={0}
                  height={220}
                  ariaLabel={`Résultat réalisé cumulé en ${quote}`}
                />
              ) : (
                <p className="text-sm text-muted-foreground">
                  Pas encore de trade clôturé : la courbe apparaîtra après la première vente.
                </p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Par bot</CardTitle>
              <CardDescription>Bots actifs et arrêtés, du plus récent au plus ancien</CardDescription>
            </CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Bot</TableHead>
                    <TableHead>Stratégie</TableHead>
                    <TableHead className="text-right">Trades</TableHead>
                    <TableHead className="text-right">Réalisé</TableHead>
                    <TableHead>Position ouverte</TableHead>
                    <TableHead className="text-right">Latent</TableHead>
                    <TableHead>Dernier ordre</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {bots.map((bot) => {
                    const position = bot.open_position
                    const base = bot.symbol.split('/')[0]
                    return (
                      <TableRow key={bot.bot_id}>
                        <TableCell>
                          <span className="flex items-center gap-2 font-medium">
                            {bot.symbol}
                            {bot.running ? (
                              <Badge variant="running">running</Badge>
                            ) : bot.status === 'A' ? (
                              <Badge variant="archived" title="Supprimé depuis l'interface, gardé pour ses ordres réels">
                                archived
                              </Badge>
                            ) : (
                              <Badge variant="outline">stopped</Badge>
                            )}
                          </span>
                          <span className="block font-mono text-xs text-muted-foreground">{bot.bot_id}</span>
                        </TableCell>
                        <TableCell className="whitespace-normal">
                          {strategyLabel(bot.strategy)}
                          {bot.designation && <span className="block text-xs text-muted-foreground">{bot.designation}</span>}
                        </TableCell>
                        <TableCell className={num}>
                          {bot.trades}
                          {bot.trades > 0 && <span className="block text-xs text-muted-foreground">{bot.wins} gagnant{bot.wins > 1 ? 's' : ''}</span>}
                        </TableCell>
                        <TableCell className={num}>
                          {bot.trades ? money(bot.realized_pnl, quote) : '—'}
                          {bot.realized_pct !== null && (
                            <span className="block text-xs text-muted-foreground">{formatPct(bot.realized_pct)}</span>
                          )}
                          {bot.fees > 0 && (
                            <span className="block text-xs text-muted-foreground">
                              frais {feeFormat.format(bot.fees)} {quote}
                            </span>
                          )}
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {position ? (
                            <>
                              <span className="block">
                                {quantity.format(position.amount)} {base} à {formatAmount(position.entry_price)}
                              </span>
                              <span className="block text-xs text-muted-foreground">
                                {position.current_price !== null
                                  ? `prix actuel ${formatAmount(position.current_price)} ${quote}`
                                  : 'prix actuel indisponible'}
                              </span>
                            </>
                          ) : (
                            <span className="text-muted-foreground">aucune</span>
                          )}
                        </TableCell>
                        <TableCell className={num}>
                          {position?.unrealized_pnl != null ? (
                            <>
                              {money(position.unrealized_pnl, quote)}
                              <span className="block text-xs text-muted-foreground">{formatPct(position.unrealized_pct ?? 0)}</span>
                            </>
                          ) : (
                            '—'
                          )}
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {bot.last_order_at ? formatDateTime(bot.last_order_at) : 'aucun'}
                          {bot.failed_orders > 0 && (
                            <span className="block text-xs text-destructive">{bot.failed_orders} en échec</span>
                          )}
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-start justify-between gap-4">
              <div className="space-y-1.5">
                <CardTitle>Ordres passés</CardTitle>
                <CardDescription>
                  {orders.length} ordre{orders.length > 1 ? 's' : ''} {mode === 'paper' ? 'simulés' : 'réels'} en {quote},
                  du plus récent au plus ancien. Prix et montant exécutés quand Coinbase les a renvoyés.
                </CardDescription>
              </div>
              <Button asChild variant="outline" size="sm">
                <a href={`${API_URL}/orders/export.csv`} download>
                  Exporter en CSV
                </a>
              </Button>
            </CardHeader>
            <CardContent>
              {orders.length === 0 ? (
                <p className="text-sm text-muted-foreground">Aucun ordre pour l'instant.</p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Date</TableHead>
                      <TableHead>Bot</TableHead>
                      <TableHead>Sens</TableHead>
                      <TableHead className="text-right">Prix</TableHead>
                      <TableHead className="text-right">Quantité</TableHead>
                      <TableHead className="text-right">Montant</TableHead>
                      <TableHead className="text-right">Frais</TableHead>
                      <TableHead>Statut</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {orders.map((order) => (
                      <TableRow key={order.id} className={cn(order.status === 'FAILED' && 'bg-destructive/5')}>
                        <TableCell className="whitespace-nowrap">{formatDateTime(order.created_at)}</TableCell>
                        <TableCell>
                          {order.symbol}
                          <span className="block font-mono text-xs text-muted-foreground">{order.bot_id}</span>
                        </TableCell>
                        <TableCell>{order.side === 'BUY' ? 'Achat' : 'Vente'}</TableCell>
                        <TableCell className={num}>{formatAmount(order.price)}</TableCell>
                        <TableCell className={num}>{quantity.format(order.amount)}</TableCell>
                        <TableCell className={num}>
                          {formatAmount(order.value)} {order.quote}
                        </TableCell>
                        <TableCell className={num}>
                          <Fee order={order} />
                        </TableCell>
                        <TableCell>
                          {order.status === 'EXECUTED' ? (
                            <Badge variant="executed">executed</Badge>
                          ) : order.status === 'FAILED' ? (
                            <Badge variant="destructive">failed</Badge>
                          ) : (
                            <Badge variant="outline">{order.status.toLowerCase()}</Badge>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </>
      )}

      <Memo title="Comment c'est calculé">
        Chaque achat est associé à la vente suivante du même bot. Résultats <strong>nets de frais</strong> : pour un
        ordre réel, les frais réellement payés, relus sur Coinbase après l'exécution ; pour un ordre simulé, une
        estimation au taux des ordres au marché de ton palier Coinbase ({formatAmount(data.fee_rate * 100)} % par côté).
        Les montants précédés de ≈ sont estimés. Le résultat latent est ce que rapporterait la vente des positions
        ouvertes au prix actuel. Un ordre enregistré avant le suivi du mode prend le mode de son bot.
      </Memo>
    </div>
  )
}
