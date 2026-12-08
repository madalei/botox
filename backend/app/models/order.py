from sqlalchemy import Boolean, String, Numeric, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.infrastructure.adapters.database import Base
from datetime import datetime
import uuid

class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    bot_id: Mapped[str] = mapped_column(ForeignKey("bots.id", ondelete="CASCADE"))
    symbol: Mapped[str] = mapped_column(String)
    side: Mapped[str] = mapped_column(String)
    price: Mapped[float] = mapped_column(Numeric)
    amount: Mapped[float] = mapped_column(Numeric, nullable=False)
    status: Mapped[str] = mapped_column(String)
    stop_loss: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    take_profit: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.now)
    executed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # True : ordre simulé (bot en paper trading ou serveur en sandbox), sans argent réel. None : ordre antérieur à la colonne
    paper: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # Execution tracking
    #status: Mapped[str] = mapped_column(String, default="PENDING")  # PENDING, EXECUTED, FAILED, CANCELLED
    #external_order_id: Mapped[str | None] = mapped_column(String, nullable=True)  # Binance order ID