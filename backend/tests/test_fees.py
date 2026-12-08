"""Frais : relecture sur Coinbase des frais réels, estimation des ordres simulés, résumé, reporting et export CSV."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.queries import fees as fees_route
from app.api.queries import orders as orders_route
from app.infrastructure.adapters.database import get_db
from app.repositories.order_repository import OrderRepository
from app.services import fees
from app.services.order_service import OrderService
from app.services.reporting import build_report, pair_trades
from tests.factories.bot_factory import create_bot_in_db
from tests.factories.order_factory import build_order

# Forme du transaction summary Coinbase (palier Intro)
SUMMARY = {
    "total_volume": 1234.5, "total_fees": 6.17,
    "fee_tier": {"pricing_tier": "Intro", "usd_from": "0", "usd_to": "10000",
                 "taker_fee_rate": "0.005", "maker_fee_rate": "0.0025"},
    "next_fee_tier": {"pricing_tier": "Advanced 1", "usd_from": "10000", "usd_to": "50000",
                      "taker_fee_rate": "0.004", "maker_fee_rate": "0.002"},
}


@pytest.fixture(autouse=True)
def reset_taker_rate():
    fees._taker_rate.update(rate=None, at=None)
    yield
    fees._taker_rate.update(rate=None, at=None)


def closed_order(fee="0.05", average="50000", filled="0.0002"):
    return {"id": "cb-1", "status": "closed", "average": average, "filled": filled,
            "fee": {"cost": fee, "currency": "EUR"}}


# --- Résumé et taux -------------------------------------------------------------------------------

def test_fee_summary_is_parsed():
    summary = fees.parse_fee_summary(SUMMARY)
    assert summary["pricing_tier"] == "Intro"
    assert (summary["taker_fee_rate"], summary["maker_fee_rate"]) == (0.005, 0.0025)
    assert (summary["total_volume"], summary["total_fees"]) == (1234.5, 6.17)
    assert summary["next_tier"] == {"pricing_tier": "Advanced 1", "taker_fee_rate": 0.004,
                                    "maker_fee_rate": 0.002, "volume_from": 10000.0}


@pytest.mark.asyncio
async def test_reading_the_summary_sets_the_taker_rate_used_for_estimates():
    assert fees.current_taker_rate() == fees.DEFAULT_TAKER_RATE
    exchange = MagicMock(get_fee_summary=AsyncMock(return_value=SUMMARY))

    await fees.read_fee_summary(exchange)

    assert fees.current_taker_rate() == 0.005
    assert fees.estimated_fee(50000, 0.0002, "EUR") == {"fee": pytest.approx(0.05), "fee_currency": "EUR",
                                                         "fee_estimated": True}


def test_fee_summary_route_returns_summary_or_503():
    app = FastAPI()
    app.include_router(fees_route.router)
    app.state.exchange = MagicMock(get_fee_summary=AsyncMock(return_value=SUMMARY))
    assert TestClient(app).get("/fees/summary").json()["pricing_tier"] == "Intro"

    app.state.exchange = MagicMock(get_fee_summary=AsyncMock(side_effect=Exception("Missing required scopes")))
    response = TestClient(app).get("/fees/summary")
    assert response.status_code == 503 and "Missing required scopes" in response.json()["detail"]


# --- Exécution d'un ordre ------------------------------------------------------------------------

def test_fill_details_only_trusts_fees_of_a_closed_order():
    assert fees.fill_details(closed_order()) == {
        "exchange_order_id": "cb-1", "executed_price": 50000.0, "filled_amount": 0.0002,
        "fee": 0.05, "fee_currency": "EUR", "fee_estimated": False}
    still_open = fees.fill_details({"id": "cb-1", "status": "open", "fee": {"cost": "0"}})
    assert still_open["exchange_order_id"] == "cb-1" and still_open["fee"] is None


@pytest.mark.asyncio
async def test_open_order_is_read_again_until_closed():
    exchange = MagicMock(get_order=AsyncMock(side_effect=[{"id": "cb-1", "status": "open"}, closed_order()]))

    details = await fees.wait_for_fill(exchange, {"id": "cb-1", "status": "open"}, "BTC/EUR", delay=0)

    assert details["fee"] == 0.05
    assert exchange.get_order.await_count == 2


def service_with(exchange, order):
    repository = MagicMock()
    repository.get_order_by_id.return_value = order
    service = OrderService(exchange=exchange, repository=repository)
    return service, repository


@pytest.mark.asyncio
async def test_real_order_records_coinbase_fill_and_fee(monkeypatch):
    monkeypatch.setattr(fees.asyncio, "sleep", AsyncMock())
    exchange = MagicMock(paper_trading=False)
    exchange.place_market_buy = AsyncMock(return_value={"id": "cb-1", "status": "open"})
    exchange.get_order = AsyncMock(return_value=closed_order(fee="0.0502", average="50100"))
    order = SimpleNamespace(id="o1", side="BUY", symbol="BTC/EUR", amount=0.0002, price=50000, paper=False)
    service, repository = service_with(exchange, order)

    await service.execute_order("o1", paper=False)

    updates = repository.update_order.call_args.kwargs["updates"]
    assert updates["status"] == "EXECUTED"
    assert (updates["exchange_order_id"], updates["executed_price"], updates["fee"], updates["fee_estimated"]) == (
        "cb-1", 50100.0, 0.0502, False)


@pytest.mark.asyncio
async def test_real_order_stays_executed_when_its_fee_cannot_be_read(monkeypatch):
    monkeypatch.setattr(fees.asyncio, "sleep", AsyncMock())
    exchange = MagicMock(paper_trading=False)
    exchange.place_market_sell = AsyncMock(return_value={"id": "cb-2", "status": "open"})
    exchange.get_order = AsyncMock(side_effect=Exception("timeout"))
    order = SimpleNamespace(id="o2", side="SELL", symbol="BTC/EUR", amount=0.0002, price=50000, paper=False)
    service, repository = service_with(exchange, order)

    await service.execute_order("o2", paper=False)

    updates = repository.update_order.call_args.kwargs["updates"]
    assert updates["status"] == "EXECUTED" and updates["exchange_order_id"] == "cb-2" and updates["fee"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bot_paper, order_paper, adapter_sandbox", [(True, True, False), (False, True, False),
                                                                     (False, None, True)])
async def test_simulated_orders_get_an_estimated_fee_and_never_reach_coinbase(bot_paper, order_paper, adapter_sandbox):
    fees._taker_rate.update(rate=0.005)
    exchange = MagicMock(paper_trading=adapter_sandbox)
    exchange.place_market_buy = AsyncMock(return_value={"id": "paper-1", "status": "closed", "average": 50000,
                                                        "filled": 0.0002, "fee": {}})
    order = SimpleNamespace(id="o3", side="BUY", symbol="BTC/EUR", amount=0.0002, price=50000, paper=order_paper)
    service, repository = service_with(exchange, order)

    await service.execute_order("o3", paper=bot_paper)

    updates = repository.update_order.call_args.kwargs["updates"]
    assert updates["fee"] == pytest.approx(0.05) and updates["fee_estimated"] is True
    assert updates.get("exchange_order_id") is None  # rien à relire sur Coinbase
    exchange.get_order.assert_not_called()


@pytest.mark.asyncio
async def test_missing_real_fees_are_reconciled(test_db):
    bot = create_bot_in_db(test_db)
    repository = OrderRepository(test_db)
    pending = build_order(bot_id=bot.id)
    pending.status, pending.exchange_order_id = "EXECUTED", "cb-9"
    repository.create_order(pending)
    exchange = MagicMock(get_order=AsyncMock(return_value=closed_order(fee="0.07")))

    assert await fees.reconcile_fees(exchange, repository) == 1

    test_db.refresh(pending)
    assert float(pending.fee) == 0.07 and pending.fee_estimated is False
    assert await fees.reconcile_fees(exchange, repository) == 0  # plus rien à rattraper


# --- Reporting et export ---------------------------------------------------------------------------

T0 = datetime(2026, 12, 1, 1)


def order(side, price, day, **extra):
    fields = dict(id=f"{side}-{day}", bot_id="bot", symbol="BTC/EUR", side=side, price=price, amount=1.0,
                  status="EXECUTED", created_at=T0 + timedelta(days=day), paper=False)
    fields.update(extra)
    return SimpleNamespace(**fields)


def test_trade_uses_real_fill_prices_and_fees():
    buy = order("BUY", 100, 0, executed_price=101, filled_amount=1.0, fee=0.5, fee_estimated=False,
                exchange_order_id="cb-1")
    sell = order("SELL", 120, 1, executed_price=119, filled_amount=1.0, fee=0.6, fee_estimated=False,
                 exchange_order_id="cb-2")

    [trade], _, _ = pair_trades("bot", [buy, sell], fee_rate=0.01)

    assert trade.fees == pytest.approx(1.1)
    assert trade.pnl == pytest.approx(119 - 101 - 1.1)


def test_report_shows_fee_of_each_order_and_totals_by_origin():
    bot = SimpleNamespace(id="bot", strategy="TrendVolatilityStrategy", status="R", created_at=T0,
                          params={"symbol": "BTC/EUR", "paper_trading": False})
    orders = [
        order("BUY", 100, 0, fee=0.5, fee_estimated=False, exchange_order_id="cb-1"),  # payés
        order("SELL", 110, 1, fee=None, exchange_order_id="cb-2"),  # pas encore relus sur Coinbase
        order("BUY", 105, 2),  # ancien ordre, sans frais enregistrés
        order("SELL", 90, 3, status="FAILED"),
    ]

    report = build_report([bot], orders, set(), {"BTC/EUR": 100.0}, sandbox_mode=False, fee_rate=0.01)

    rows = {row["id"]: row for row in report["orders"]}
    assert (rows["BUY-0"]["fee"], rows["BUY-0"]["fee_source"]) == (0.5, "real")
    assert (rows["SELL-1"]["fee"], rows["SELL-1"]["fee_source"]) == (pytest.approx(1.1), "pending")
    assert (rows["BUY-2"]["fee"], rows["BUY-2"]["fee_source"]) == (pytest.approx(1.05), "default")
    assert rows["SELL-3"]["fee"] is None and rows["SELL-3"]["fee_source"] is None
    totals = report["totals"]["real"]["EUR"]
    assert totals["real_fees"] == pytest.approx(0.5)
    assert totals["estimated_fees"] == pytest.approx(1.1 + 1.05)
    assert totals["fees"] == pytest.approx(0.5 + 1.1 + 1.05)
    assert report["bots"][0]["fees"] == pytest.approx(totals["fees"])


def test_orders_export_csv_has_fees(test_db):
    bot = create_bot_in_db(test_db)
    repository = OrderRepository(test_db)
    executed = build_order(bot_id=bot.id, price=50000, amount=0.0002)
    executed.status, executed.fee, executed.fee_currency, executed.fee_estimated = "EXECUTED", 0.05, "EUR", False
    executed.executed_price, executed.exchange_order_id = 50100, "cb-1"
    repository.create_order(executed)
    app = FastAPI()
    app.include_router(orders_route.router)
    app.dependency_overrides[get_db] = lambda: test_db

    response = TestClient(app).get("/orders/export.csv")

    assert response.status_code == 200 and "attachment" in response.headers["content-disposition"]
    header, *rows = response.text.strip().splitlines()
    assert header.split(";") == orders_route.EXPORT_COLUMNS
    row = dict(zip(orders_route.EXPORT_COLUMNS, next(r for r in rows if "cb-1" in r).split(";")))
    assert (row["fee"], row["fee_currency"], row["fee_estimated"]) == ("0.05", "EUR", "False")
    assert float(row["value"]) == pytest.approx(50100 * 0.0002)
