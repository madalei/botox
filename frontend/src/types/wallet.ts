// Mirrors app/services/wallet.py (GET /wallet, GET /wallet/history)
export type WalletAsset = {
  currency: string
  total: number
  free: number
  price: number | null // en devise de référence (EUR), null si pas de paire <devise>/EUR
  value: number | null
}

export type Wallet = {
  taken_at: string
  quote: string
  // Portefeuille Coinbase de la clé : les soldes sont les siens, pas ceux de tout le compte
  portfolio: { uuid: string | null; name: string | null; type: string | null } | null
  total_value: number
  assets: WalletAsset[]
  unpriced: string[]
}

export type WalletHistory = {
  quote: string
  points: { taken_at: string; total_value: number }[]
}
