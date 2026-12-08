from abc import ABC, abstractmethod
import pandas as pd


class MarketDataProviderInterface(ABC):
    """
    Abstract interface for market data.
    Can be backed by live exchange data or historical data.
    """

    @abstractmethod
    async def get_history(self, symbol: str, timeframe: str, limit) -> pd.DataFrame:
        """
        Return historical OHLCV data as a DataFrame.
        """
        pass

    @abstractmethod
    def get_price(self, symbol: str) -> float:
        """
        Return the latest price.
        """
        pass

    @abstractmethod
    def tick(self) -> bool:
        """
        Advance to the next candle.
        Returns False when no more data is available.
        """
        pass

    async def get_free_balance(self, currency: str) -> float | None:
        """
        Solde disponible (non bloqué dans un ordre) de la devise, ex. "EUR".
        None = pas de solde réel (paper trading, backtest) : le bot utilise alors son capital fixe.
        """
        return None

    async def get_balances(self) -> dict[str, dict[str, float]]:
        """
        Soldes du compte, devise par devise, ex. {"EUR": {"total": 120.0, "free": 100.0}, "BTC": {...}}.
        Lecture seule (aucun ordre) : lu aussi en paper trading, pour afficher le portefeuille réel.
        """
        raise NotImplementedError("No account balance for this exchange")

    async def get_order(self, order_id: str, symbol: str) -> dict:
        """Ordre passé sur l'exchange, au format ccxt (status, filled, average, fee {cost, currency})."""
        raise NotImplementedError("Order lookup not supported for this exchange")

    async def get_fee_summary(self) -> dict:
        """Résumé des frais du compte (format de l'exchange)."""
        raise NotImplementedError("Fee summary not supported for this exchange")

    async def get_portfolio(self) -> dict | None:
        """Portefeuille du compte auquel la clé est rattachée ({uuid, name, type}), None si sans objet."""
        return None
