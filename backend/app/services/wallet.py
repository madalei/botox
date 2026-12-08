"""
Portefeuille de l'exchange : soldes valorisés dans une devise de référence (EUR), et enregistrement périodique de
leur valeur totale pour en tracer l'évolution (GET /wallet, GET /wallet/history, onglets Bots et Reporting).

La valeur suit tout ce qui touche le compte : trades des bots réels, mais aussi dépôts, retraits et achats faits à la
main. Les bots en paper trading n'y touchent pas.
"""
import asyncio
from datetime import datetime, timezone

from app.services.logging import bot_logger

QUOTE = "EUR"
# Devise intermédiaire quand une devise n'a pas de paire directe avec QUOTE
BRIDGE = "USDC"


async def read_wallet(exchange, quote: str = QUOTE) -> dict:
    """Soldes du compte, chaque devise valorisée au dernier prix de la paire <devise>/<quote> (None si pas de paire)."""
    balances = await exchange.get_balances()

    async def price(currency: str) -> float | None:
        if currency == quote:
            return 1.0
        try:
            return float(await exchange.get_price(f"{currency}/{quote}"))
        except Exception as direct_error:
            # Pas de paire directe (ex. EURC/EUR n'existe pas sur Coinbase) : via USDC, <devise>/USDC × USDC/<quote>
            if currency != BRIDGE:
                try:
                    to_bridge = float(await exchange.get_price(f"{currency}/{BRIDGE}"))
                    return to_bridge * float(await exchange.get_price(f"{BRIDGE}/{quote}"))
                except Exception:
                    pass
            bot_logger.warning(f"Wallet: no {currency}/{quote} price: {direct_error}")
            return None

    try:
        portfolio = await exchange.get_portfolio()
    except Exception as e:
        bot_logger.warning(f"Wallet: portfolio unknown: {e}")
        portfolio = None

    currencies = sorted(balances)
    prices = await asyncio.gather(*(price(currency) for currency in currencies))
    assets = []
    for currency, unit_price in zip(currencies, prices):
        total = balances[currency]["total"]
        assets.append({
            "currency": currency,
            "total": total,
            "free": balances[currency]["free"],
            "price": unit_price,
            "value": total * unit_price if unit_price is not None else None,
        })
    # Les plus grosses lignes d'abord, les devises sans prix à la fin
    assets.sort(key=lambda asset: (asset["value"] is None, -(asset["value"] or 0.0)))
    return {
        "taken_at": datetime.now(timezone.utc),
        "quote": quote,
        # Portefeuille Coinbase de la clé (les soldes sont les siens, pas ceux de tout le compte)
        "portfolio": portfolio,
        "total_value": sum(asset["value"] for asset in assets if asset["value"] is not None),
        "assets": assets,
        "unpriced": [asset["currency"] for asset in assets if asset["value"] is None],
    }


async def record_wallet(exchange, repository_factory) -> None:
    """Lit le portefeuille et enregistre sa valeur. repository_factory() rend un WalletRepository (fermé ensuite)."""
    wallet = await read_wallet(exchange)
    repository = repository_factory()
    try:
        repository.add_snapshot(wallet)
    finally:
        repository.close()


async def record_wallet_periodically(exchange, repository_factory, interval: int) -> None:
    """Tâche de fond lancée au démarrage : un relevé tout de suite, puis toutes les `interval` secondes."""
    while True:
        try:
            await record_wallet(exchange, repository_factory)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # clés absentes, exchange injoignable... : on réessaie au prochain relevé
            bot_logger.warning(f"Wallet snapshot failed: {e}")
        await asyncio.sleep(interval)
