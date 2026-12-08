import csv
import io

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.infrastructure.adapters.database import get_db
from app.repositories.order_repository import OrderRepository

# Create a FastAPI router for order-related endpoints
router = APIRouter()

# Create a singleton dependency for the OrderRepository
def order_repository_singleton(db: Session = Depends(get_db)) -> OrderRepository:
    return OrderRepository(db)


@router.get("/orders")
def get_orders(order_repository: OrderRepository = Depends(order_repository_singleton)):
    """
    Returns all orders from DB
    """
    return order_repository.get_all_orders()



EXPORT_COLUMNS = [
    "created_at", "executed_at", "bot_id", "symbol", "side", "status", "paper", "price", "amount",
    "executed_price", "filled_amount", "value", "fee", "fee_currency", "fee_estimated", "exchange_order_id", "id",
]


def _csv_value(value):
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


@router.get("/orders/export.csv")
def export_orders(order_repository: OrderRepository = Depends(order_repository_singleton)):
    """
    Tous les ordres avec leur exécution et leurs frais, en CSV (séparateur « ; », ouvrable dans Excel / Numbers) :
    pour refaire ses calculs. value = prix × quantité exécutés (ceux du signal si l'exécution n'est pas connue).
    fee_estimated : true = frais estimés (ordre simulé), false = réellement payés, vide = pas encore connus.
    """
    orders = sorted(order_repository.get_all_orders(), key=lambda o: o.created_at or o.executed_at)
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(EXPORT_COLUMNS)
    for order in orders:
        price = order.executed_price if order.executed_price is not None else order.price
        amount = order.filled_amount if order.filled_amount is not None else order.amount
        row = {column: getattr(order, column, None) for column in EXPORT_COLUMNS}
        row["value"] = float(price) * float(amount) if price is not None and amount is not None else None
        writer.writerow([_csv_value(row[column]) for column in EXPORT_COLUMNS])
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="botox-orders.csv"'},
    )


@router.get("/orders/{order_id}")
def get_order(order_id: str, order_repository: OrderRepository = Depends(order_repository_singleton
)):
    """
    Returns a specific order by ID from DB
    """
    return order_repository.get_order_by_id(order_id)

