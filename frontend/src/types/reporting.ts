// Mirrors build_report() in backend/app/services/reporting.py (GET /reporting)
export type ReportingMode = 'paper' | 'real'

export type ReportingTotals = {
  realized_pnl: number
  unrealized_pnl: number
  trades: number
  wins: number
  bots: number
  running_bots: number
  open_positions: number
  failed_orders: number
  orders: number
  unpriced_positions: number
}

export type OpenPosition = {
  amount: number
  entry_price: number
  opened_at: string
  cost: number
  current_price: number | null
  unrealized_pnl: number | null
  unrealized_pct: number | null
}

export type ReportingBot = {
  bot_id: string
  symbol: string
  quote: string
  strategy: string
  designation: string | null
  status: string
  running: boolean
  paper: boolean
  trades: number
  wins: number
  realized_pnl: number
  realized_pct: number | null
  open_position: OpenPosition | null
  orders: number
  failed_orders: number
  orphan_sells: number
  last_order_at: string | null
}

export type ReportingOrder = {
  id: string
  bot_id: string
  symbol: string
  quote: string
  side: 'BUY' | 'SELL'
  price: number
  amount: number
  value: number
  status: string
  created_at: string
  paper: boolean
}

export type PnlPoint = { date: string; cumulative_pnl: number; bot_id: string }

export type Reporting = {
  generated_at: string
  sandbox_mode: boolean
  fee_rate: number
  totals: Record<ReportingMode, Record<string, ReportingTotals>> // mode -> devise -> totaux
  bots: ReportingBot[]
  orders: ReportingOrder[]
  pnl_series: Record<ReportingMode, Record<string, PnlPoint[]>> // mode -> devise -> gain réalisé cumulé
}
