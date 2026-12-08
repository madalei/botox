from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.infrastructure.adapters.database import SessionLocal
from app.models.wallet_snapshot import WalletSnapshot


class WalletRepository:
    """Relevés de la valeur du portefeuille (table wallet_snapshots)."""

    def __init__(self, db: Optional[Session] = None):
        self._external_db = db
        self.db = db or SessionLocal()

    def add_snapshot(self, wallet: dict) -> WalletSnapshot:
        snapshot = WalletSnapshot(
            taken_at=wallet["taken_at"],
            quote=wallet["quote"],
            total_value=wallet["total_value"],
            portfolio_uuid=(wallet.get("portfolio") or {}).get("uuid"),
            portfolio_name=(wallet.get("portfolio") or {}).get("name"),
            assets=wallet["assets"],
        )
        self.db.add(snapshot)
        self.db.commit()
        self.db.refresh(snapshot)
        return snapshot

    def history(self, since: datetime, quote: str, portfolio_uuid: str | None = None) -> list[WalletSnapshot]:
        """Relevés depuis `since` ; avec portfolio_uuid, seulement ceux de ce portefeuille."""
        query = self.db.query(WalletSnapshot).filter(WalletSnapshot.taken_at >= since, WalletSnapshot.quote == quote)
        if portfolio_uuid:
            query = query.filter(WalletSnapshot.portfolio_uuid == portfolio_uuid)
        return query.order_by(WalletSnapshot.taken_at).all()

    def close(self):
        # Session créée ici (tâche de fond) : à fermer ; session injectée par FastAPI : fermée par get_db
        if self._external_db is None:
            self.db.close()
