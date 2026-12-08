// Mirrors parse_fee_summary() in backend/app/services/fees.py (GET /fees/summary)
export type FeeSummary = {
  pricing_tier: string | null
  taker_fee_rate: number | null // ordres au marché (ceux des bots)
  maker_fee_rate: number | null // ordres à cours limité
  total_volume: number // USD, volume qui fixe le palier
  total_fees: number // USD
  next_tier: {
    pricing_tier: string
    taker_fee_rate: number | null
    maker_fee_rate: number | null
    volume_from: number | null
  } | null
}
