from datetime import datetime

from fastapi import APIRouter, Depends, FastAPI, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.bots.bot_manager import BotManager
from app.infrastructure.adapters.database import get_db
from app.models.bot import ARCHIVED
from app.repositories.bot_repository import BotRepository
from typing import List, Dict, Any

router = APIRouter()

class RunningBot(BaseModel):
    bot_id: str
    status: str
    strategy: str
    params: Dict[str, Any]
    paper_trading: bool  # ordres simulés, jamais envoyés à l'exchange
    capital: float  # capital fictif du paper trading
    check_interval: int
    state: Dict[str, Any]  # position en cours (is_position_open, entry_price, position_size...)
    # Bot réel : dernière lecture du solde ratée (le bot utilise alors son capital fixe), None si elle a réussi
    balance_error: str | None = None
    balance_checked_at: datetime | None = None

class StoredBot(BaseModel):
    """Bot enregistré en base, en cours ("R") ou arrêté ("S")."""
    model_config = ConfigDict(from_attributes=True)

    id: str
    strategy: str
    status: str
    params: Dict[str, Any]
    state: Dict[str, Any] | None  # None : bot créé avant la sauvegarde de la position, pas relancé au démarrage
    created_at: datetime


# Create a singleton dependency for the OrderRepository
def bot_repository_singleton(db: Session = Depends(get_db)) -> BotRepository:
    return BotRepository(db)

def get_bot_manager(request: Request):
    return request.app.state.bot_manager

@router.get("/bots", response_model=List[StoredBot])
def get_bots(bot_repository: BotRepository = Depends(bot_repository_singleton)):
    """
    Returns all bots from DB, the most recent first (archived ones excluded: deleted from the interface, kept only
    for their real orders)
    """
    bots = [bot for bot in bot_repository.get_all_bots() if bot.status != ARCHIVED]
    return sorted(bots, key=lambda bot: bot.created_at, reverse=True)

@router.get("/bots/running", response_model=List[RunningBot])
def get_running_bots(bot_manager: BotManager = Depends(get_bot_manager)):
    """
    Returns all currently running bots.
    """
    return bot_manager.list_running_bots()


@router.get("/bots/{bot_id}")
def get_bots(bot_id: str, bot_repository: BotRepository = Depends(bot_repository_singleton)):
    """
    Returns bots from DB
    """
    return bot_repository.get_bot_by_id(bot_id)