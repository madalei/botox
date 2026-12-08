from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.infrastructure.adapters.database import get_db
from app.repositories.wallet_repository import WalletRepository
from app.services.logging import bot_logger
from app.services.wallet import QUOTE, read_wallet

router = APIRouter()


@router.get("/wallet")
async def get_wallet(request: Request):
    """Soldes actuels du compte de l'exchange, valorisés en EUR (lecture seule, même en paper trading)."""
    try:
        return await read_wallet(request.app.state.exchange)
    except Exception as e:
        bot_logger.warning(f"Wallet unavailable: {e}")
        raise HTTPException(status_code=503, detail=f"Solde de l'exchange indisponible : {e}")


@router.get("/wallet/history")
async def get_wallet_history(request: Request, days: int = Query(365, ge=1, le=3650), db: Session = Depends(get_db)):
    """
    Valeur totale du portefeuille à chaque relevé (un par heure par défaut, WALLET_SNAPSHOT_INTERVAL), pour le
    portefeuille Coinbase de la clé actuelle seulement : après un changement de clé, les relevés de l'ancien
    portefeuille ne sont pas mélangés. Portefeuille illisible (pas de clé) : tous les relevés.
    """
    try:
        portfolio = await request.app.state.exchange.get_portfolio()
    except Exception as e:
        bot_logger.warning(f"Wallet history: portfolio unknown: {e}")
        portfolio = None
    since = datetime.now(timezone.utc) - timedelta(days=days)
    snapshots = WalletRepository(db).history(since, QUOTE, (portfolio or {}).get("uuid"))
    return {
        "quote": QUOTE,
        "portfolio": portfolio,
        "points": [{"taken_at": s.taken_at, "total_value": float(s.total_value)} for s in snapshots],
    }
