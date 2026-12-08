import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { apiGet, apiPost } from '@/lib/api'
import { strategyLabel } from '@/lib/strategies'
import { ModeBadge, Position } from '@/components/bots/BotCells'
import { Memo } from '@/components/Memo'
import { formatAmount, formatDateTime } from '@/lib/format'
import type { RunningBot } from '@/types/bot'

export function RunningBotsPage() {
  const queryClient = useQueryClient()
  const { data: bots, isPending, error } = useQuery({
    queryKey: ['bots', 'running'],
    queryFn: () => apiGet<RunningBot[]>('/bots/running'),
    refetchInterval: 10_000, // poll every 10s to keep the list live
  })

  const stop = useMutation({
    mutationFn: (botId: string) => apiPost(`/bots/${botId}/stop`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['bots', 'running'] }),
  })

  function confirmStop(bot: RunningBot) {
    const position = bot.state?.is_position_open
      ? bot.paper_trading
        ? ' Sa position simulée sera abandonnée.'
        : ' Sa position ouverte ne sera PAS vendue : les cryptos restent sur ton compte.'
      : ''
    if (window.confirm(`Arrêter ${bot.bot_id} ? Il ne sera plus relancé au redémarrage du serveur.${position}`)) {
      stop.mutate(bot.bot_id)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Bots actifs</CardTitle>
        <CardDescription>
          Chaque bot vérifie le marché toutes les 15 min, mais ne décide qu'une fois par bougie journalière close
          (vers 1 h, heure de Paris). Rafraîchi toutes les 10 s.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {isPending && <p className="text-muted-foreground">Loading…</p>}
        {error && <p className="text-destructive">Cannot reach the API: {error.message}</p>}
        {bots && bots.length === 0 && <p className="text-muted-foreground">Aucun bot actif. Lance-en un ci-dessous.</p>}
        {stop.isError && <p className="text-sm text-destructive">{stop.error.message}</p>}
        {bots?.some((bot) => !bot.paper_trading && bot.balance_error) && (
          <Memo tone="warning" title="Un bot réel ne lit pas son solde">
            La lecture du solde Coinbase échoue : le bot calcule ses achats sur son capital fixe au lieu du solde réel
            (erreur : {bots.find((bot) => !bot.paper_trading && bot.balance_error)?.balance_error}). Vérifier les clés API
            du backend (droit « view ») : la carte « Solde du portefeuille » fait la même lecture.
          </Memo>
        )}
        {bots && bots.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Bot</TableHead>
                <TableHead>Stratégie</TableHead>
                <TableHead>Mode</TableHead>
                <TableHead>Position</TableHead>
                <TableHead>Paramètres</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {bots.map((bot) => {
                const symbol = String(bot.params.symbol ?? '')
                const quote = symbol.split('/')[1] ?? ''
                return (
                  <TableRow key={bot.bot_id}>
                    <TableCell>
                      <span className="block font-medium">{symbol}</span>
                      <span className="block font-mono text-xs text-muted-foreground">{bot.bot_id}</span>
                    </TableCell>
                    <TableCell className="whitespace-normal">
                      {strategyLabel(bot.strategy)}
                      {bot.params.designation ? (
                        <span className="block text-xs text-muted-foreground">{String(bot.params.designation)}</span>
                      ) : null}
                    </TableCell>
                    <TableCell>
                      <ModeBadge paper={bot.paper_trading} />
                      {bot.paper_trading && bot.capital !== undefined && (
                        <span className="block text-xs text-muted-foreground">
                          {formatAmount(bot.capital)} {quote} fictifs
                        </span>
                      )}
                      {!bot.paper_trading && bot.balance_error && (
                        <span
                          className="mt-1 block max-w-48 whitespace-normal text-xs text-destructive"
                          title={`Dernière tentative : ${bot.balance_checked_at ? formatDateTime(bot.balance_checked_at) : '?'} — ${bot.balance_error}`}
                        >
                          Solde {quote} illisible : achète sur un capital fixe de {formatAmount(bot.capital ?? 0)} {quote}
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="tabular-nums">
                      <Position state={bot.state} symbol={symbol} />
                    </TableCell>
                    <TableCell>
                      <details className="text-xs">
                        <summary className="cursor-pointer text-muted-foreground hover:text-foreground">voir</summary>
                        <pre className="mt-1 font-mono whitespace-pre-wrap">
                          {Object.entries(bot.params)
                            .map(([key, value]) => `${key}: ${JSON.stringify(value)}`)
                            .join('\n')}
                        </pre>
                      </details>
                    </TableCell>
                    <TableCell className="text-right">
                      <Button variant="outline" size="sm" onClick={() => confirmStop(bot)} disabled={stop.isPending}>
                        Arrêter
                      </Button>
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
