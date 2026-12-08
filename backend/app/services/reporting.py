"""
Reporting des bots (GET /reporting, onglet Reporting du frontend) : résultats des trades à partir des ordres en base.

Pour chaque bot, les ordres exécutés sont pris dans l'ordre : un BUY ouvre une position, le SELL suivant la ferme
(trade clôturé). Un BUY sans SELL est la position ouverte, valorisée au prix actuel. Résultats nets des frais
estimés (taker Coinbase, par côté) : les ordres ne gardent pas les frais réellement payés.
Simulé et réel ne sont jamais additionnés, ni des devises différentes (EUR, USDT...) : les totaux et la courbe
de gain sont par mode puis par devise de cotation.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional

FEE_RATE = 0.006  # Coinbase Advanced Trade, taker, par côté (estimation, même valeur que les backtests)
MODES = ("paper", "real")


@dataclass(frozen=True)
class ClosedTrade:
    bot_id: str
    buy_at: datetime
    sell_at: datetime
    buy_price: float
    sell_price: float
    amount: float
    pnl: float
    pnl_pct: float


def bot_is_paper(bot, sandbox_mode: bool) -> bool:
    """Mode effectif d'un bot : paper trading, ou serveur en sandbox (tout y est simulé)."""
    return bool((bot.params or {}).get("paper_trading", False)) or sandbox_mode


def order_is_paper(order, bot_paper: bool) -> bool:
    """Mode enregistré sur l'ordre ; pour un ordre antérieur à la colonne paper, celui de son bot."""
    return bot_paper if order.paper is None else bool(order.paper)


def trade_pnl(buy_value: float, sell_value: float, fee_rate: float) -> float:
    return sell_value * (1 - fee_rate) - buy_value * (1 + fee_rate)


def pair_trades(bot_id: str, orders: Iterable, fee_rate: float) -> tuple[list[ClosedTrade], Optional[object], int]:
    """
    Ordres exécutés d'un bot → (trades clôturés, BUY encore ouvert ou None, ventes sans achat).
    Une vente sans achat (ex. position ouverte avant l'historique) n'est pas comptée dans les résultats.
    """
    trades, open_buy, orphan_sells = [], None, 0
    for order in sorted(orders, key=lambda o: o.created_at):
        if order.status != "EXECUTED":
            continue
        if order.side == "BUY" and open_buy is None:
            open_buy = order
        elif order.side == "SELL":
            if open_buy is None:
                orphan_sells += 1
                continue
            buy_value = float(open_buy.amount) * float(open_buy.price)
            sell_value = float(order.amount) * float(order.price)
            pnl = trade_pnl(buy_value, sell_value, fee_rate)
            trades.append(ClosedTrade(
                bot_id=bot_id,
                buy_at=open_buy.created_at,
                sell_at=order.created_at,
                buy_price=float(open_buy.price),
                sell_price=float(order.price),
                amount=float(order.amount),
                pnl=pnl,
                pnl_pct=pnl / buy_value * 100 if buy_value else 0.0,
            ))
            open_buy = None
    return trades, open_buy, orphan_sells


def build_report(
    bots: list,
    orders: list,
    running_ids: set[str],
    prices: dict[str, Optional[float]],
    sandbox_mode: bool,
    fee_rate: float = FEE_RATE,
) -> dict:
    """
    bots / orders : lignes des tables bots et orders ; running_ids : bots chargés par le BotManager ;
    prices : prix actuel par symbole (None si indisponible), pour valoriser les positions ouvertes.
    """
    orders_by_bot = defaultdict(list)
    for order in orders:
        orders_by_bot[order.bot_id].append(order)

    bot_rows, order_rows = [], []
    trades_by_group = defaultdict(list)  # (mode, devise) -> trades clôturés
    totals = {mode: defaultdict(lambda: {
        "realized_pnl": 0.0, "unrealized_pnl": 0.0, "trades": 0, "wins": 0, "bots": 0, "running_bots": 0,
        "open_positions": 0, "failed_orders": 0, "orders": 0, "unpriced_positions": 0,
    }) for mode in MODES}

    for bot in sorted(bots, key=lambda b: b.created_at, reverse=True):
        paper = bot_is_paper(bot, sandbox_mode)
        mode = "paper" if paper else "real"
        symbol = (bot.params or {}).get("symbol", "")
        quote = symbol.split("/")[1] if "/" in symbol else ""
        total = totals[mode][quote]
        bot_orders = orders_by_bot.get(bot.id, [])
        trades, open_buy, orphan_sells = pair_trades(bot.id, bot_orders, fee_rate)
        trades_by_group[(mode, quote)] += trades

        open_position = None
        if open_buy is not None:
            amount, entry_price = float(open_buy.amount), float(open_buy.price)
            current_price = prices.get(symbol)
            unrealized = None
            if current_price is not None:
                unrealized = trade_pnl(amount * entry_price, amount * current_price, fee_rate)
                total["unrealized_pnl"] += unrealized
            else:
                total["unpriced_positions"] += 1
            open_position = {
                "amount": amount,
                "entry_price": entry_price,
                "opened_at": open_buy.created_at,
                "cost": amount * entry_price,
                "current_price": current_price,
                "unrealized_pnl": unrealized,
                "unrealized_pct": unrealized / (amount * entry_price) * 100 if unrealized is not None else None,
            }
            total["open_positions"] += 1

        realized = sum(t.pnl for t in trades)
        invested = sum(t.amount * t.buy_price for t in trades)
        failed = sum(o.status == "FAILED" for o in bot_orders)
        running = bot.id in running_ids
        total["realized_pnl"] += realized
        total["trades"] += len(trades)
        total["wins"] += sum(t.pnl > 0 for t in trades)
        total["bots"] += 1
        total["running_bots"] += running
        total["failed_orders"] += failed
        total["orders"] += len(bot_orders)

        bot_rows.append({
            "bot_id": bot.id,
            "symbol": symbol,
            "quote": quote,
            "strategy": bot.strategy,
            "designation": (bot.params or {}).get("designation"),
            "status": bot.status,
            "running": running,
            "paper": paper,
            "trades": len(trades),
            "wins": sum(t.pnl > 0 for t in trades),
            "realized_pnl": realized,
            "realized_pct": realized / invested * 100 if invested else None,
            "open_position": open_position,
            "orders": len(bot_orders),
            "failed_orders": failed,
            "orphan_sells": orphan_sells,
            "last_order_at": max((o.created_at for o in bot_orders), default=None),
        })

        for order in bot_orders:
            order_rows.append({
                "id": str(order.id),
                "bot_id": bot.id,
                "symbol": order.symbol,
                "quote": quote,
                "side": order.side,
                "price": float(order.price),
                "amount": float(order.amount),
                "value": float(order.price) * float(order.amount),
                "status": order.status,
                "created_at": order.created_at,
                "paper": order_is_paper(order, paper),
            })

    order_rows.sort(key=lambda row: row["created_at"], reverse=True)

    # Gain réalisé cumulé, à chaque vente, par mode et par devise
    pnl_series = {mode: {} for mode in MODES}
    for (mode, quote), trades in trades_by_group.items():
        cumulative, points = 0.0, []
        for trade in sorted(trades, key=lambda t: t.sell_at):
            cumulative += trade.pnl
            points.append({"date": trade.sell_at, "cumulative_pnl": cumulative, "bot_id": trade.bot_id})
        pnl_series[mode][quote] = points

    return {
        "generated_at": datetime.now(),
        "sandbox_mode": sandbox_mode,
        "fee_rate": fee_rate,
        "totals": {mode: dict(by_quote) for mode, by_quote in totals.items()},  # mode -> devise -> totaux
        "bots": bot_rows,
        "orders": order_rows,
        "pnl_series": pnl_series,
    }
