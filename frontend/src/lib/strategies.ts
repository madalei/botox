// Stratégies qu'on peut lancer depuis l'interface, avec ce que les backtests en disent
// (walk-forward BTC/ETH/SOL 2021-01 → 2026-11, voir l'onglet Backtests)

export type StrategyChoice = {
  id: string // nom de la classe côté backend (RunningBot.strategy)
  route: string // route de création
  label: string
  summary: string
  backtest: string
  recommended?: boolean
}

export const STRATEGIES: StrategyChoice[] = [
  {
    id: 'TrendVolatilityStrategy',
    route: '/bots/trend-volatility',
    label: 'Tendance + volatilité',
    summary:
      "Achète quand le prix dépasse son plus haut des 55 derniers jours, revend tout sous son plus bas des 20 jours. Achat plus petit quand le marché est agité.",
    backtest: '+176 %, pire baisse -42 %',
    recommended: true,
  },
  {
    id: 'MovingAverageCrossoverStrategy',
    route: '/bots',
    label: 'Moyennes croisées 50/200',
    summary:
      'Achète quand la moyenne 50 jours passe au-dessus de la 200 jours, revend au croisement inverse ou 20 % sous le prix d’achat.',
    backtest: '+145 %, pire baisse -56 %',
  },
]

export const SYMBOLS = ['BTC/EUR', 'ETH/EUR', 'SOL/EUR'] as const

export const HOLD_BACKTEST = '+160 %, pire baisse -73 %'

export function strategyLabel(id: string): string {
  return STRATEGIES.find((s) => s.id === id)?.label ?? id
}
