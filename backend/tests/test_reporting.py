"""GET /reporting : résultats des bots calculés à partir des ordres (app/services/reporting.py)."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.queries import reporting as reporting_route
from app.bots.base import BaseBot
from app.bots.strategies.trend_volatility import TrendVolatilityStrategy
from app.infrastructure.adapters.database import get_db
from app.models.order import Order
from app.repositories.bot_repository import BotRepository
from app.services.reporting import build_report, pair_trades

T0 = datetime(2026, 12, 1, 1, 0)
FEE = 0.01


def order(side, price, amount=1.0, day=0, status="EXECUTED", paper=None, bot_id="bot"):
    return SimpleNamespace(id=f"{bot_id}-{day}-{side}", bot_id=bot_id, symbol="BTC/EUR", side=side, price=price,
                           amount=amount, status=status, created_at=T0 + timedelta(days=day), paper=paper)


def bot(bot_id="bot", paper=None, day=0):
    params = {"symbol": "BTC/EUR", "designation": "Donchian"}
    if paper is not None:
        params["paper_trading"] = paper
    return SimpleNamespace(id=bot_id, strategy="TrendVolatilityStrategy", status="R", params=params,
                           created_at=T0 + timedelta(days=day))


def test_buy_then_sell_is_a_closed_trade_net_of_fees():
    trades, open_buy, orphans = pair_trades("bot", [order("SELL", 120, day=2), order("BUY", 100, day=1)], FEE)

    assert open_buy is None and orphans == 0
    [trade] = trades
    assert trade.pnl == pytest.approx(120 * 0.99 - 100 * 1.01)
    assert trade.pnl_pct == pytest.approx((120 * 0.99 - 100 * 1.01) / 100 * 100)


def test_failed_orders_and_sells_without_buy_are_not_trades():
    trades, open_buy, orphans = pair_trades("bot", [
        order("SELL", 90, day=0),                    # vente sans achat
        order("BUY", 100, day=1, status="FAILED"),   # refusé par l'exchange
        order("BUY", 100, day=2),
    ], FEE)

    assert trades == [] and orphans == 1
    assert open_buy.created_at == T0 + timedelta(days=2)


def test_report_values_open_positions_and_keeps_paper_and_real_apart():
    bots = [bot("paper-bot", paper=True, day=1), bot("real-bot", paper=False)]
    orders = [
        order("BUY", 100, day=1, bot_id="paper-bot", paper=True),
        order("SELL", 130, day=2, bot_id="paper-bot", paper=True),
        order("BUY", 110, day=3, bot_id="paper-bot", paper=True),
        order("BUY", 100, day=1, bot_id="real-bot", paper=False),
    ]

    report = build_report(bots, orders, running_ids={"paper-bot"}, prices={"BTC/EUR": 120.0}, sandbox_mode=False, fee_rate=FEE)

    paper, real = report["totals"]["paper"]["EUR"], report["totals"]["real"]["EUR"]
    assert paper["realized_pnl"] == pytest.approx(130 * 0.99 - 100 * 1.01)
    assert paper["trades"] == 1 and paper["wins"] == 1 and paper["running_bots"] == 1
    assert paper["unrealized_pnl"] == pytest.approx(120 * 0.99 - 110 * 1.01)
    assert real["realized_pnl"] == 0 and real["trades"] == 0
    assert real["unrealized_pnl"] == pytest.approx(120 * 0.99 - 100 * 1.01)

    paper_bot = next(b for b in report["bots"] if b["bot_id"] == "paper-bot")
    assert paper_bot["paper"] is True and paper_bot["running"] is True
    assert paper_bot["open_position"]["entry_price"] == 110
    assert [p["cumulative_pnl"] for p in report["pnl_series"]["paper"]["EUR"]] == [pytest.approx(130 * 0.99 - 100 * 1.01)]
    assert report["pnl_series"]["real"] == {"EUR": []}
    assert [o["created_at"] for o in report["orders"]] == sorted((o["created_at"] for o in report["orders"]), reverse=True)


def test_totals_are_split_by_quote_currency():
    usdt_bot = SimpleNamespace(**{**vars(bot("usdt", paper=True)), "params": {"symbol": "BTC/USDT", "paper_trading": True}})
    report = build_report(
        [bot("eur", paper=True), usdt_bot],
        [order("BUY", 100, day=1, bot_id="eur"), order("SELL", 110, day=2, bot_id="eur"),
         order("BUY", 100, day=1, bot_id="usdt"), order("SELL", 90, day=2, bot_id="usdt")],
        set(), {}, sandbox_mode=False, fee_rate=0.0,
    )

    assert report["totals"]["paper"]["EUR"]["realized_pnl"] == pytest.approx(10)
    assert report["totals"]["paper"]["USDT"]["realized_pnl"] == pytest.approx(-10)
    assert set(report["pnl_series"]["paper"]) == {"EUR", "USDT"}


def test_mode_of_old_bots_and_orders():
    # Bot d'avant le paper trading par bot : réel, sauf sur un serveur en sandbox ; ordre sans mode : celui du bot
    report = build_report([bot("old")], [order("BUY", 100, bot_id="old")], set(), {}, sandbox_mode=False)
    assert report["bots"][0]["paper"] is False and report["orders"][0]["paper"] is False

    sandbox = build_report([bot("old")], [order("BUY", 100, bot_id="old")], set(), {}, sandbox_mode=True)
    assert sandbox["bots"][0]["paper"] is True and sandbox["orders"][0]["paper"] is True


def test_position_without_price_is_listed_but_not_valued():
    report = build_report([bot(paper=True)], [order("BUY", 100, paper=True)], set(), {"BTC/EUR": None}, sandbox_mode=False)

    assert report["bots"][0]["open_position"]["unrealized_pnl"] is None
    assert report["totals"]["paper"]["EUR"]["unpriced_positions"] == 1


def test_get_reporting_reads_the_database_and_the_current_price(test_db):
    repository = BotRepository(test_db)
    repository.create_bot(BaseBot(bot_id="test-reporting-bot", strategy=TrendVolatilityStrategy(), paper_trading=True))
    test_db.add(Order(bot_id="test-reporting-bot", symbol="BTC/EUR", side="BUY", price=50_000, amount=0.01,
                      status="EXECUTED", paper=True))
    test_db.commit()

    app = FastAPI()
    app.include_router(reporting_route.router)
    app.dependency_overrides[get_db] = lambda: test_db
    app.state.exchange = MagicMock(get_price=AsyncMock(return_value=55_000.0))
    app.state.bot_manager = MagicMock(list_running_bots=MagicMock(return_value=[{"bot_id": "test-reporting-bot"}]))

    report = TestClient(app).get("/reporting").json()

    row = next(b for b in report["bots"] if b["bot_id"] == "test-reporting-bot")
    assert row["running"] is True and row["paper"] is True
    assert row["open_position"]["current_price"] == 55_000
    app.state.exchange.get_price.assert_awaited_with("BTC/EUR")
