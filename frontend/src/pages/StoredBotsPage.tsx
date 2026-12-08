import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ModeBadge, Position } from '@/components/bots/BotCells'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { API_TARGET, apiGet, apiPost } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { strategyLabel } from '@/lib/strategies'
import type { RunningBot, StoredBot } from '@/types/bot'

/** Tous les bots enregistrés en base (GET /bots), actifs ou non, avec la possibilité de relancer un bot arrêté. */
export function StoredBotsPage() {
  const queryClient = useQueryClient()
  const { data: bots, isPending, error } = useQuery({
    queryKey: ['bots', 'stored'],
    queryFn: () => apiGet<StoredBot[]>('/bots'),
    refetchInterval: 30_000,
  })
  const { data: running } = useQuery({
    queryKey: ['bots', 'running'],
    queryFn: () => apiGet<RunningBot[]>('/bots/running'),
  })
  const runningIds = new Set(running?.map((bot) => bot.bot_id))

  const restart = useMutation({
    mutationFn: (botId: string) => apiPost(`/bots/${botId}/restart`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['bots'] }),
  })

  function confirmRestart(bot: StoredBot) {
    const paper = bot.params.paper_trading === true
    const where = API_TARGET === 'server' ? 'sur le serveur' : 'en local'
    const mode = paper
      ? 'en simulation (ordres simulés)'
      : `en RÉEL : il passera de vrais ordres ${String(bot.params.symbol ?? '')} sur Coinbase avec ton solde`
    if (window.confirm(`Relancer ${bot.id} ${where}, ${mode} ?`)) restart.mutate(bot.id)
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Tous les bots</CardTitle>
        <CardDescription>
          Bots enregistrés dans la base de ce backend, du plus récent au plus ancien. Un bot arrêté garde ses
          paramètres et sa position : « Relancer » le remet en route.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {isPending && <p className="text-muted-foreground">Loading…</p>}
        {error && <p className="text-destructive">Cannot reach the API: {error.message}</p>}
        {restart.isError && <p className="text-sm text-destructive">{restart.error.message}</p>}
        {bots && bots.length === 0 && <p className="text-muted-foreground">Aucun bot en base.</p>}
        {bots && bots.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Bot</TableHead>
                <TableHead>Stratégie</TableHead>
                <TableHead>Statut</TableHead>
                <TableHead>Mode</TableHead>
                <TableHead>Position</TableHead>
                <TableHead>Créé le</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {bots.map((bot) => {
                const symbol = String(bot.params.symbol ?? '')
                const isRunning = runningIds.has(bot.id)
                return (
                  <TableRow key={bot.id}>
                    <TableCell>
                      <span className="block font-medium">{symbol}</span>
                      <span className="block font-mono text-xs text-muted-foreground">{bot.id}</span>
                    </TableCell>
                    <TableCell className="whitespace-normal">{strategyLabel(bot.strategy)}</TableCell>
                    <TableCell>
                      {isRunning ? (
                        <Badge>en cours</Badge>
                      ) : bot.status === 'S' ? (
                        <Badge variant="outline">arrêté</Badge>
                      ) : (
                        <Badge variant="outline" title="Statut « en cours » en base, mais pas relancé au démarrage (pas de position sauvegardée)">
                          non chargé
                        </Badge>
                      )}
                    </TableCell>
                    <TableCell>
                      {/* Bot créé avant le paper trading par bot : réel */}
                      <ModeBadge paper={bot.params.paper_trading === true} />
                    </TableCell>
                    <TableCell className="tabular-nums">
                      <Position state={bot.state} symbol={symbol} />
                    </TableCell>
                    <TableCell className="text-muted-foreground">{formatDateTime(bot.created_at)}</TableCell>
                    <TableCell className="text-right">
                      {!isRunning && (
                        <Button variant="outline" size="sm" onClick={() => confirmRestart(bot)} disabled={restart.isPending}>
                          Relancer
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}
