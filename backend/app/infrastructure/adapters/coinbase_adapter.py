import uuid

import ccxt
import ccxt.async_support as ccxt_async
import pandas as pd

from app.infrastructure.adapters.market_data_provider_interface import MarketDataProviderInterface
from app.services.logging import bot_logger


# Soldes de l'API Advanced Trade (v3), limités au portefeuille de la clé. Par défaut ccxt lit l'API v2 de l'app
# Coinbase, qui additionne tous les portefeuilles du compte : un bot dimensionnerait ses achats sur tout le compte.
PORTFOLIO_BALANCE = {"v3": True}


class CoinbaseAdapter(MarketDataProviderInterface):
    """
    Coinbase Advanced Trade adapter (via ccxt).

    Coinbase has no testnet. When `sandbox=True`, the adapter runs in paper trading mode:
    market data comes from the live Coinbase API, but orders are only simulated and logged,
    never sent to the exchange.

    Credentials are a Coinbase Developer Platform (CDP) API key:
    - api_key: the key name, e.g. "organizations/{org_id}/apiKeys/{key_id}"
    - secret:  the ECDSA private key, e.g. "-----BEGIN EC PRIVATE KEY-----\n...\n-----END EC PRIVATE KEY-----\n"
    """

    MAX_CANDLES_PER_REQUEST = 300

    def __init__(self, api_key: str | None, secret: str | None, sandbox: bool = True):
        self.client = ccxt_async.coinbase({
            "apiKey": api_key,
            "secret": secret,
            "enableRateLimit": True,
        })
        self.paper_trading = sandbox

    def milliseconds(self) -> int:
        return self.client.milliseconds() # cctx.milliseconds

    def parse_timeframe(self, timeframe: str) -> int:
        return self.client.parse_timeframe(timeframe)

    def tick(self) -> bool:
        # Live data always advances
        return True

    async def get_history(self, symbol: str, timeframe: str, limit: int = 250) -> pd.DataFrame:
        """
            Return a DataFrame containing historical market data of OHLCV (Open, High, Low, Close, Volume) for the
            configured trading symbol and timeframe.
            - Calls Coinbase API
            - Downloads candles
            - Converts to a dataframe

            limit : int, optional (default=250)
                The maximum number of OHLCV candles to retrieve. The actual historical
                coverage depends on the configured timeframe. For example, with a
                timeframe of "1h" and limit=100, approximately 100 hours of historical
                data (~4.2 days) will be fetched.
                but 100 is not enought to get good statistic indicators, so better to use approximativelly 5* the long window
                limit = max(200, self.long_window * 5)
                This will make indicator more "mature" and steady
                /!\\ Coinbase returns at most 300 candles per request.
            timeframe : str
                Coinbase supports: 1m, 5m, 15m, 30m, 1h, 2h, 6h, 1d (no 4h)
        """
        try:
            # Au-delà de 300, Coinbase renvoie les 300 bougies qui suivent `since`, donc de vieilles bougies et pas
            # les dernières (ex. 1d avec limit=1000 : des bougies d'il y a ~2 ans). Les moyennes mobiles simples
            # n'ont besoin que de leurs N dernières bougies : 300 suffisent tant que la plus longue fenêtre est < 300.
            limit = min(limit, self.MAX_CANDLES_PER_REQUEST)
            since = self.milliseconds() - (limit * self.parse_timeframe(timeframe) * 1000)  # if timeframe = 1h, limit * timeframe = 100 * 1h = 100h = 4.2days

            ohlcv = await self.fetch_ohlcv(symbol=symbol, timeframe=timeframe, since=since, limit=limit)

            dataframe = pd.DataFrame(
                ohlcv,
                columns=["timestamp", "open", "high", "low", "close", "volume"],
            )
            dataframe["timestamp"] = pd.to_datetime(dataframe["timestamp"], unit="ms")
            return dataframe

        except Exception as e:
            print(f"Error retrieving historical data: {e}")
            return pd.DataFrame()

    # @param symbol
    #   "BTC/EUR"  → trading Bitcoin against euros
    #   "BTC/USDC" → trading Bitcoin against USD Coin (MiCA compliant stablecoin, USDT is not available in the EEA)
    #   "ETH/BTC"  → trading Ethereum against Bitcoin
    async def get_price(self, symbol: str) -> float:
        ticker = await self.client.fetch_ticker(symbol)
        return ticker["last"]

    async def get_free_balance(self, currency: str) -> float | None:
        """
        Solde disponible sur le compte Coinbase, ex. get_free_balance("EUR").
        En paper trading, None : les ordres sont simulés, le bot utilise son capital fixe.
        """
        if self.paper_trading:
            return None
        balance = await self.client.fetch_balance(PORTFOLIO_BALANCE)
        return float(balance.get("free", {}).get(currency) or 0.0)

    async def get_balances(self) -> dict[str, dict[str, float]]:
        """
        Soldes non nuls du portefeuille de la clé, ex. {"EUR": {"total": 120.0, "free": 100.0}}.
        Lecture seule, même en paper trading.
        """
        balance = await self.client.fetch_balance(PORTFOLIO_BALANCE)
        totals = balance.get("total") or {}
        free = balance.get("free") or {}
        return {
            currency: {"total": float(total), "free": float(free.get(currency) or 0.0)}
            for currency, total in totals.items()
            if total
        }

    async def get_portfolio(self) -> dict:
        """
        Portefeuille Coinbase auquel la clé est rattachée (choisi à la création de la clé) : {uuid, name, type}.
        Les soldes lus et les ordres passés avec la clé sont ceux de ce portefeuille.
        """
        permissions = await self.client.v3PrivateGetBrokerageKeyPermissions()
        uuid = permissions.get("portfolio_uuid")
        portfolio = {"uuid": uuid, "name": None, "type": permissions.get("portfolio_type")}
        try:
            listed = await self.client.v3PrivateGetBrokeragePortfolios()
            match = next((p for p in listed.get("portfolios", []) if p.get("uuid") == uuid), None)
            if match:
                portfolio["name"] = match.get("name")
        except Exception as e:
            bot_logger.warning(f"Coinbase: cannot list portfolios: {e}")
        return portfolio

    async def get_order(self, order_id: str, symbol: str) -> dict:
        """Ordre passé sur l'exchange (statut, quantité et prix moyen exécutés, frais). Lecture seule."""
        return await self.client.fetch_order(order_id, symbol)

    async def get_fee_summary(self) -> dict:
        """Résumé des frais du compte (palier, taux maker / taker, volume et frais cumulés). Lecture seule."""
        return await self.client.v3PrivateGetBrokerageTransactionSummary({"product_type": "SPOT"})

    async def fetch_ohlcv(self, symbol: str, timeframe: str = "1m", since: int | None = None, limit: int = 30):
        """
        Fetch OHLCV candels and return: [timestamp, open, high, low, close, volume]
        - since: timestamp in milliseconds, optional
        - limit: number of candles
        """
        return await self.client.fetch_ohlcv(
            symbol, timeframe=timeframe,since=since, limit=limit
        )

    async def close(self):
        await self.client.close()

    async def _simulate_market_order(self, side: str, symbol: str, amount: float) -> dict:
        """Paper trading: build a fake filled order at the current market price, nothing is sent to Coinbase."""
        price = await self.get_price(symbol)
        order = {
            "id": f"paper-{uuid.uuid4()}",
            "symbol": symbol,
            "type": "market",
            "side": side,
            "amount": amount,
            "filled": amount,
            "average": price,
            "cost": amount * price,
            "status": "closed",
        }
        bot_logger.info(
            f"PAPER MARKET {side.upper()} | id={order['id']} | symbol={symbol} "
            f"| amount={amount} | price={price}"
        )
        return order

    async def place_market_buy(self, symbol: str, amount: float):
        """Place a market buy order for the given symbol and amount.
        :param symbol: The trading pair symbol, e.g., "BTC/EUR"
        :param amount: The amount of BTC to buy, e.g., 0.0001 for 0.0001 BTC"""

        try:
            bot_logger.info(f"Placing MARKET BUY | symbol={symbol} | raw_amount={amount}"
                            )
            # Ensure markets are loaded
            await self.client.load_markets()

            # Adjust precision
            amount = self.client.amount_to_precision(symbol, amount)

            bot_logger.info(f"Adjusted amount to precision: {amount}")

            if self.paper_trading:
                return await self._simulate_market_order("buy", symbol, float(amount))

            # Coinbase market buys are expressed in quote currency (cost to spend),
            # so ccxt needs the current price to convert the BTC amount into a cost
            price = await self.get_price(symbol)
            order = await self.client.create_market_buy_order(symbol, amount, params={"price": price})

            bot_logger.info(
                f"MARKET BUY SUCCESS | id={order.get('id')} "
                f"| filled={order.get('filled')} "
                f"| avg_price={order.get('average')} "
                f"| status={order.get('status')}"
            )
            return order

        except ccxt.InsufficientFunds as e:
            bot_logger.error(f"MARKET BUY FAILED - Insufficient Funds | "f"symbol={symbol} | amount={amount} | error={str(e)}")
            raise
        except ccxt.InvalidOrder as e:
            bot_logger.error(f"MARKET BUY FAILED - Invalid Order | "f"symbol={symbol} | amount={amount} | error={str(e)}")
            raise
        except ccxt.ExchangeError as e:
            bot_logger.error(f"MARKET BUY FAILED - Exchange Error | "f"symbol={symbol} | error={str(e)}")
            raise
        except Exception as e:
            bot_logger.exception(f"MARKET BUY FAILED - Unexpected Error | "f"symbol={symbol} | error={str(e)}")
            raise


    async def place_market_sell(self, symbol: str, amount: float):
        try:
            bot_logger.info(f"Placing MARKET SELL | symbol={symbol} | raw_amount={amount}")

            # Ensure markets are loaded
            await self.client.load_markets()

            # Adjust precision
            amount = self.client.amount_to_precision(symbol, amount)

            bot_logger.info(f"Adjusted amount to precision: {amount}")

            if self.paper_trading:
                return await self._simulate_market_order("sell", symbol, float(amount))

            order = await self.client.create_market_sell_order(symbol, amount)

            bot_logger.info(
                f"MARKET SELL SUCCESS | id={order.get('id')} "
                f"| filled={order.get('filled')} "
                f"| avg_price={order.get('average')} "
                f"| status={order.get('status')}"
            )

            return order

        except ccxt.InsufficientFunds as e:
            bot_logger.error(f"MARKET SELL FAILED - Insufficient Funds | "f"symbol={symbol} | amount={amount} | error={str(e)}")
            raise
        except ccxt.InvalidOrder as e:
            bot_logger.error(f"MARKET SELL FAILED - Invalid Order | "f"symbol={symbol} | amount={amount} | error={str(e)}")
            raise
        except ccxt.ExchangeError as e:
            bot_logger.error(f"MARKET SELL FAILED - Exchange Error | "f"symbol={symbol} | error={str(e)}")
            raise
        except Exception as e:
            bot_logger.exception(f"MARKET SELL FAILED - Unexpected Error | "f"symbol={symbol} | error={str(e)}")
            raise

    async def place_limit_buy(self, symbol: str, amount: float, price: float):
        if self.paper_trading:
            raise NotImplementedError("Limit orders are not simulated in paper trading mode")
        return await self.client.create_limit_buy_order(symbol, amount, price)

    async def place_limit_sell(self, symbol: str, amount: float, price: float):
        if self.paper_trading:
            raise NotImplementedError("Limit orders are not simulated in paper trading mode")
        return await self.client.create_limit_sell_order(symbol, amount, price)
