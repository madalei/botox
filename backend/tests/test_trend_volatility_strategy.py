"""TrendVolatilityStrategy : achat sur tendance avec taille selon la volatilité, revente complète, live et redémarrage."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.commands import bots as bots_commands
from app.bots.bot_factory import build_bot_from_orm
from app.bots.strategies.indicators import volatility_scale
from app.bots.strategies.trend_volatility import TrendVolatilityStrategy
from app.infrastructure.adapters.historical_exchange import HistoricalExchange

LIVE_START = pd.Timestamp("2026-01-01", tz="UTC")


def candles(closes, start=LIVE_START) -> pd.DataFrame:
    """Bougies journalières avec timestamps pandas (comme le CoinbaseAdapter), open = high = low = close."""
    closes = [float(c) for c in closes]
    return pd.DataFrame({
        "timestamp": pd.date_range(start, periods=len(closes), freq="D"),
        "open": closes, "high": closes, "low": closes, "close": closes, "volume": 1.0,
    })


def exchange_at(frame: pd.DataFrame, index: int, monkeypatch, forming: bool = False) -> HistoricalExchange:
    """Historique vu le jour index : bougie index close (forming=False) ou encore en cours (forming=True)."""
    now = frame["timestamp"].iloc[index] + (pd.Timedelta(hours=12) if forming else pd.Timedelta(days=1, hours=1))
    monkeypatch.setattr(TrendVolatilityStrategy, "_now_ms", staticmethod(lambda: now.value // 1_000_000))
    exchange = HistoricalExchange(frame)
    exchange.cursor = index + 1
    return exchange


def donchian(**params) -> TrendVolatilityStrategy:
    return TrendVolatilityStrategy(**{"entry_window": 3, "exit_window": 2, "target_vol": 0.0, "risk_per_trade": 0.5, **params})


# Plat à 100, cassure à 110 (jour 4), hausse, puis passage sous le plus bas des 2 jours précédents (jour 7)
BREAKOUT = [100, 100, 100, 100, 110, 120, 125, 105]


@pytest.mark.asyncio
async def test_buys_on_breakout_with_risk_share_of_capital(monkeypatch):
    frame = candles(BREAKOUT)
    strategy = donchian()

    assert await strategy.generate_signals(exchange_at(frame, 3, monkeypatch), capital=1000) is None
    order = await strategy.generate_signals(exchange_at(frame, 4, monkeypatch), capital=1000)

    assert order.side == "BUY"
    assert order.price == 110
    assert order.amount == pytest.approx(1000 * 0.5 / 110)


@pytest.mark.asyncio
async def test_sells_the_whole_position_below_the_exit_low(monkeypatch):
    frame = candles(BREAKOUT)
    strategy = donchian()
    orders = []
    for day in range(len(BREAKOUT)):
        order = await strategy.generate_signals(exchange_at(frame, day, monkeypatch), capital=1000)
        if order:
            orders.append(order)

    assert [o.side for o in orders] == ["BUY", "SELL"]
    assert orders[1].price == 105
    assert orders[1].amount == orders[0].amount
    assert strategy.get_state()["is_position_open"] is False


@pytest.mark.asyncio
async def test_buy_size_is_reduced_by_the_volatility_scale(monkeypatch):
    # Prix agités (+10 % / -10 %) puis cassure : l'achat est réduit à capital × risk × échelle
    closes = [100 * (1.1 if i % 2 else 1.0) for i in range(12)] + [130]
    frame = candles(closes)
    strategy = donchian(target_vol=0.5, vol_window=10)

    order = await strategy.generate_signals(exchange_at(frame, 12, monkeypatch), capital=1000)

    scale = volatility_scale(pd.Series(closes), 0.5, 10).iloc[-1]
    assert 0 < scale < 1
    assert order.amount == pytest.approx(1000 * 0.5 * scale / 130)


@pytest.mark.asyncio
async def test_forming_candle_is_ignored_and_each_closed_candle_processed_once(monkeypatch):
    frame = candles(BREAKOUT)
    strategy = donchian()

    # Cassure sur la bougie 4 encore en cours : rien tant qu'elle n'est pas close
    assert await strategy.generate_signals(exchange_at(frame, 4, monkeypatch, forming=True), capital=1000) is None
    assert (await strategy.generate_signals(exchange_at(frame, 4, monkeypatch), capital=1000)).side == "BUY"
    # Même bougie, passage suivant : pas de second achat
    assert await strategy.generate_signals(exchange_at(frame, 4, monkeypatch), capital=1000) is None


@pytest.mark.asyncio
async def test_position_survives_a_restart(monkeypatch):
    frame = candles(BREAKOUT)
    strategy = donchian()
    buy = await strategy.generate_signals(exchange_at(frame, 4, monkeypatch), capital=1000)

    # Redémarrage : paramètres et état relus depuis la base (JSON)
    db_bot = SimpleNamespace(
        id="BOT_1",
        strategy=strategy.name,
        params=json.loads(json.dumps({**strategy.model_dump(), "check_interval": 900})),
        state=json.loads(json.dumps(strategy.get_state())),
    )
    restarted = build_bot_from_orm(db_bot).strategy

    assert isinstance(restarted, TrendVolatilityStrategy)
    assert await restarted.generate_signals(exchange_at(frame, 4, monkeypatch), capital=1000) is None
    sell = None
    for day in range(5, len(BREAKOUT)):
        sell = sell or await restarted.generate_signals(exchange_at(frame, day, monkeypatch), capital=1000)
    assert sell.side == "SELL"
    assert sell.amount == pytest.approx(buy.amount)


@pytest.mark.asyncio
async def test_not_enough_history_gives_no_signal(monkeypatch):
    frame = candles([100, 110])
    assert await donchian().generate_signals(exchange_at(frame, 1, monkeypatch), capital=1000) is None


def test_post_trend_volatility_bot_uses_the_validated_defaults():
    app = FastAPI()
    app.include_router(bots_commands.router)
    bot_manager = MagicMock(start_bot=AsyncMock())
    app.state.bot_manager = bot_manager
    repository = MagicMock()
    repository.create_bot.side_effect = lambda bot: SimpleNamespace(id=bot.bot_id, created_at="now")
    app.dependency_overrides[bots_commands.bot_repository_singleton] = lambda: repository

    response = TestClient(app).post("/bots/trend-volatility", json={"symbol": "ETH/EUR"})

    assert response.status_code == 200
    bot = bot_manager.register_bot.call_args.args[0]
    assert isinstance(bot.strategy, TrendVolatilityStrategy)
    assert bot.strategy.symbol == "ETH/EUR"
    assert (bot.strategy.signal, bot.strategy.entry_window, bot.strategy.exit_window) == ("donchian", 55, 20)
    assert bot.strategy.target_vol == 0.40
    assert bot.check_interval == 900
    bot_manager.start_bot.assert_awaited_once_with(bot.bot_id)
