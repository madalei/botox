"""
Exchange-agnostic backtest engine: replay candles through a strategy and compute P&L.
Exchange-specific parts (CSV format, data folder, fee rate) live in binance/ and coinbase/.
"""
from dataclasses import dataclass
from datetime import datetime

import pandas as pd
from app.infrastructure.adapters.historical_exchange import HistoricalExchange
from app.models.order import Order


async def run_backtest(candles: pd.DataFrame, strategy, capital: float = 1000.0) -> list[Order]:
    """
    Replay candles through the strategy using HistoricalExchange.
    Returns the list of Order signals generated.
    If the backtest ends with an open position, it is closed at the last candle price.
    """
    exchange = HistoricalExchange(candles)
    orders = []

    while exchange.tick():
        signal = await strategy.generate_signals(exchange, capital=capital)
        if signal:
            orders.append(signal)

    # Close any open position at the final candle price so it is included in P&L
    buys = [o for o in orders if o.side == "BUY"]
    sells = [o for o in orders if o.side == "SELL"]
    if len(buys) > len(sells):
        last_price = float(candles.iloc[-1]["close"])
        orders.append(Order(
            bot_id="",
            symbol=buys[-1].symbol,
            side="SELL",
            amount=buys[-1].amount,
            price=last_price,
            created_at=datetime.now(),
        ))

    return orders


@dataclass(frozen=True)
class Trade:
    """Un aller-retour : indices des bougies d'achat et de vente dans le DataFrame rejoué, et prix."""
    entry_index: int
    entry_price: float
    exit_index: int
    exit_price: float


async def run_backtest_trades(candles: pd.DataFrame, strategy) -> list[Trade]:
    """
    Comme run_backtest, mais renvoie les trades avec l'indice de leurs bougies, pour tracer la courbe de capital.
    Une position encore ouverte à la fin est fermée à la clôture de la dernière bougie.
    """
    exchange = HistoricalExchange(candles)
    trades, entry = [], None
    while exchange.tick():
        order = await strategy.generate_signals(exchange)
        if order is None:
            continue
        index = exchange.cursor - 1
        if order.side == "BUY":
            entry = (index, float(order.price))
        elif entry is not None:
            trades.append(Trade(entry[0], entry[1], index, float(order.price)))
            entry = None
    if entry is not None:
        trades.append(Trade(entry[0], entry[1], len(candles) - 1, float(candles.iloc[-1]["close"])))
    return trades


def compute_pnl(orders, fee_rate: float):
    """
    Compute P&L by pairing each BUY with the next SELL, net of fees.
    Fees are paid on both sides: fee_rate × price × amount on the BUY and on the SELL.
    Returns (net_pnl, fees, completed_trades).
    """
    gross_pnl = 0.0
    fees = 0.0
    completed_trades = 0
    buys = [o for o in orders if o.side == "BUY"]
    sells = [o for o in orders if o.side == "SELL"]

    for buy, sell in zip(buys, sells):
        amount = float(buy.amount)
        gross_pnl += (float(sell.price) - float(buy.price)) * amount
        fees += (float(buy.price) + float(sell.price)) * amount * fee_rate
        completed_trades += 1

    return gross_pnl - fees, fees, completed_trades


def assert_alternating_sides(orders):
    """The strategy must never open a second position while one is already open."""
    for i in range(len(orders) - 1):
        assert orders[i].side != orders[i + 1].side, (
            f"Two consecutive {orders[i].side} orders at index {i} — position tracking broken"
        )


def compounded_return_pct(orders, fee_rate: float) -> float:
    """
    Rendement en % si on investit tout le capital à chaque trade et qu'on réinvestit les gains.
    Indépendant de la mise : comparable directement au rendement du buy & hold.
    Chaque aller-retour multiplie le capital par (vente / achat) × (1 - fee_rate)², les frais étant payés des deux côtés.
    """
    capital = 1.0
    buys = [o for o in orders if o.side == "BUY"]
    sells = [o for o in orders if o.side == "SELL"]
    for buy, sell in zip(buys, sells):
        capital *= float(sell.price) / float(buy.price) * (1 - fee_rate) ** 2
    return (capital - 1) * 100
