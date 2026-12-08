from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.adapters.database import Base


class WalletSnapshot(Base):
    """Valeur du portefeuille de l'exchange à un instant, enregistrée périodiquement pour en tracer l'évolution."""
    __tablename__ = "wallet_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    quote: Mapped[str] = mapped_column(default="EUR")
    total_value: Mapped[float] = mapped_column(Numeric, nullable=False)
    # [{currency, total, free, price, value}] : le détail, pour pouvoir le réafficher plus tard
    assets: Mapped[list] = mapped_column(JSONB, nullable=False)
