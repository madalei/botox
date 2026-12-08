from datetime import datetime, timezone
from typing import Dict, Literal, Optional

import pandas as pandas
from pydantic import BaseModel, Field, PrivateAttr

from app.bots.strategies.candles import split_forming_candle, to_ms
from app.bots.strategies.indicators import trend_signal, volatility_scale
from app.infrastructure.adapters.market_data_provider_interface import MarketDataProviderInterface
from app.models.order import Order
from app.services.logging import bot_logger

# Coinbase renvoie au plus 300 bougies par requête : assez pour les fenêtres ci-dessous et pour que l'état
# du signal Donchian (qui dépend des cassures passées) soit le même que sur tout l'historique
HISTORY_LIMIT = 300


class TrendVolatilityStrategy(BaseModel):
    """
    Suivi de tendance avec taille de position selon la volatilité, validé hors échantillon
    (tests/backtests/coinbase/test_vol_sized_walk_forward.py) : sur BTC/ETH/SOL 2021-2026, +176 % et -42 % de pire
    baisse, contre +145 % / -56 % pour le croisement 50/200 SL 20 % et +160 % / -73 % en buy & hold.

    À chaque bougie close :
    - pas de position et signal de tendance à 1 : achat de capital × risk_per_trade × échelle de volatilité,
      échelle = min(1, target_vol / volatilité annualisée des vol_window dernières bougies). Plus le marché est
      agité, plus l'achat est petit. La taille est fixée à l'achat et ne change plus ensuite.
    - position ouverte et signal à 0 : revente de toute la quantité achetée.
    Signal par défaut (Donchian 55/20) : achat quand la clôture dépasse le plus haut des 55 clôtures précédentes,
    sortie quand elle passe sous le plus bas des 20 précédentes. La sortie Donchian sert de stop : il n'y a pas de
    stop loss séparé, et rien n'est vérifié sur la bougie en cours (comme dans le backtest).
    """

    name: str = "TrendVolatilityStrategy"
    designation: str = "Donchian 55/20 · vol 40 %"
    symbol: str = "BTC/EUR"
    timeframe: str = "1d"
    signal: Literal["sma", "mom", "donchian"] = "donchian"
    # sma / mom : fenêtre (bougies) ; donchian : fenêtre du plus haut à dépasser pour entrer
    entry_window: int = Field(default=55, ge=1)
    # donchian seulement : fenêtre du plus bas sous lequel sortir
    exit_window: int = Field(default=20, ge=0)
    # Volatilité annualisée visée, ex. 0.4 = 40 % ; 0 = pas de réduction (achat de capital × risk_per_trade)
    target_vol: float = Field(default=0.40, ge=0)
    vol_window: int = Field(default=30, ge=2)
    # Part maximale du solde disponible investie à chaque achat, avant la réduction selon la volatilité
    risk_per_trade: float = Field(default=0.01, gt=0, le=1)

    _is_position_open: bool = PrivateAttr(default=False)
    _entry_price: float = PrivateAttr(default=0.0)
    _position_size: float = PrivateAttr(default=0.0)
    _last_signal: Optional[str] = PrivateAttr(default=None)
    # Dernière bougie close déjà analysée (ms) : en live le bot passe plusieurs fois par bougie
    _last_candle_time: Optional[int] = PrivateAttr(default=None)

    @staticmethod
    def _now_ms() -> int:
        return int(datetime.now(timezone.utc).timestamp() * 1000)

    def _periods_per_year(self) -> int:
        return round(pandas.Timedelta(days=365) / pandas.Timedelta(self.timeframe))

    def get_state(self) -> Dict:
        return {
            "is_position_open": self._is_position_open,
            "entry_price": float(self._entry_price),
            "position_size": float(self._position_size),
            "last_signal": self._last_signal,
            "last_candle_time": self._last_candle_time,
        }

    def load_state(self, state: Optional[Dict]):
        state = state or {}
        self._is_position_open = state.get("is_position_open", False)
        self._entry_price = state.get("entry_price", 0.0)
        self._position_size = state.get("position_size", 0.0)
        self._last_signal = state.get("last_signal")
        self._last_candle_time = state.get("last_candle_time")

    async def generate_signals(self, market_data: MarketDataProviderInterface, capital: float = 1000.0) -> Optional[Order]:
        history_df = await market_data.get_history(self.symbol, self.timeframe, limit=HISTORY_LIMIT + 1)
        if history_df.empty:
            return None
        # Pas de préchauffage à attendre : tant que l'historique est trop court, le signal et l'échelle valent 0
        closed_df, _ = split_forming_candle(history_df, self.timeframe, self._now_ms())
        if closed_df.empty:
            return None

        candle_time = to_ms(closed_df["timestamp"].iloc[-1])
        if candle_time == self._last_candle_time:
            return None
        self._last_candle_time = candle_time

        close = closed_df["close"].astype(float).reset_index(drop=True)
        in_trend = trend_signal(close, self.signal, self.entry_window, self.exit_window).iloc[-1] == 1.0
        price = float(close.iloc[-1])

        if not self._is_position_open and in_trend:
            scale = float(volatility_scale(close, self.target_vol, self.vol_window, self._periods_per_year()).iloc[-1])
            if scale <= 0:
                return None
            amount = capital * self.risk_per_trade * scale / price
            self._is_position_open = True
            self._entry_price = price
            self._position_size = amount
            self._last_signal = "BUY"
            bot_logger.info(
                f"BUY  | {self.symbol} | price={price:.2f} | amount={amount:.6f}"
                f" | {self.risk_per_trade:.1%} × volatility scale {scale:.2f} of {capital:.2f}"
            )
            return self._order("BUY", price, amount)

        if self._is_position_open and not in_trend:
            amount = self._position_size
            pnl = (price - self._entry_price) * amount
            self._is_position_open = False
            self._last_signal = "SELL"
            bot_logger.info(
                f"SELL (trend exit) | {self.symbol} | price={price:.2f} | amount={amount:.6f}"
                f" | entry={self._entry_price:.2f} | pnl={pnl:+.2f} {self.symbol.split('/')[1]}"
            )
            return self._order("SELL", price, amount)

        return None

    def _order(self, side: str, price: float, amount: float) -> Order:
        return Order(bot_id="", symbol=self.symbol, side=side, amount=amount, price=price, created_at=datetime.now())
