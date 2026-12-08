from fastapi import APIRouter

from app.config import applicationSettings

router = APIRouter()


@router.get("/system/status")
def get_system_status():
    """
    Mode du serveur, affiché par le frontend :
    - sandbox_mode (USE_SANDBOX=True) : tous les ordres sont simulés (Coinbase) ou envoyés au testnet (Binance) ;
    - sinon mode réel : seuls les bots créés en paper trading simulent leurs ordres.
    """
    return {
        "exchange": applicationSettings.exchange,
        "sandbox_mode": applicationSettings.sandbox_mode,
        "environment": applicationSettings.environment,
    }
