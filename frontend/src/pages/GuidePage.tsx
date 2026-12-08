import { useQuery } from '@tanstack/react-query'
import { CircleCheck, CircleDashed, CirclePlay } from 'lucide-react'
import type { ReactNode } from 'react'
import { Memo } from '@/components/Memo'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { API_TARGET, API_URL, SERVER_API_CONFIGURED, apiGet } from '@/lib/api'
import { useSystemStatus } from '@/lib/system'
import { HOLD_BACKTEST, STRATEGIES } from '@/lib/strategies'
import type { RunningBot } from '@/types/bot'

type StepStatus = 'done' | 'current' | 'todo'

const STEP_ICON = {
  done: <CircleCheck className="size-5 text-foreground" aria-label="fait" />,
  current: <CirclePlay className="size-5 text-foreground" aria-label="en cours" />,
  todo: <CircleDashed className="size-5 text-muted-foreground" aria-label="à faire" />,
}

function Step({ status, title, children }: { status: StepStatus; title: string; children: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="mt-0.5 shrink-0">{STEP_ICON[status]}</span>
      <div className="space-y-1">
        <p className={status === 'todo' ? 'font-medium text-muted-foreground' : 'font-medium'}>{title}</p>
        <div className="text-sm text-muted-foreground">{children}</div>
      </div>
    </li>
  )
}

const API_ROUTES = [
  ['GET', '/system/status', 'Mode du serveur : simulation (USE_SANDBOX=True) ou réel'],
  ['POST', '/bots/trend-volatility', 'Lancer un bot « Tendance + volatilité »'],
  ['POST', '/bots', 'Lancer un bot « Moyennes croisées »'],
  ['GET', '/bots/running', 'Bots actifs, avec leur mode et leur position'],
  ['GET', '/bots', 'Tous les bots enregistrés en base, arrêtés compris'],
  ['POST', '/bots/{id}/stop', 'Arrêter un bot (sa position n’est pas vendue)'],
  ['DELETE', '/bots/{id}', 'Supprimer un bot arrêté (archivé s’il a passé de vrais ordres)'],
  ['POST', '/bots/{id}/restart', 'Relancer un bot arrêté, avec sa position'],
  ['GET', '/orders', 'Ordres passés, simulés ou réels (champ paper)'],
  ['GET', '/wallet', 'Solde actuel du compte Coinbase, valorisé en EUR (onglet Bots)'],
  ['GET', '/wallet/history', 'Valeur du portefeuille relevée toutes les heures (onglet Reporting)'],
  ['GET', '/fees/summary', 'Palier et taux de frais du compte Coinbase (onglet Reporting)'],
  ['GET', '/orders/export.csv', 'Tous les ordres avec prix exécuté et frais, en CSV'],
  ['GET', '/reporting', 'Résultats des bots et ordres, par mode et par devise (onglet Reporting)'],
  ['GET', '/reports', 'Rapports des backtests (onglet Backtests)'],
] as const

const code = 'rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground'

export function GuidePage() {
  const { data: system } = useSystemStatus()
  const { data: bots } = useQuery({
    queryKey: ['bots', 'running'],
    queryFn: () => apiGet<RunningBot[]>('/bots/running'),
  })
  const paperBots = bots?.filter((bot) => bot.paper_trading) ?? []
  const recommended = STRATEGIES.find((s) => s.recommended)!
  const curl = `curl -X POST ${API_URL}/bots/trend-volatility \\
  -H 'Content-Type: application/json' \\
  -d '{"symbol": "BTC/EUR", "paper_trading": true, "paper_capital": 1000, "risk_per_trade": 0.01}'`

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Où on en est</CardTitle>
          <CardDescription>Le chemin d'une stratégie, du backtest à l'argent réel</CardDescription>
        </CardHeader>
        <CardContent>
          <ol className="space-y-4">
            <Step status="done" title="Tester les stratégies sur des années qu'elles n'ont pas vues">
              Validation 2021-2026 sur BTC, ETH, SOL (onglet Backtests). Aucune stratégie ne rapporte durablement plus que
              garder ses cryptos ; celles qui suivent la tendance perdent beaucoup moins dans les krachs.
            </Step>
            <Step status="done" title={`Coder « ${recommended.label} » dans le bot`}>
              Rejouée sur l'historique, elle prend exactement les mêmes trades que le backtest : {recommended.backtest},
              contre {STRATEGIES[1].backtest} pour les moyennes croisées et {HOLD_BACKTEST} en gardant ses cryptos.
            </Step>
            <Step status={paperBots.length ? 'current' : 'todo'} title="Paper trading : la faire tourner en simulation">
              {paperBots.length
                ? `En cours : ${paperBots.length} bot${paperBots.length > 1 ? 's' : ''} simulé${paperBots.length > 1 ? 's' : ''} (onglet Bots).`
                : 'À lancer : voir « Paper trading pas à pas » ci-dessous.'}{' '}
              Vérifier qu'en conditions réelles le bot fait ce que le backtest prévoit.
            </Step>
            <Step status="todo" title="Choisir la part du solde investie à chaque achat">
              1 % par défaut en réel : les gains comme les pertes restent minimes. À décider avant de passer en réel.
            </Step>
            <Step status="todo" title="Passer en réel, petit">
              Un bot réel par crypto, curseur Paper trading désactivé, avec une petite part du solde.
            </Step>
          </ol>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Paper trading pas à pas</CardTitle>
          <CardDescription>Prix réels de Coinbase, ordres seulement enregistrés : aucun argent en jeu</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <ol className="list-decimal space-y-3 pl-5 text-sm marker:text-muted-foreground">
            <li>
              <strong>Choisir « Serveur »</strong> en haut à droite (voir « Local ou serveur ») : un bot n'y tourne en
              continu que sur le serveur.
            </li>
            <li>
              <strong>Vérifier le mode du backend</strong>, à côté :{' '}
              {system ? (system.sandbox_mode ? '« en simulation », tout est simulé.' : '« en réel » : seul le curseur Paper trading protège un bot.') : 'API injoignable ou pas à jour pour l\'instant.'}
            </li>
            <li>
              <strong>Onglet Bots → Lancer un bot</strong> : stratégie « {recommended.label} », crypto BTC/EUR, curseur{' '}
              <strong>Paper trading activé</strong>, capital fictif proche de ton solde réel, et la même part à chaque
              achat qu'en réel (1 % par défaut) : la simulation reproduit alors exactement ce que fera le bot réel.
            </li>
            <li>
              <strong>Recommencer pour ETH/EUR et SOL/EUR</strong> : un bot par crypto, comme dans le backtest.
            </li>
            <li>
              <strong>Laisser tourner</strong>. Le bot ne décide qu'une fois par jour, après la clôture de la bougie
              journalière (minuit UTC, vers 1 h à Paris).
            </li>
            <li>
              <strong>Suivre</strong> dans l'onglet Reporting, mode Simulé : résultat des trades, positions ouvertes et
              ordres passés.
            </li>
            <li>
              <strong>Comparer au backtest</strong> : chaque achat doit avoir lieu le jour où la clôture dépasse le plus
              haut des 55 jours précédents, chaque vente sous le plus bas des 20 jours.
            </li>
          </ol>
          <Memo title="Peu de trades, c'est normal">
            Sur BTC, le backtest fait environ <strong>3 à 4 achats par an</strong>. Quelques semaines peuvent passer
            sans aucun trade : compter plutôt <strong>2 à 3 mois</strong> de paper trading, ou jusqu'à ce que chaque bot
            ait fait au moins un achat et une vente.
          </Memo>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Local ou serveur</CardTitle>
          <CardDescription>
            Backend actuel : <strong>{API_TARGET === 'server' ? 'serveur' : 'local'}</strong> ·{' '}
            <code className={code}>{API_URL}</code>
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <dl className="grid gap-x-6 gap-y-3 md:grid-cols-[10rem_1fr]">
            <dt className="font-medium">Serveur</dt>
            <dd className="text-muted-foreground">
              Les bots tournent en continu (Docker sur Hetzner), avec la base du serveur. C'est là qu'on lance les bots
              du paper trading et les bots réels.
            </dd>
            <dt className="font-medium">Local</dt>
            <dd className="text-muted-foreground">
              Ton ordinateur, avec ta base locale (séparée de celle du serveur). Un bot lancé ici ne tourne que tant que
              ton backend local tourne, et un bot réel y passe de vrais ordres sur le même compte Coinbase. Pratique
              pour essayer l'interface ; avec <code className={code}>USE_SANDBOX=True</code> dans{' '}
              <code className={code}>backend/.env</code>, tout y est simulé.
            </dd>
          </dl>
          {!SERVER_API_CONFIGURED && (
            <Memo title="Brancher le choix « Serveur »">
              Ajouter l'adresse de l'API du serveur dans <code className={code}>frontend/.env.local</code> (fichier non
              commité), puis relancer <code className={code}>npm run dev</code> :
              <pre className="mt-2 overflow-x-auto rounded-md bg-muted p-3 font-mono text-xs text-foreground">
                VITE_SERVER_API_URL=https://&lt;ip du serveur&gt;/botox
              </pre>
            </Memo>
          )}
          <ul className="list-disc space-y-2 pl-5 text-muted-foreground marker:text-muted-foreground">
            <li>
              <strong className="text-foreground">Le serveur doit avoir la dernière version</strong> du backend
              (<code className={code}>ssh botserver</code>, <code className={code}>git pull</code>,{' '}
              <code className={code}>docker compose up --build -d</code>). Sinon le badge affiche « pas à jour » et le
              lancement de bots est bloqué : l'ancienne version créerait un bot réel même en simulation.
            </li>
            <li>
              Le serveur n'accepte que ton adresse IP (nginx), et l'interface locale (
              <code className={code}>http://localhost:5173</code>, autorisée par défaut dans{' '}
              <code className={code}>CORS_ORIGINS</code>). Si le navigateur refuse le certificat HTTPS, ouvrir une fois{' '}
              <code className={code}>https://&lt;ip&gt;/botox/docs</code> pour l'accepter.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>L'interface</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-6 gap-y-3 text-sm md:grid-cols-[10rem_1fr]">
            <dt className="font-medium">Local / Serveur</dt>
            <dd className="text-muted-foreground">
              Backend auquel parle l'interface : ton ordinateur ou le serveur Hetzner. Tout le reste de la page (bots,
              ordres, lancement) concerne ce backend.
            </dd>
            <dt className="font-medium">Badge en haut</dt>
            <dd className="text-muted-foreground">
              Mode de ce backend. « en simulation » : tous les bots sont simulés. « en réel » : chaque bot est simulé ou
              réel selon le curseur choisi à son lancement. « pas à jour » : le lancement de bots est bloqué.
            </dd>
            <dt className="font-medium">Bots</dt>
            <dd className="text-muted-foreground">
              Le solde du compte Coinbase réel, les bots actifs (mode, position en cours, paramètres, bouton Stop), le lancement d'un bot, tous les bots
              en base (arrêtés compris, boutons Restart et Delete). Statuts : running, stopped, not loaded (en cours en
              base mais pas relancé au démarrage), archived.
            </dd>
            <dt className="font-medium">Reporting</dt>
            <dd className="text-muted-foreground">
              L'évolution de la valeur du compte Coinbase, ton palier de frais Coinbase, puis les résultats des bots, simulés ou réels (jamais mélangés) : gain réalisé net de frais (payés, ou estimés pour les ordres simulés), frais de chaque ordre et export CSV, positions
              ouvertes au prix actuel, courbe du gain cumulé, détail par bot et historique des ordres.
            </dd>
            <dt className="font-medium">Backtests</dt>
            <dd className="text-muted-foreground">Résultats des backtests sur années non vues, avec les graphiques.</dd>
            <dt className="font-medium">Mémo</dt>
            <dd className="text-muted-foreground">Cette page.</dd>
          </dl>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>L'API</CardTitle>
          <CardDescription>
            Adresse : <code className={code}>{API_URL}</code> · documentation interactive :{' '}
            <a href={`${API_URL}/docs`} className="underline underline-offset-4" target="_blank" rel="noreferrer">
              {API_URL}/docs
            </a>
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-16"></TableHead>
                <TableHead>Route</TableHead>
                <TableHead>Rôle</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {API_ROUTES.map(([method, route, role]) => (
                <TableRow key={`${method} ${route}`}>
                  <TableCell className="font-mono text-xs text-muted-foreground">{method}</TableCell>
                  <TableCell className="font-mono text-xs">{route}</TableCell>
                  <TableCell className="whitespace-normal text-muted-foreground">{role}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="space-y-2 text-sm">
            <p className="font-medium">Lancer un bot simulé sans l'interface</p>
            <pre className="overflow-x-auto rounded-md bg-muted p-3 font-mono text-xs">{curl}</pre>
            <p className="text-muted-foreground">
              <code className={code}>paper_trading</code> vaut <code className={code}>true</code> par défaut : un bot
              lancé sans ce champ est simulé. <code className={code}>risk_per_trade</code> est une fraction (0.01 = 1 %).
            </p>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Bon à savoir</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="list-disc space-y-2 pl-5 text-sm text-muted-foreground marker:text-muted-foreground">
            <li>
              <strong className="text-foreground">Un bot simulé reste simulé</strong>, même après un redémarrage du
              serveur en mode réel : il n'a jamais acheté de vraies cryptos.
            </li>
            <li>
              <strong className="text-foreground">Les bots réels partagent le même solde</strong> (EUR pour BTC/EUR,
              ETH/EUR, SOL/EUR) : chacun calcule son achat sur ce qui reste. Avec plusieurs bots à 100 %, le premier
              qui achète prend tout et les autres échouent faute de fonds. Au plus ~33 % chacun pour 3 bots. En
              simulation, chaque bot a son propre capital fictif.
            </li>
            <li>
              <strong className="text-foreground">Le capital fictif ne baisse pas</strong> après un achat : il sert
              seulement à calculer la taille de chaque achat.
            </li>
            <li>
              <strong className="text-foreground">Pas de stop en cours de journée</strong> pour « {recommended.label} » :
              la vente a lieu à la clôture, quand le prix passe sous son plus bas des 20 jours, comme dans le backtest.
            </li>
            <li>
              <strong className="text-foreground">Arrêter un bot ne vend rien</strong> : en réel, les cryptos achetées
              restent sur le compte.
            </li>
            <li>
              <strong className="text-foreground">Les positions survivent aux redémarrages</strong> du serveur (mise à
              jour Docker…) : les bots actifs sont relancés avec leur position.
            </li>
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}
