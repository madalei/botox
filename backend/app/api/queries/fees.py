from fastapi import APIRouter, HTTPException, Request

from app.services.fees import read_fee_summary
from app.services.logging import bot_logger

router = APIRouter()


@router.get("/fees/summary")
async def get_fee_summary(request: Request):
    """
    Résumé des frais du compte Coinbase (transaction summary) : palier, taux maker / taker, volume et frais cumulés,
    palier suivant. Lecture seule. Les frais ordre par ordre sont dans GET /reporting et GET /orders/export.csv.
    """
    try:
        return await read_fee_summary(request.app.state.exchange)
    except Exception as e:
        bot_logger.warning(f"Fee summary unavailable: {e}")
        raise HTTPException(status_code=503, detail=f"Résumé des frais indisponible : {e}")
