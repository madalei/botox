"""Portefeuille : soldes valorisés en EUR (GET /wallet) et relevés de sa valeur (GET /wallet/history)."""
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.queries import wallet as wallet_route
from app.infrastructure.adapters.database import get_db
from app.repositories.wallet_repository import WalletRepository
from app.services.wallet import read_wallet, record_wallet, record_wallet_periodically

PRICES = {"BTC/EUR": 60000.0, "ETH/EUR": 2000.0, "EURC/USDC": 1.16, "USDC/EUR": 0.86}


def fake_exchange(balances):
    exchange = MagicMock()
    exchange.get_balances = AsyncMock(return_value=balances)

    async def get_price(symbol):
        if symbol not in PRICES:
            raise ValueError(f"no market {symbol}")
        return PRICES[symbol]

    exchange.get_price = AsyncMock(side_effect=get_price)
    return exchange


BALANCES = {
    "EUR": {"total": 150.0, "free": 100.0},
    "BTC": {"total": 0.01, "free": 0.01},
    "ETH": {"total": 0.1, "free": 0.1},
    "XYZ": {"total": 5.0, "free": 5.0},
}


@pytest.mark.asyncio
async def test_wallet_is_valued_in_eur_biggest_first_unpriced_last():
    wallet = await read_wallet(fake_exchange(BALANCES))

    assert [a["currency"] for a in wallet["assets"]] == ["BTC", "ETH", "EUR", "XYZ"]
    assert wallet["total_value"] == pytest.approx(600 + 200 + 150)
    assert wallet["unpriced"] == ["XYZ"]
    eur = next(a for a in wallet["assets"] if a["currency"] == "EUR")
    assert eur == {"currency": "EUR", "total": 150.0, "free": 100.0, "price": 1.0, "value": 150.0}


@pytest.mark.asyncio
async def test_record_wallet_saves_a_snapshot(test_db):
    await record_wallet(fake_exchange(BALANCES), lambda: WalletRepository(test_db))

    since = datetime.now(timezone.utc) - timedelta(minutes=1)
    [snapshot] = WalletRepository(test_db).history(since, "EUR")
    assert float(snapshot.total_value) == pytest.approx(950)
    assert snapshot.assets[0]["currency"] == "BTC"


@pytest.mark.asyncio
async def test_periodic_recording_survives_exchange_errors():
    exchange = MagicMock()
    exchange.get_balances = AsyncMock(side_effect=RuntimeError("no API key"))
    task = asyncio.create_task(record_wallet_periodically(exchange, MagicMock(), interval=3600))
    await asyncio.sleep(0.05)

    assert not task.done()  # l'erreur est journalisée, la tâche attend le relevé suivant
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_currency_without_eur_pair_is_valued_through_usdc():
    wallet = await read_wallet(fake_exchange({"EURC": {"total": 10.0, "free": 10.0}}))

    [eurc] = wallet["assets"]
    assert eurc["price"] == pytest.approx(1.16 * 0.86)
    assert wallet["total_value"] == pytest.approx(10 * 1.16 * 0.86)
    assert wallet["unpriced"] == []


def client_with(exchange, db=None):
    app = FastAPI()
    app.include_router(wallet_route.router)
    app.state.exchange = exchange
    if db is not None:
        app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_wallet_route_returns_balances_or_503():
    response = client_with(fake_exchange(BALANCES)).get("/wallet")
    assert response.status_code == 200
    assert response.json()["total_value"] == pytest.approx(950)

    broken = MagicMock()
    broken.get_balances = AsyncMock(side_effect=RuntimeError("invalid key"))
    response = client_with(broken).get("/wallet")
    assert response.status_code == 503
    assert "invalid key" in response.json()["detail"]


def test_history_route_returns_points_in_time_order(test_db):
    repository = WalletRepository(test_db)
    now = datetime.now(timezone.utc)
    for hours, value in [(1, 110.0), (30, 100.0), (24 * 400, 50.0)]:
        repository.add_snapshot({"taken_at": now - timedelta(hours=hours), "quote": "EUR", "total_value": value, "assets": []})

    points = client_with(MagicMock(), test_db).get("/wallet/history?days=365").json()["points"]

    assert [p["total_value"] for p in points] == [100.0, 110.0]  # le relevé d'il y a 400 jours est hors période
