import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ModeBadge, Position } from '@/components/bots/BotCells'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { API_TARGET, apiDelete, apiGet, apiPost } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { strategyLabel } from '@/lib/strategies'
import type { RunningBot, StoredBot } from '@/types/bot'

type DeleteResult = { bot_id: string; action: 'deleted' | 'archived'; orders: number; real_orders: number }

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

  const remove = useMutation({
    mutationFn: (botId: string) => apiDelete<DeleteResult>(`/bots/${botId}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['bots'] })
      queryClient.invalidateQueries({ queryKey: ['reporting'] })
    },
  })

  function confirmDelete(bot: StoredBot) {
    const paper = bot.params.paper_trading === true
    const what = paper
      ? 'Il sera effacé définitivement, avec ses ordres simulés.'
      : 'S’il a passé de vrais ordres, il sera archivé : il disparaît des listes, mais ses ordres et frais réels ' +
        'restent dans le Reporting et l’export CSV. Sinon, il sera effacé définitivement.'
    if (window.confirm(`Supprimer ${bot.id} (${String(bot.params.symbol ?? '')}) ? ${what}`)) remove.mutate(bot.id)
  }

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
          paramètres et sa position : « Restart » le remet en route. « Delete » (bot arrêté seulement) l'efface ;
          un bot qui a passé de vrais ordres est archivé pour garder ses ordres et ses frais.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {isPending && <p className="text-muted-foreground">Loading…</p>}
        {error && <p className="text-destructive">Cannot reach the API: {error.message}</p>}
        {restart.isError && <p className="text-sm text-destructive">{restart.error.message}</p>}
        {remove.isError && <p className="text-sm text-destructive">{remove.error.message}</p>}
        {remove.isSuccess && (
          <p className="text-sm text-muted-foreground">
            {remove.data.bot_id}{' '}
            {remove.data.action === 'deleted'
              ? `supprimé, avec ${remove.data.orders} ordre${remove.data.orders > 1 ? 's' : ''}.`
              : `archivé : ses ${remove.data.real_orders} ordres réels restent dans le Reporting et l’export CSV.`}
          </p>
        )}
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
                        <Badge variant="running">running</Badge>
                      ) : bot.status === 'S' ? (
                        <Badge variant="outline">stopped</Badge>
                      ) : (
                        <Badge variant="outline" title="Statut « en cours » en base, mais pas relancé au démarrage (pas de position sauvegardée)">
                          not loaded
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
                        <span className="inline-flex gap-2">
                          <Button variant="outline" size="sm" onClick={() => confirmRestart(bot)} disabled={restart.isPending}>
                            Restart
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-destructive hover:text-destructive"
                            onClick={() => confirmDelete(bot)}
                            disabled={remove.isPending}
                          >
                            Delete
                          </Button>
                        </span>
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
