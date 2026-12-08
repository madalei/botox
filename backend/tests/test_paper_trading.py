"""
Paper trading par bot : un bot créé en paper trading simule ses ordres (jamais envoyés à l'exchange) et calcule
ses tailles sur son capital fictif, même quand le serveur est en mode réel.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.commands import bots as bots_commands
from app.api.queries import system
from app.bots.base import BaseBot
from app.bots.bot_factory import build_bot_from_orm
from app.bots.bot_manager import BotManager
from app.bots.strategies.moving_average_crossover import MovingAverageCrossoverStrategy
from app.config import applicationSettings
from app.repositories.bot_repository import BotRepository
from app.services.order_service import OrderService
from tests.test_bot_restore import exchange_on_buy_candle


@pytest.fixture
def real_server(monkeypatch):
    monkeypatch.setattr(applicationSettings, "sandbox_mode", False)


def ma_bot(paper_trading: bool) -> BaseBot:
    strategy = MovingAverageCrossoverStrategy(short_window=2, long_window=3, risk_per_trade=0.1)
    return BaseBot(bot_id="test-bot", strategy=strategy, capital=500, paper_trading=paper_trading)


def order_service_mock() -> MagicMock:
    order_service = MagicMock()
    order_service.create_order = AsyncMock(return_value=SimpleNamespace(id="order-1"))
    order_service.execute_order = AsyncMock(return_value=SimpleNamespace(status="EXECUTED"))
    return order_service


# --- BaseBot ------------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_paper_bot_simulates_its_orders_on_its_fictitious_capital(real_server):
    bot = ma_bot(paper_trading=True)
    exchange = exchange_on_buy_candle()
    exchange.get_free_balance = AsyncMock(return_value=99_999.0)
    order_service = order_service_mock()

    await bot.tick(exchange, order_service)

    exchange.get_free_balance.assert_not_called()  # le solde réel n'est jamais lu
    order = order_service.create_order.call_args.args[0]
    assert order.paper is True
    assert order.amount * order.price == pytest.approx(500 * 0.1)  # 10 % du capital fictif
    order_service.execute_order.assert_awaited_once_with("order-1", paper=True)


@pytest.mark.asyncio
async def test_real_bot_on_real_server_sends_its_orders(real_server):
    bot = ma_bot(paper_trading=False)
    exchange = exchange_on_buy_candle()
    exchange.get_free_balance = AsyncMock(return_value=200.0)
    order_service = order_service_mock()

    await bot.tick(exchange, order_service)

    order = order_service.create_order.call_args.args[0]
    assert order.paper is False
    assert order.amount * order.price == pytest.approx(200 * 0.1)  # 10 % du solde réel
    order_service.execute_order.assert_awaited_once_with("order-1", paper=False)


@pytest.mark.asyncio
async def test_orders_of_a_sandbox_server_are_marked_paper(monkeypatch):
    monkeypatch.setattr(applicationSettings, "sandbox_mode", True)
    order_service = order_service_mock()

    await ma_bot(paper_trading=False).tick(exchange_on_buy_candle(), order_service)

    assert order_service.create_order.call_args.args[0].paper is True


# --- OrderService -------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_paper_order_is_never_sent_to_the_exchange():
    exchange = MagicMock(place_market_buy=AsyncMock(), place_market_sell=AsyncMock())
    repository = MagicMock()
    repository.get_order_by_id.return_value = SimpleNamespace(id="order-1", side="BUY", amount=0.1, symbol="BTC/EUR", price=100)
    repository.update_order.side_effect = lambda id, updates: SimpleNamespace(id=id, **updates)
    service = OrderService(exchange=exchange, repository=repository)

    executed = await service.execute_order("order-1", paper=True)

    exchange.place_market_buy.assert_not_called()
    exchange.place_market_sell.assert_not_called()
    assert executed.status == "EXECUTED"


# --- Sauvegarde et API --------------------------------------------------------------------------------

def test_paper_trading_and_capital_survive_a_restart(test_db):
    repository = BotRepository(test_db)
    repository.create_bot(ma_bot(paper_trading=True))

    restored = build_bot_from_orm(repository.get_bot_by_id("test-bot"))

    assert restored.paper_trading is True
    assert restored.capital == 500


def test_bot_created_before_paper_trading_stays_real():
    db_bot = SimpleNamespace(id="old", strategy="MovingAverageCrossoverStrategy", params={"symbol": "BTC/EUR"}, state=None)
    assert build_bot_from_orm(db_bot).paper_trading is False


def test_running_bots_list_shows_the_mode_and_the_position():
    manager = BotManager(exchange=None, order_service=None)
    manager.register_bot(ma_bot(paper_trading=True))

    [listed] = manager.list_running_bots()

    assert listed["paper_trading"] is True
    assert listed["capital"] == 500
    assert listed["state"]["is_position_open"] is False
    assert listed["balance_error"] is None and listed["balance_checked_at"] is None


def api_client():
    app = FastAPI()
    app.include_router(bots_commands.router)
    app.include_router(system.router)
    bot_manager = MagicMock(start_bot=AsyncMock())
    app.state.bot_manager = bot_manager
    repository = MagicMock()
    repository.create_bot.side_effect = lambda bot: SimpleNamespace(id=bot.bot_id, created_at="now")
    app.dependency_overrides[bots_commands.bot_repository_singleton] = lambda: repository
    return TestClient(app), bot_manager


@pytest.mark.parametrize("route", ["/bots", "/bots/trend-volatility"])
def test_new_bots_are_paper_trading_by_default(real_server, route):
    client, bot_manager = api_client()

    response = client.post(route, json={})

    bot = bot_manager.register_bot.call_args.args[0]
    assert response.json()["paper_trading"] is True
    assert bot.paper_trading is True
    assert bot.capital == 1000


def test_real_bot_needs_paper_trading_off_on_a_real_server(real_server):
    client, bot_manager = api_client()

    client.post("/bots/trend-volatility", json={"paper_trading": False})

    assert bot_manager.register_bot.call_args.args[0].paper_trading is False


def test_sandbox_server_always_creates_paper_bots(monkeypatch):
    monkeypatch.setattr(applicationSettings, "sandbox_mode", True)
    client, bot_manager = api_client()

    client.post("/bots/trend-volatility", json={"paper_trading": False})

    assert bot_manager.register_bot.call_args.args[0].paper_trading is True


def test_system_status_gives_the_server_mode(monkeypatch):
    monkeypatch.setattr(applicationSettings, "sandbox_mode", True)
    client, _ = api_client()

    assert client.get("/system/status").json()["sandbox_mode"] is True


def test_get_bots_lists_every_stored_bot_most_recent_first(test_db):
    from app.api.queries import bots as bots_queries
    from app.infrastructure.adapters.database import get_db

    repository = BotRepository(test_db)
    repository.create_bot(ma_bot(paper_trading=True))
    app = FastAPI()
    app.include_router(bots_queries.router)
    app.dependency_overrides[get_db] = lambda: test_db

    listed = {bot["id"]: bot for bot in TestClient(app).get("/bots").json()}

    assert listed["test-bot"]["status"] == "R"
    assert listed["test-bot"]["params"]["paper_trading"] is True
    assert listed["test-bot"]["state"]["is_position_open"] is False
