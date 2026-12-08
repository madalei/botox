import asyncio

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.config import applicationSettings
from app.infrastructure.adapters.database import get_db
from app.repositories.bot_repository import BotRepository
from app.repositories.order_repository import OrderRepository
from app.services.logging import bot_logger
from app.services.fees import current_taker_rate
from app.services.reporting import build_report

router = APIRouter()


async def current_prices(exchange, symbols: set[str]) -> dict[str, float | None]:
    """Dernier prix de chaque symbole ; None si l'exchange ne répond pas (la position reste affichée, sans valorisation)."""
    async def price(symbol: str):
        try:
            return float(await exchange.get_price(symbol))
        except Exception as e:
            bot_logger.warning(f"Reporting: no price for {symbol}: {e}")
            return None

    symbols = sorted(symbols)
    return dict(zip(symbols, await asyncio.gather(*(price(symbol) for symbol in symbols))))


@router.get("/reporting")
async def get_reporting(request: Request, db: Session = Depends(get_db)):
    """
    Résultats des bots à partir des ordres en base : trades clôturés, positions ouvertes au prix actuel, gain cumulé,
    totaux par mode (simulé / réel, jamais additionnés). Voir app/services/reporting.py.
    """
    bots = BotRepository(db).get_all_bots()
    orders = OrderRepository(db).get_all_orders()
    bot_manager = getattr(request.app.state, "bot_manager", None)
    running_ids = {bot["bot_id"] for bot in bot_manager.list_running_bots()} if bot_manager else set()

    # Prix seulement pour les symboles d'un bot avec une position potentiellement ouverte (dernier ordre exécuté = BUY)
    last_executed = {}
    for order in sorted((o for o in orders if o.status == "EXECUTED"), key=lambda o: o.created_at):
        last_executed[order.bot_id] = order
    symbols = {order.symbol for order in last_executed.values() if order.side == "BUY"}
    exchange = getattr(request.app.state, "exchange", None)
    prices = await current_prices(exchange, symbols) if exchange and symbols else {}

    # Frais non enregistrés (ordres anciens, ou pas encore relus sur Coinbase) : estimés au taux taker du compte
    return build_report(bots, orders, running_ids, prices, applicationSettings.sandbox_mode, current_taker_rate())
