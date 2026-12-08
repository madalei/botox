from datetime import datetime
from typing import Literal

from aiohttp import payload
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.bots.base import BaseBot
from app.config import applicationSettings
from app.bots.strategies.moving_average_crossover import MovingAverageCrossoverStrategy
from app.bots.strategies.trend_volatility import TrendVolatilityStrategy
from app.infrastructure.adapters.database import get_db
from app.repositories.bot_repository import BotRepository

from app.bots.bot_manager import BotManager
from app.services.logging import bot_logger

router = APIRouter()

# Create a singleton dependency for the BotRepository
def bot_repository_singleton(db: Session = Depends(get_db)) -> BotRepository:
    return BotRepository(db)

# Valeurs par défaut = croisement 50/200 en bougies journalières, sortie au croisement baissier, stop de secours à 20 %
# et pas de take profit. Meilleure config du sweep Coinbase 2022-01 → 2026-09 (+90 % net de frais 0,60 %,
# baisse max -35 %, contre +81 % / -64 % en buy & hold), mais sur 5 trades seulement.
# L'ancien défaut (1h 20/50, SL 2 % / TP 4 %) perdait ~100 % du capital investi sur la même période.
# Voir tests/backtests/coinbase/test_moving_avg_params_sweep.py
class StrategyParams(BaseModel):
    symbol: str = Field(default="BTC/EUR", description="Trading pair symbol")
    designation: str = Field(default="1d 50/200", description="Param configurations style (default, aggressive, wide,..)")
    timeframe: str = Field(default="1d", description="Candlestick timeframe")
    short_window: int = Field(default=50, ge=1, description="Short moving average window")
    long_window: int = Field(default=200, ge=1, description="Long moving average window")
    check_interval: int = Field(default=900, description="Interval in seconds between strategy ticks")
    risk_per_trade: float = Field(default=0.01, gt=0, le=1, description="Part du solde disponible investie à chaque achat (0–1), ex. 0.02 = 2 %")
    stop_loss_pct: float = Field(default=0.20, gt=0, le=1, description="Stop loss percentage (0–1)")
    take_profit_pct: float = Field(default=0.0, ge=0, le=1, description="Take profit percentage (0–1), 0 = no take profit")
    trailing_stop_pct: float = Field(default=0.0, ge=0, lt=1, description="Trailing stop below the highest price since entry (0–1), 0 = disabled")
    trend_window: int = Field(default=0, ge=0, description="Only buy above the moving average of this many candles (0 = no trend filter)")
    buy_while_trend: bool = Field(default=False, description="Buy on any candle where short MA > long MA, not only on the crossover")
    exit_on_crossover: bool = Field(default=True, description="Sell when the short MA crosses below the long MA")
    paper_trading: bool = Field(default=True, description="Paper trading: orders are simulated, never sent to the exchange (always on when the server runs with USE_SANDBOX=True)")
    paper_capital: float = Field(default=1000.0, gt=0, description="Fictitious capital of a paper trading bot (quote currency)")

# Défaut = Donchian 55/20, taille réduite au-delà de 40 % de volatilité annualisée : la famille de signaux la plus
# régulière du walk-forward BTC/ETH/SOL 2021-2026 (tests/backtests/coinbase/test_vol_sized_walk_forward.py),
# sans prendre la meilleure config a posteriori. Voir TrendVolatilityStrategy.
class TrendVolatilityParams(BaseModel):
    symbol: str = Field(default="BTC/EUR", description="Trading pair symbol")
    designation: str = Field(default="Donchian 55/20 · vol 40 %", description="Free label")
    timeframe: str = Field(default="1d", description="Candlestick timeframe (validated on 1d)")
    signal: Literal["sma", "mom", "donchian"] = Field(default="donchian", description="Trend signal")
    entry_window: int = Field(default=55, ge=1, description="sma / mom window; donchian: buy above the highest close of this many candles")
    exit_window: int = Field(default=20, ge=0, description="donchian only: sell below the lowest close of this many candles")
    target_vol: float = Field(default=0.40, ge=0, le=5, description="Annualized volatility target (0.4 = 40 %), 0 = no size reduction")
    vol_window: int = Field(default=30, ge=2, description="Candles used to measure the volatility")
    check_interval: int = Field(default=900, description="Interval in seconds between strategy ticks")
    risk_per_trade: float = Field(default=0.01, gt=0, le=1, description="Max share of the free balance invested on a buy (0–1), before the volatility reduction")
    paper_trading: bool = Field(default=True, description="Paper trading: orders are simulated, never sent to the exchange (always on when the server runs with USE_SANDBOX=True)")
    paper_capital: float = Field(default=1000.0, gt=0, description="Fictitious capital of a paper trading bot (quote currency)")


def get_bot_manager(request: Request):
    return request.app.state.bot_manager

@router.post("/bots")
async def create_bots( strategy_params: StrategyParams,
                       request: Request,
                       bot_repository: BotRepository = Depends(bot_repository_singleton)):
    """
    Create a bot, write it in the DB, register it to a pool of bots and run it
    """

    bot_logger.info(f"Entering POST /bots with params")
    # Todo: make the strategy customisable from input param
    strategy = MovingAverageCrossoverStrategy(**strategy_params.model_dump(exclude=BOT_FIELDS))
    return await _create_and_start_bot(strategy, strategy_params, request, bot_repository)


@router.post("/bots/trend-volatility")
async def create_trend_volatility_bot(strategy_params: TrendVolatilityParams,
                                      request: Request,
                                      bot_repository: BotRepository = Depends(bot_repository_singleton)):
    """
    Create and run a bot with TrendVolatilityStrategy (trend following, position size reduced when volatility is high)
    """
    bot_logger.info(f"Entering POST /bots/trend-volatility with params")
    strategy = TrendVolatilityStrategy(**strategy_params.model_dump(exclude=BOT_FIELDS))
    return await _create_and_start_bot(strategy, strategy_params, request, bot_repository)


# Paramètres du bot, pas de la stratégie
BOT_FIELDS = {"check_interval", "paper_trading", "paper_capital"}


async def _create_and_start_bot(strategy, params: StrategyParams | TrendVolatilityParams, request: Request,
                                bot_repository: BotRepository):
    """
    Write the bot in the DB, register it to the pool of bots and run it.
    Server in sandbox mode (USE_SANDBOX=True): the bot is a paper trading one whatever the request says, so that it
    stays simulated if the server is later restarted in real mode (it never bought real crypto).
    """
    bot_manager: BotManager = request.app.state.bot_manager # singleton BotManager

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Todo generate a more user-friendly bot_id (e.g. "BTCEUR_1h_20240601_120000")
    #   and move it to bot constructor
    bot_id = f"BOT_{timestamp}"

    # Create a bot
    bot = BaseBot(
        bot_id=bot_id,
        strategy=strategy,
        check_interval=params.check_interval,
        capital=params.paper_capital,
        paper_trading=params.paper_trading or applicationSettings.sandbox_mode,
    )

    # Save to DB (sync operation)
    db_bot = bot_repository.create_bot(bot)

    # Register and Start it (async)
    bot_manager.register_bot(bot)
    await bot_manager.start_bot(bot.bot_id)

    return {
        "bot_id": db_bot.id,
        "status": bot.status,
        "paper_trading": bot.paper_trading,
        "created_at": db_bot.created_at
    }

@router.post("/bots/{bot_id}/restart")
async def restart_bot(bot_id: str, bot_manager: BotManager = Depends(get_bot_manager)):
    """
    Restart a bot existing in db
    """
    # Todo have a better exception management through all my api
    try:
        await bot_manager.restart_db_bot(bot_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    all_running_bots = bot_manager.list_running_bots()
    return next((b for b in all_running_bots if b["bot_id"] == bot_id), None)


@router.post("/bots/{bot_id}/stop")
async def stop_bot(bot_id: str, bot_manager: BotManager = Depends(get_bot_manager)):
    """
    Arrête un bot : il ne sera plus relancé au redémarrage du serveur.
    Une position ouverte n'est pas vendue, les BTC restent sur le compte.
    """
    try:
        await bot_manager.stop_bot(bot_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"bot_id": bot_id, "status": "S"}


@router.delete("/bots/{bot_id}")
def delete_bot(bot_id: str, request: Request, db: Session = Depends(get_db)):
    """
    Supprime un bot arrêté (409 s'il tourne : l'arrêter d'abord).
    Sans ordre réel exécuté : effacé avec ses ordres et ses logs. Avec : archivé, ses ordres réels restent en base
    (Reporting, export CSV). Réponse : action "deleted" ou "archived".
    """
    bot_manager = request.app.state.bot_manager
    if any(bot["bot_id"] == bot_id for bot in bot_manager.list_running_bots()):
        raise HTTPException(status_code=409, detail="Bot en cours : l'arrêter avant de le supprimer")
    try:
        result = BotRepository(db).delete_or_archive(bot_id, applicationSettings.sandbox_mode)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    bot_logger.info(f"Bot {result['action']} ({result['orders']} orders)", extra={"bot_id": bot_id})
    return result
