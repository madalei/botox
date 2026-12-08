import { Badge } from '@/components/ui/badge'
import type { BotState } from '@/types/bot'

const amount = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 })
const quantity = new Intl.NumberFormat('fr-FR', { maximumSignificantDigits: 4 })

/** simulé / réel ; « ? » si le backend ne le dit pas (version antérieure au paper trading par bot). */
export function ModeBadge({ paper }: { paper: boolean | undefined }) {
  if (paper === undefined) return <Badge variant="outline" title="Backend pas à jour : mode inconnu">?</Badge>
  return paper ? <Badge variant="simulated">simulé</Badge> : <Badge variant="destructive">réel</Badge>
}

/** Position en cours : quantité et prix d'achat, ou en attente. */
export function Position({ state, symbol }: { state: BotState | null | undefined; symbol: string }) {
  const [base, quote] = symbol.split('/')
  if (!state) return <span className="text-muted-foreground">—</span>
  if (!state.is_position_open) return <span className="text-muted-foreground">en attente d'un signal</span>
  return (
    <>
      <span className="block">
        {quantity.format(Number(state.position_size))} {base}
      </span>
      <span className="block text-xs text-muted-foreground">
        achetés à {amount.format(Number(state.entry_price))} {quote}
      </span>
    </>
  )
}

