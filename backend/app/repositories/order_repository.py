import uuid
from typing import Optional, Dict, Any, List

from pydantic import UUID4
from pydantic.v1 import UUID1
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.bot import Bot
from app.models.order import Order
from app.infrastructure.adapters.database import get_db, SessionLocal
from app.services.logging import bot_logger


class OrderRepository:
    """
    Implémentation du repository utilisant SQLAlchemy.
    """

    def __init__(self, db: Optional[Session] = None):
        self._external_db = db
        # db: when coming from a FastApi session, where db has been injected with Depends(get_db())
        # SessionLocal(): when called from a service such as OrderService, this one needs to be explicitely closed
        self.db = db or SessionLocal()

    def create_order(self, order):
        bot_exists = (self.db.query(Bot).filter(Bot.id == order.bot_id).first())

        if not bot_exists:
            bot_logger.error(f"Bot {order.bot_id} not found, cant create associated order")

        try:
            self.db.add(order)
            self.db.commit()
            self.db.refresh(order)
            return order

        except IntegrityError:
            self.db.rollback()
            raise


    def get_all_orders(self):
        return self.db.query(Order).all()

    def get_order_by_id(self, order_id: uuid.UUID) -> type[Order]:
        """Retrieve an order by its ID.
        :param order_id: The UUID of the order
        :return: an Order object
        :raises ValueError: If order not found."""
        try:
            order = self.db.query(Order).filter(Order.id == order_id).first()
            if not order:
                raise ValueError(f"Order {order_id} not found")
            return order
        except ValueError:
            raise
        except Exception as e:
            bot_logger.error(f"Failed to retrieve order {order_id}: {e}")
            raise
        finally:
            self.close()


    def close(self):
        # Only close if we created it (when not handled by FastApi)
        if not self._external_db:
            self.db.close()

    def update_order(self, id: UUID4, updates: Dict[str, Any]) -> Optional[Order]:
        """
        Update an order with given fields.

        :param id: ID of the order to update
        :param updates: Dictionary of fields to update
        :return: Updated Order or None if not found
        """
        order = self.db.query(Order).filter(Order.id == id).first()

        if not order:
            return None

        for field, value in updates.items():
            if hasattr(order, field):
                setattr(order, field, value)

        self.db.commit()
        self.db.refresh(order)

        return order



    def get_orders_by_bot_id(self, bot_id: str) -> list[type[Order]]:
        return self.db.query(Order).filter(Order.bot_id == bot_id).all()

    def get_orders_missing_fees(self) -> list[Order]:
        """Ordres réels exécutés, connus de l'exchange, dont les frais n'ont pas encore été enregistrés."""
        return (
            self.db.query(Order)
            .filter(Order.status == "EXECUTED", Order.exchange_order_id.isnot(None), Order.fee.is_(None))
            .all()
        )
