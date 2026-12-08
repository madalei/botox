// Mirrors BotStatus in backend/app/bots/base.py
export type BotStatus = 'created' | 'running' | 'paused' | 'stopped'

// Mirrors RunningBot in backend/app/api/queries/bots.py
export type RunningBot = {
  bot_id: string
  status: BotStatus
  strategy: string
  params: Record<string, unknown>
  // Absents si le backend est antérieur au paper trading par bot
  paper_trading?: boolean // ordres simulés, jamais envoyés à l'exchange
  capital?: number // capital fictif du paper trading
  check_interval?: number
  state?: BotState
  // Bot réel : dernière lecture du solde ratée (il achète alors sur son capital fixe), null si elle a réussi
  balance_error?: string | null
  balance_checked_at?: string | null
}

// Mirrors StoredBot in backend/app/api/queries/bots.py (GET /bots) : bot enregistré en base
export type StoredBot = {
  id: string
  strategy: string
  status: string // "R" en cours, "S" arrêté
  params: Record<string, unknown>
  state: BotState | null // null : créé avant la sauvegarde de la position, pas relancé au démarrage
  created_at: string
}

// Position en cours, voir get_state() des stratégies
export type BotState = {
  is_position_open?: boolean
  entry_price?: number
  position_size?: number
  last_signal?: string | null
  [key: string]: unknown
}

// Mirrors GET /system/status (backend/app/api/queries/system.py)
export type SystemStatus = {
  exchange: string
  sandbox_mode: boolean
  environment: string
}
