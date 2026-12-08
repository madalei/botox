import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.router import router
from app.config import applicationSettings
from app.infrastructure.adapters.exchange_factory import create_exchange
from app.services.order_service import OrderService
from app.bots.bot_manager import BotManager
from app.infrastructure.adapters.database import upgrade_schema
from app.repositories.order_repository import OrderRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.fees import refresh_fees_periodically
from app.services.wallet import record_wallet_periodically


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager for startup and shutdown events.
    """
    # Startup
    # Exchange (Coinbase or Binance) is selected by the EXCHANGE env var
    exchange = create_exchange(applicationSettings)
    order_service = OrderService(exchange=exchange)
    bot_manager = BotManager(exchange=exchange, order_service=order_service)

    # Store in app.state
    app.state.bot_manager = bot_manager
    app.state.exchange = exchange

    # Base existante : ajoute les nouvelles colonnes (bots.state), puis relance les bots qui tournaient avant l'arrêt
    upgrade_schema()
    await bot_manager.restore_bots()

    # Relevé périodique de la valeur du portefeuille (lecture seule), pour en tracer l'évolution
    wallet_task = None
    if applicationSettings.wallet_snapshot_interval > 0:
        wallet_task = asyncio.create_task(
            record_wallet_periodically(exchange, WalletRepository, applicationSettings.wallet_snapshot_interval)
        )

    # Palier de frais Coinbase (taux des ordres simulés) et frais réels pas encore relus sur Coinbase
    fees_task = None
    if applicationSettings.fees_refresh_interval > 0:
        fees_task = asyncio.create_task(
            refresh_fees_periodically(exchange, OrderRepository, applicationSettings.fees_refresh_interval)
        )

    yield  # Application runs here

    for task in (wallet_task, fees_task):
        if task:
            task.cancel()

    # Shutdown (cleanup)
    # e.g., close connections, stop bots gracefully
    # await bot_manager.shutdown()
    await exchange.close()


app = FastAPI(title="Botox API", lifespan=lifespan, root_path=applicationSettings.root_path)

# Allow the React frontend (different origin/port) to call the API from the browser
app.add_middleware(
    CORSMiddleware,
    allow_origins=applicationSettings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Importer toutes les routes définies dans router.py
app.include_router(router)

