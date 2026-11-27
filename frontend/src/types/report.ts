// Mirrors the JSON written by backend/tests/backtests/validation.py (walk_forward_report)
// and the summaries returned by GET /reports (backend/app/api/queries/reports.py)

export type ReportSummary = {
  id: string
  kind: 'walk_forward' | 'text' | 'json' | 'invalid'
  exchange: string
  name: string
  title: string
  created_at: string
}

export type PerformanceRow = {
  label: string
  total_pct: number
  annual_pct: number
  max_drawdown_pct: number
}

export type FoldRow = {
  label: string
  assets: string[]
  chosen: string
  chosen_pct: number
  reference_pct: number
  hold_pct: number
  trades: number
  best_in_test: string
}

export type WalkForwardReport = {
  id: string
  kind: 'walk_forward'
  title: string
  description: string
  created_at: string
  fee_rate: number
  reference: string
  assets: string[]
  period: string
  summary: PerformanceRow[]
  trades: number
  folds: FoldRow[]
  per_asset: { asset: string; since: string; chosen_pct: number; hold_pct: number }[]
  fixed_configs: { config: string; total_pct: number; annual_pct: number; max_drawdown_pct: number }[]
  curves: {
    dates: string[]
    equity: Record<string, number[]>
    drawdown: Record<string, number[]>
  }
}

export type TextReport = {
  id: string
  kind: 'text'
  title: string
  content: string
}

export type Report = WalkForwardReport | TextReport
