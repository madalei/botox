"""
La stratégie du bot (TrendVolatilityStrategy), rejouée bougie par bougie comme en live, prend exactement les trades
du modèle validé hors échantillon (vol_trend.run_entry_sized) : même date, même prix, même taille, sur l'historique
réel BTC/ETH/SOL. Sans ce test, le walk-forward validerait un modèle que le bot n'exécute pas.

Données : voir test_moving_avg_walk_forward.py (bougies 1d depuis 2019-01) ; ignoré si elles manquent.
"""
import logging

import pandas as pd
import pytest

from app.bots.strategies.trend_volatility import TrendVolatilityStrategy
from app.infrastructure.adapters.historical_exchange import HistoricalExchange
from tests.backtests.coinbase.market import FEE_RATE, load_period
from tests.backtests.validation import candle_dates
from tests.backtests.vol_trend import VolTrendConfig, run_entry_sized

logging.disable(logging.CRITICAL)

CASES = [
    ("BTC-EUR", VolTrendConfig("donchian", 55, 20, target_vol=0.40)),  # défaut du bot
    ("ETH-EUR", VolTrendConfig("donchian", 20, 10, target_vol=0.0)),
    ("SOL-EUR", VolTrendConfig("sma", 50, target_vol=0.60)),
]


async def replay(candles: pd.DataFrame, strategy: TrendVolatilityStrategy) -> pd.Series:
    """Capital (1.0 au départ) jour par jour, chaque achat pour la part du cash décidée par la stratégie, frais compris."""
    exchange = HistoricalExchange(candles)
    cash, units, curve = 1.0, 0.0, []
    while exchange.tick():
        order = await strategy.generate_signals(exchange, capital=cash)
        if order and order.side == "BUY":
            cash -= order.amount * order.price
            units = order.amount * (1 - FEE_RATE)
        elif order and order.side == "SELL":
            cash += units * order.price * (1 - FEE_RATE)
            units = 0.0
        curve.append(cash + units * exchange.get_price(strategy.symbol))
    return pd.Series(curve, index=candle_dates(candles))


@pytest.mark.asyncio
@pytest.mark.parametrize("asset, config", CASES, ids=[asset for asset, _ in CASES])
async def test_bot_strategy_matches_the_validated_model(asset, config):
    candles = load_period(asset, "1d", 2019, 2026)
    if candles.empty:
        pytest.skip("No 1d candles, see test_moving_avg_walk_forward.py")
    strategy = TrendVolatilityStrategy(
        symbol=asset.replace("-", "/"), timeframe="1d", signal=config.signal, entry_window=config.n,
        exit_window=config.m, target_vol=config.target_vol, vol_window=config.vol_window, risk_per_trade=1.0,
    )

    bot_curve = await replay(candles, strategy)
    model = run_entry_sized(candles, config, FEE_RATE)

    print(f"\n  {asset} {config.name} : bot {bot_curve.iloc[-1]:.4f}, modèle {model.curve.iloc[-1]:.4f}, "
          f"{len(model.entry_dates)} achats")
    assert len(model.entry_dates) > 3
    pd.testing.assert_series_equal(bot_curve, model.curve, check_names=False, rtol=1e-9)
