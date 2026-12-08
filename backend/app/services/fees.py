"""
Frais de trading : frais réels de chaque ordre Coinbase, estimation pour les ordres simulés, résumé du compte.

- Ordre réel : après l'envoi, l'ordre est relu sur Coinbase (fetch_order) pour enregistrer son identifiant, le prix
  moyen et la quantité exécutés, et les frais réellement payés (total_fees). Si Coinbase n'a pas encore fini de le
  remplir, les frais restent NULL et sont rattrapés par reconcile_fees() (tâche de fond).
- Ordre simulé (paper trading) : frais estimés au taux taker du palier Coinbase du compte (ordres au marché),
  fee_estimated = True, pour que la simulation coûte comme le réel.
- Résumé (GET /fees/summary) : palier, taux maker / taker, volume et frais cumulés lus sur Coinbase.
"""
import asyncio
from datetime import datetime

from app.services.logging import bot_logger

# Taux taker par défaut tant que le palier du compte n'a pas été lu (même valeur que les backtests, prudente)
DEFAULT_TAKER_RATE = 0.006

_taker_rate: dict = {"rate": None, "at": None}  # dernier taux taker lu sur Coinbase


def current_taker_rate() -> float:
    """Taux taker du palier du compte s'il a été lu, sinon DEFAULT_TAKER_RATE."""
    return _taker_rate["rate"] if _taker_rate["rate"] is not None else DEFAULT_TAKER_RATE


def _number(value) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def parse_fee_summary(raw: dict) -> dict:
    """Résumé Coinbase (brokerage/transaction_summary) → champs utiles à l'interface."""
    tier = raw.get("fee_tier") or {}
    next_tier = raw.get("next_fee_tier") or {}
    return {
        "pricing_tier": tier.get("pricing_tier") or None,
        "taker_fee_rate": _number(tier.get("taker_fee_rate")),
        "maker_fee_rate": _number(tier.get("maker_fee_rate")),
        # Volume (USD) qui fixe le palier, et frais cumulés, tels que Coinbase les compte
        "total_volume": _number(raw.get("total_volume")) or 0.0,
        "total_fees": _number(raw.get("total_fees")) or 0.0,
        "next_tier": {
            "pricing_tier": next_tier.get("pricing_tier"),
            "taker_fee_rate": _number(next_tier.get("taker_fee_rate")),
            "maker_fee_rate": _number(next_tier.get("maker_fee_rate")),
            "volume_from": _number(next_tier.get("usd_from")),
        } if next_tier.get("pricing_tier") else None,
    }


async def read_fee_summary(exchange) -> dict:
    """Lit le résumé des frais et mémorise le taux taker (utilisé pour estimer les frais des ordres simulés)."""
    summary = parse_fee_summary(await exchange.get_fee_summary())
    if summary["taker_fee_rate"] is not None:
        _taker_rate.update(rate=summary["taker_fee_rate"], at=datetime.now())
    return summary


def fill_details(exchange_order: dict) -> dict:
    """Ordre ccxt → colonnes de la table orders. fee None tant que l'ordre n'est pas entièrement exécuté."""
    fee = exchange_order.get("fee") or {}
    closed = exchange_order.get("status") == "closed"
    return {
        "exchange_order_id": exchange_order.get("id"),
        "executed_price": _number(exchange_order.get("average")),
        "filled_amount": _number(exchange_order.get("filled")),
        "fee": _number(fee.get("cost")) if closed else None,
        "fee_currency": fee.get("currency") if closed else None,
        "fee_estimated": False if closed and fee.get("cost") is not None else None,
    }


def estimated_fee(price: float, amount: float, quote: str, rate: float | None = None) -> dict:
    """Frais estimés d'un ordre simulé, au taux taker du compte."""
    return {
        "fee": float(price) * float(amount) * (current_taker_rate() if rate is None else rate),
        "fee_currency": quote,
        "fee_estimated": True,
    }


async def wait_for_fill(exchange, exchange_order: dict, symbol: str, attempts: int = 5, delay: float = 1.0) -> dict:
    """
    Un ordre au marché est exécuté en quelques instants, mais Coinbase peut le renvoyer encore « open » juste après
    l'envoi : on le relit quelques fois. Rend les colonnes à enregistrer (frais NULL si toujours pas fini).
    """
    order = exchange_order
    for attempt in range(attempts):
        if order.get("status") == "closed" or not order.get("id"):
            break
        await asyncio.sleep(delay)
        try:
            order = await exchange.get_order(order["id"], symbol)
        except Exception as e:
            bot_logger.warning(f"Fees: cannot read order {order.get('id')} ({attempt + 1}/{attempts}): {e}")
    return fill_details(order)


async def reconcile_fees(exchange, repository) -> int:
    """
    Ordres réels exécutés dont les frais ne sont pas encore connus (Coinbase n'avait pas fini de les remplir) :
    relus sur Coinbase et complétés. Rend le nombre d'ordres complétés.
    """
    completed = 0
    for order in repository.get_orders_missing_fees():
        try:
            details = fill_details(await exchange.get_order(order.exchange_order_id, order.symbol))
        except Exception as e:
            bot_logger.warning(f"Fees: cannot reconcile order {order.id}: {e}")
            continue
        if details["fee"] is not None:
            repository.update_order(id=order.id, updates=details)
            completed += 1
    return completed


async def refresh_fees_periodically(exchange, repository_factory, interval: int) -> None:
    """Tâche de fond : met à jour le taux taker du compte et rattrape les frais manquants, toutes les `interval` s."""
    while True:
        try:
            await read_fee_summary(exchange)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # pas de clé, droit View absent... : le taux par défaut reste utilisé
            bot_logger.warning(f"Fees: summary unavailable: {e}")
        try:
            repository = repository_factory()
            try:
                completed = await reconcile_fees(exchange, repository)
            finally:
                repository.close()
            if completed:
                bot_logger.info(f"Fees: {completed} order(s) completed with their real fees")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            bot_logger.warning(f"Fees: reconciliation failed: {e}")
        await asyncio.sleep(interval)
