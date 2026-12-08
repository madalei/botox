"""DELETE /bots/{id} : bot simulé effacé avec ses ordres, bot avec de vrais ordres archivé (ses ordres restent)."""
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.commands import bots as bots_commands
from app.api.queries import bots as bots_queries
from app.bots.bot_manager import BotManager
from app.infrastructure.adapters.database import get_db
from app.models.bot import Bot
from app.models.order import Order
from tests.factories.order_factory import build_order


@pytest.fixture(autouse=True)
def real_server(monkeypatch):
    # Serveur en mode réel : en sandbox, tous les ordres sont simulés et un bot est toujours effacé
    monkeypatch.setattr(bots_commands.applicationSettings, "sandbox_mode", False)


def add_bot(db, bot_id, paper, orders=()):
    db.add(Bot(id=bot_id, strategy="TrendVolatilityStrategy", status="S", created_at=datetime.now(),
               params={"symbol": "BTC/EUR", "paper_trading": paper}, state={"is_position_open": False}))
    db.commit()
    for status, order_paper in orders:
        order = build_order(bot_id=bot_id)
        order.status, order.paper = status, order_paper
        db.add(order)
    db.commit()


def client(db, running=()):
    app = FastAPI()
    app.include_router(bots_commands.router)
    app.include_router(bots_queries.router)
    app.state.bot_manager = MagicMock(list_running_bots=MagicMock(return_value=[{"bot_id": b} for b in running]))
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def count_orders(db, bot_id):
    return db.query(Order).filter(Order.bot_id == bot_id).count()


def test_paper_bot_is_deleted_with_its_orders(test_db):
    add_bot(test_db, "del-paper", paper=True, orders=[("EXECUTED", True), ("EXECUTED", True)])

    response = client(test_db).delete("/bots/del-paper")

    assert response.json() == {"bot_id": "del-paper", "action": "deleted", "orders": 2, "real_orders": 0}
    assert test_db.query(Bot).filter(Bot.id == "del-paper").first() is None
    assert count_orders(test_db, "del-paper") == 0


def test_real_bot_without_executed_real_order_is_deleted(test_db):
    add_bot(test_db, "del-real-failed", paper=False, orders=[("FAILED", False)])

    assert client(test_db).delete("/bots/del-real-failed").json()["action"] == "deleted"


@pytest.mark.parametrize("order_paper", [False, None])  # None : ordre ancien, prend le mode (réel) de son bot
def test_bot_with_real_orders_is_archived_and_keeps_them(test_db, order_paper):
    add_bot(test_db, "del-real", paper=False, orders=[("EXECUTED", order_paper), ("EXECUTED", order_paper)])
    api = client(test_db)

    assert api.delete("/bots/del-real").json() == {"bot_id": "del-real", "action": "archived", "orders": 2,
                                                   "real_orders": 2}

    assert test_db.query(Bot).filter(Bot.id == "del-real").one().status == "A"
    assert count_orders(test_db, "del-real") == 2  # Reporting, export CSV, frais
    assert "del-real" not in [bot["id"] for bot in api.get("/bots").json()]


@pytest.mark.asyncio
async def test_archived_bot_cannot_be_restarted(test_db, monkeypatch):
    add_bot(test_db, "del-archived", paper=False, orders=[("EXECUTED", False)])
    client(test_db).delete("/bots/del-archived")
    monkeypatch.setattr("app.bots.bot_manager.SessionLocal", lambda: _SessionContext(test_db))

    with pytest.raises(ValueError, match="archived"):
        await BotManager(exchange=None, order_service=None).restart_db_bot("del-archived")


class _SessionContext:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *args):
        return False


def test_running_bot_must_be_stopped_first(test_db):
    add_bot(test_db, "del-running", paper=True)

    response = client(test_db, running=["del-running"]).delete("/bots/del-running")

    assert response.status_code == 409
    assert test_db.query(Bot).filter(Bot.id == "del-running").first() is not None


def test_on_a_sandbox_server_every_bot_is_deleted(test_db, monkeypatch):
    monkeypatch.setattr(bots_commands.applicationSettings, "sandbox_mode", True)
    add_bot(test_db, "del-sandbox", paper=False, orders=[("EXECUTED", None)])

    assert client(test_db).delete("/bots/del-sandbox").json()["action"] == "deleted"


def test_unknown_bot_is_404(test_db):
    assert client(test_db).delete("/bots/nope").status_code == 404
