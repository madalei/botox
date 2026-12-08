import os

from sqlalchemy import create_engine, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# URL de connexion à PostgreSQL
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://botox_user:botoxine@localhost/botox")

# Création de l'engine SQLAlchemy
engine = create_engine(DATABASE_URL)

# Création de la session
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base pour les modèles ORM
Base = declarative_base()

# Dépendance pour obtenir une session de DB
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def upgrade_schema(target_engine=None):
    """
    Ajoute les colonnes (et tables) créées après la première mise en place de la base.
    Les scripts de migrations/ ne s'exécutent qu'au tout premier démarrage du conteneur Postgres (volume vide) :
    une base existante est mise à jour ici, à chaque démarrage. IF NOT EXISTS rend l'opération sans effet si c'est déjà fait.
    """
    with (target_engine or engine).begin() as connection:
        connection.execute(text("ALTER TABLE bots ADD COLUMN IF NOT EXISTS state JSONB"))
        connection.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS paper BOOLEAN"))
        # Exécution réelle et frais (app/services/fees.py)
        for column, sql_type in [("exchange_order_id", "TEXT"), ("executed_price", "NUMERIC"),
                                 ("filled_amount", "NUMERIC"), ("fee", "NUMERIC"), ("fee_currency", "TEXT"),
                                 ("fee_estimated", "BOOLEAN")]:
            connection.execute(text(f"ALTER TABLE orders ADD COLUMN IF NOT EXISTS {column} {sql_type}"))
        # Historique de la valeur du portefeuille (app/services/wallet.py)
        connection.execute(text(
            "CREATE TABLE IF NOT EXISTS wallet_snapshots ("
            "id SERIAL PRIMARY KEY, taken_at TIMESTAMPTZ NOT NULL DEFAULT now(), quote TEXT NOT NULL DEFAULT 'EUR', "
            "total_value NUMERIC NOT NULL, assets JSONB NOT NULL)"
        ))
        connection.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_wallet_snapshots_taken_at ON wallet_snapshots (taken_at)"
        ))
        connection.execute(text("ALTER TABLE wallet_snapshots ADD COLUMN IF NOT EXISTS portfolio_uuid TEXT"))
        connection.execute(text("ALTER TABLE wallet_snapshots ADD COLUMN IF NOT EXISTS portfolio_name TEXT"))
