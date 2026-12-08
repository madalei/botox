import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { cn } from 'cn'
import { Memo } from '@/components/Memo'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Switch } from '@/components/ui/switch'
import { API_TARGET, apiPost } from '@/lib/api'
import { isOutdatedBackend, useSystemStatus } from '@/lib/system'
import { STRATEGIES, SYMBOLS } from '@/lib/strategies'

// Part du capital à chaque achat : 1 % en simulation comme en réel (défaut de l'API), pour que le paper trading
// reproduise ce que fera le bot réel, y compris la taille des ordres
const DEFAULT_RISK_PCT = 1

const field = 'h-8 w-28 rounded-lg border border-input bg-background px-2.5 text-sm tabular-nums outline-none focus-visible:ring-3 focus-visible:ring-ring/50'

export function NewBotForm() {
  const queryClient = useQueryClient()
  const { data: system, error: systemError } = useSystemStatus()
  const sandboxServer = system?.sandbox_mode ?? false
  // Lancement possible seulement si le backend confirme son mode : un backend pas à jour créerait un bot réel
  const backendReady = system !== undefined
  const where = API_TARGET === 'server' ? 'sur le serveur' : 'en local (ton ordinateur)'

  const [strategyId, setStrategyId] = useState(STRATEGIES[0].id)
  const [symbol, setSymbol] = useState<string>(SYMBOLS[0])
  const [paper, setPaper] = useState(true)
  const [capital, setCapital] = useState(1000)
  const [riskPct, setRiskPct] = useState(DEFAULT_RISK_PCT)

  const strategy = STRATEGIES.find((s) => s.id === strategyId)!
  const effectivePaper = paper || sandboxServer
  const quote = symbol.split('/')[1]

  const launch = useMutation({
    mutationFn: () =>
      apiPost<{ bot_id: string; paper_trading: boolean }>(strategy.route, {
        symbol,
        paper_trading: effectivePaper,
        paper_capital: capital,
        risk_per_trade: riskPct / 100,
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['bots', 'running'] }),
  })

  function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!effectivePaper) {
      const ok = window.confirm(
        `Ordres RÉELS, ${where} : ce bot achètera du ${symbol.split('/')[0]} avec ton solde ${quote} sur Coinbase ` +
          `(${riskPct} % du solde disponible à chaque achat). Continuer ?`,
      )
      if (!ok) return
    }
    launch.mutate()
  }

  const sizeSentence = effectivePaper
    ? `jusqu'à ${riskPct} % de ${capital.toLocaleString('fr-FR')} ${quote} fictifs`
    : `jusqu'à ${riskPct} % de ton solde ${quote} réel`

  return (
    <Card>
      <CardHeader>
        <CardTitle>Lancer un bot</CardTitle>
        <CardDescription>Un bot suit une seule crypto avec une stratégie. Pour comparer, lance un bot par crypto.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-5">
          <fieldset className="space-y-2">
            <legend className="mb-2 text-sm font-medium">Stratégie</legend>
            <div className="grid gap-2 md:grid-cols-2">
              {STRATEGIES.map((s) => (
                <label
                  key={s.id}
                  className={cn(
                    'flex cursor-pointer flex-col gap-1 rounded-lg border p-3 text-sm transition-colors',
                    s.id === strategyId ? 'border-primary bg-muted/50' : 'hover:bg-muted/30',
                  )}
                >
                  <span className="flex items-center gap-2">
                    <input
                      type="radio"
                      name="strategy"
                      value={s.id}
                      checked={s.id === strategyId}
                      onChange={() => setStrategyId(s.id)}
                      className="accent-primary"
                    />
                    <span className="font-medium">{s.label}</span>
                    {s.recommended && <Badge variant="secondary">recommandée</Badge>}
                  </span>
                  <span className="text-muted-foreground">{s.summary}</span>
                  <span className="text-xs text-muted-foreground">Backtest 2021-2026 : {s.backtest}</span>
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset>
            <legend className="mb-2 text-sm font-medium">Crypto</legend>
            <div className="flex gap-1" role="radiogroup">
              {SYMBOLS.map((s) => (
                <Button
                  key={s}
                  type="button"
                  role="radio"
                  aria-checked={s === symbol}
                  variant={s === symbol ? 'default' : 'outline'}
                  size="sm"
                  onClick={() => setSymbol(s)}
                >
                  {s}
                </Button>
              ))}
            </div>
          </fieldset>

          <div className="space-y-3 rounded-lg border p-4">
            <div className="flex items-center gap-3">
              <Switch
                id="paper-trading"
                checked={effectivePaper}
                onCheckedChange={setPaper}
                disabled={sandboxServer}
                aria-describedby="paper-trading-help"
              />
              <label htmlFor="paper-trading" className="text-sm font-medium">
                Paper trading
              </label>
              <Badge variant={effectivePaper ? 'secondary' : 'destructive'}>{effectivePaper ? 'simulé' : 'ordres réels'}</Badge>
            </div>
            <p id="paper-trading-help" className="text-sm text-muted-foreground">
              {sandboxServer
                ? 'Le serveur tourne en simulation (USE_SANDBOX=True) : tous les bots sont simulés, le curseur est bloqué.'
                : effectivePaper
                  ? 'Prix réels de Coinbase, mais les ordres sont seulement enregistrés, jamais envoyés. Aucun argent en jeu.'
                  : 'Le bot passera de vrais ordres sur Coinbase avec ton solde.'}
            </p>

            <div className="flex flex-wrap gap-6">
              {effectivePaper && (
                <label className="space-y-1 text-sm">
                  <span className="block font-medium">Capital fictif ({quote})</span>
                  <input
                    type="number"
                    min={1}
                    step="any"
                    value={capital}
                    onChange={(e) => setCapital(Number(e.target.value))}
                    className={field}
                  />
                </label>
              )}
              <label className="space-y-1 text-sm">
                <span className="block font-medium">Part du capital à chaque achat (%)</span>
                <input
                  type="number"
                  min={0.1}
                  max={100}
                  step="any"
                  value={riskPct}
                  onChange={(e) => setRiskPct(Number(e.target.value))}
                  className={field}
                />
              </label>
            </div>
          </div>

          {!effectivePaper && (
            <Memo tone="warning" title="Ordres réels">
              Lance d'abord le même bot en paper trading. Les bots réels <strong>partagent le même solde {quote}</strong> :
              avec 3 bots à 100 %, le premier qui achète prend tout et les autres échouent faute de fonds. Garde une
              petite part par bot (1 % par défaut, au plus ~33 % chacun pour 3 bots).
            </Memo>
          )}

          <p className="text-sm">
            <span className="text-muted-foreground">Ce bot va : </span>
            suivre <strong>{symbol}</strong> en bougies journalières avec « {strategy.label} », acheter pour{' '}
            {sizeSentence}
            {strategy.id === 'TrendVolatilityStrategy' && ' (moins si le marché est agité)'}, et{' '}
            {effectivePaper ? <strong>simuler</strong> : <strong className="text-destructive">passer réellement</strong>} ses
            ordres.
          </p>

          {isOutdatedBackend(systemError) && (
            <Memo tone="warning" title="Backend pas à jour">
              Ce backend ne connaît pas encore le paper trading par bot : il créerait un bot <strong>réel</strong> même
              avec le curseur activé. Lancement bloqué jusqu'au déploiement de la dernière version (voir le Mémo).
            </Memo>
          )}

          <div className="flex items-center gap-3">
            <Button
              type="submit"
              variant={effectivePaper ? 'default' : 'destructive'}
              disabled={!backendReady || launch.isPending || capital <= 0 || riskPct <= 0}
            >
              {launch.isPending ? 'Lancement…' : effectivePaper ? 'Lancer en simulation' : 'Lancer en réel'}
              {API_TARGET === 'server' && ' sur le serveur'}
            </Button>
            {launch.isSuccess && (
              <p className="text-sm text-muted-foreground" role="status">
                Bot {launch.data.bot_id} lancé {launch.data.paper_trading ? 'en simulation' : 'en réel'}.
              </p>
            )}
            {launch.isError && (
              <p className="text-sm text-destructive" role="alert">
                {launch.error.message}
              </p>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
