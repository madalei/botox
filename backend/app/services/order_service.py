from datetime import datetime
from sqlalchemy.orm import Session

from app.infrastructure.adapters.binance_adapter import BinanceAdapter
from app.infrastructure.adapters.coinbase_adapter import CoinbaseAdapter
from app.models.order import Order
from app.repositories.order_repository import OrderRepository
from app.services.fees import estimated_fee, wait_for_fill
from app.services.logging import bot_logger


class OrderService:
    """
    Handles order execution.
    """

    def __init__(self, exchange: BinanceAdapter | CoinbaseAdapter = None, repository: OrderRepository | None = None):
        self.repository = repository or OrderRepository() # creates its own session internally
        self.exchange = exchange  # Can be None if no exchange configured


    async def create_order(self, order: Order) -> Order:
        """Create and persist order to DB"""
        bot_logger.info(f"Creating order {order.side} {order.amount} {order.symbol}")

        db_order = self.repository.create_order(order)
        self.repository.close()
        return db_order

    async def execute_order(self, order_id, paper: bool = False) -> Order:
        """
        Execute an order if a broker is configured.
        paper=True (bot en paper trading), ou ordre marqué simulé (serveur en sandbox) : rien n'est envoyé à
        l'exchange, les frais sont estimés au taux taker du compte. Ordre réel : exécution, puis prix moyen, quantité
        exécutée et frais réellement payés relus sur l'exchange (app/services/fees.py).
        """

        order = self.repository.get_order_by_id(order_id)
        updated_order = order
        quote = order.symbol.split("/")[1] if "/" in order.symbol else None

        bot_logger.info(f"Executing order {order.side} {order.amount} {order.symbol}")

        if paper or order.paper:
            bot_logger.info(
                f"PAPER {order.side} | {order.symbol} | amount={order.amount} | price={order.price} | simulated, not sent"
            )
            updated_order = self.repository.update_order(
                id=order.id,
                updates={
                    "status": "EXECUTED",
                    "executed_at": datetime.now(),
                    "executed_price": order.price,
                    "filled_amount": order.amount,
                    **estimated_fee(order.price, order.amount, quote),
                },
            )
        elif self.exchange:
            status = "EXECUTED"
            details = {}
            try:
                if order.side == "BUY":
                    exchange_order = await self.exchange.place_market_buy(order.symbol, order.amount)
                elif order.side == "SELL":
                    exchange_order = await self.exchange.place_market_sell(order.symbol, order.amount)
                else:
                    raise ValueError(f"Unknown side {order.side}")
            except Exception as e:
                status = "FAILED"
                bot_logger.error(f"{type(self.exchange).__name__} Order Execution failed: {e}")
            else:
                exchange_order = exchange_order if isinstance(exchange_order, dict) else {}
                if getattr(self.exchange, "paper_trading", False) is True:
                    # Adaptateur en sandbox : il a simulé l'ordre lui-même (rien à relire sur l'exchange)
                    price = exchange_order.get("average") or order.price
                    amount = exchange_order.get("filled") or order.amount
                    details = {"executed_price": price, "filled_amount": amount, **estimated_fee(price, amount, quote)}
                else:
                    # L'ordre est passé : une erreur de lecture des frais ne doit pas le faire passer pour échoué
                    try:
                        details = await wait_for_fill(self.exchange, exchange_order, order.symbol)
                    except Exception as e:
                        bot_logger.warning(f"Fees: cannot read fill of {order.id}: {e}")
                        details = {"exchange_order_id": exchange_order.get("id")}
                bot_logger.info(
                    f"FILL {order.side} {order.symbol} | exchange_id={details.get('exchange_order_id')} "
                    f"| price={details.get('executed_price')} | filled={details.get('filled_amount')} "
                    f"| fee={details.get('fee')} {details.get('fee_currency') or ''}"
                )

            updated_order = self.repository.update_order(
                id=order.id,
                updates={"status": status, "executed_at": datetime.now(), **details},
            )

        self.repository.close()

        return updated_order
