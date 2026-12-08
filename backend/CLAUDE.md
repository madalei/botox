# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Run the FastAPI server
uvicorn app.main:app --reload

# Run all tests
pytest

# Run a single test file
pytest tests/backtests/coinbase/test_backtest_moving_avg_strategy.py

# Run a single test by name
pytest tests/backtests/coinbase/test_backtest_moving_avg_strategy.py::test_backtest_1h_2024

# Run tests with coverage
pytest --cov
```

Tests require a running PostgreSQL instance. The test DB config is in `.env.test` (`postgresql://botox_user:botoxine@localhost:5432/botox_test`).

## Architecture

This is a **FastAPI-based algorithmic trading backend** that runs trading bots on Coinbase (Advanced Trade API) or Binance, via `ccxt`. The exchange is picked at startup by the `EXCHANGE` env var (`coinbase` by default, since Binance is not MiCA compliant in France); all bots use the same one.

### Core Flow

```
POST /bots → BotManager.start_bot() → BaseBot.run() [loop]
                                          └→ Strategy.generate_signals(exchange, capital)
                                          └→ OrderService.create_order() → DB
                                          └→ OrderService.execute_order() → CoinbaseAdapter | BinanceAdapter
```

### Key Components

**`app/main.py`** — FastAPI lifespan builds the exchange adapter with `create_exchange()` (`app/infrastructure/adapters/exchange_factory.py`, driven by `EXCHANGE`), then `OrderService`, and `BotManager` stored in `app.state`. All bots share these singletons.

**`app/bots/base.py` (`BaseBot`)** — The trading loop. Each bot runs `tick()` every `check_interval` seconds (default 900s / 15min). `tick()` reads the free quote-currency balance (`exchange.get_free_balance`, falls back to the fixed `capital` in paper trading or on error) (a failed read of a real bot is kept in `balance_error` / `balance_checked_at`, listed by `GET /bots/running` and shown as an alert in the Bots tab) → calls strategy → persists order → executes order. If the order FAILED on the exchange, the strategy state is rolled back; any state change is saved to `bots.state` through `save_state`.

**`app/bots/bot_manager.py` (`BotManager`)** — Registry of running bots (asyncio tasks). On startup (`restore_bots()` in the lifespan), bots with status `R` and a saved `state` are rebuilt by `build_bot_from_orm` with their open position and `check_interval` (stored in `params`). Bots without state (created before that column) are not auto-restarted, use `POST /bots/{id}/restart`. `POST /bots/{id}/stop` sets status `S` (an open position is not sold). `DELETE /bots/{id}` (stopped bots only, 409 if running; `BotRepository.delete_or_archive`) deletes a bot with its orders when it has no executed real order, otherwise archives it (status `A`: hidden from `GET /bots`, never restored nor restartable, its orders stay for the reporting, CSV export and fees).

**`app/bots/strategies/moving_average_crossover.py` (`MovingAverageCrossoverStrategy`)** — A Pydantic `BaseModel` (not an ABC subclass, unlike `BaseStrategy` in `base.py`). Detects MA crossovers from OHLCV data and returns an `Order` object or `None`. Runtime state (position open, entry price, stops, highest price) is stored in Pydantic `PrivateAttr`, exported / reloaded as JSON with `get_state()` / `load_state()`. Optional `trend_window` (0 = off) only allows BUYs above that moving average. Optional `trailing_stop_pct` (0 = off) raises the stop loss below the highest price since entry, from the next candle on; `take_profit_pct = 0` disables the take profit. `buy_while_trend=True` buys on any candle where short MA > long MA (not only on the crossover); `exit_on_crossover=False` leaves exits to the stops. Stop loss / take profit are checked against the candle low / high (exit at the level, or at the open on a gap; the entry candle only uses its close). Live, the exchange also returns the candle still forming (detected by `timestamp + timeframe > now`): signals (crossovers, buys, trailing stop) only use closed candles, each closed candle is processed once (`_last_candle_time`, saved in the state), and the forming candle is only checked for stop loss / take profit on every tick; after such an exit no other signal is taken on that candle (`_exit_candle_time`), as in the backtest. Backtest candles are all closed, so backtests are unaffected.

**`app/bots/strategies/trend_volatility.py` (`TrendVolatilityStrategy`)** — Same interface as the MA strategy (`generate_signals`, `get_state` / `load_state`, registered in `bot_factory.STRATEGY_REGISTRY`), created with `POST /bots/trend-volatility` (`TrendVolatilityParams`, defaults Donchian 55/20, target volatility 40 %, 1d). On each closed candle: no position and trend signal on → buy `capital × risk_per_trade × min(1, target_vol / realized volatility)`; position open and signal off → sell the whole quantity. No stop loss (the Donchian low is the exit) and the forming candle is ignored. Indicators live in `app/bots/strategies/indicators.py` (`trend_signal`, `volatility_scale`), shared with the research model `tests/backtests/vol_trend.py`; `tests/backtests/coinbase/test_trend_volatility_backtest.py` checks that the strategy replayed candle by candle takes exactly the trades of `run_entry_sized()` (the walk-forward-validated model). Forming-candle helpers shared by both strategies: `app/bots/strategies/candles.py`.

**Paper trading per bot** — `BaseBot.paper_trading` (set at creation, `paper_trading` field of `POST /bots` and `POST /bots/trend-volatility`, **true by default**, forced true when the server runs with `USE_SANDBOX=True`; saved in `bots.params` with the fictitious `capital`, restored by `build_bot_from_orm`, bots created before default to real). A paper bot sizes its orders on its fixed `capital` (never reads the real balance) and `OrderService.execute_order(..., paper=True)` only marks the order executed, nothing is sent to the exchange. `orders.paper` (added by `upgrade_schema()`) is true for simulated orders (paper bot or sandbox server). `GET /system/status` gives the server mode to the frontend.

**`app/services/reporting.py`** — Bot results for `GET /reporting` (`app/api/queries/reporting.py`, frontend "Reporting" tab). Executed orders of each bot are paired BUY → next SELL (`pair_trades`), P&L net of an estimated fee (`FEE_RATE` 0.6 % per side, real fees are not stored); a last BUY without SELL is the open position, valued at the current price (fetched only for those symbols, `None` if unavailable). Totals and the cumulative P&L series are split by mode (`paper` / `real`; an order with `paper` NULL takes its bot's mode) and by quote currency, never summed across them.

**`app/services/fees.py`** — Trading fees. A real order is read back on Coinbase after execution (`wait_for_fill`: `exchange.get_order` until closed, a few 1 s retries) to store `orders.exchange_order_id`, `executed_price`, `filled_amount`, `fee`, `fee_currency`, `fee_estimated=False`; a fee not yet available stays NULL and `reconcile_fees()` completes it later. A simulated order (paper bot, `orders.paper`, or adapter in sandbox) gets `fee_estimated=True` at the account taker rate (`current_taker_rate()`, read from `brokerage/transaction_summary`, default 0.6 %) and is never looked up on Coinbase. `refresh_fees_periodically()` (lifespan, every `FEES_REFRESH_INTERVAL` s, 900 by default, 0 = off) refreshes the rate and reconciles. `GET /fees/summary` serves the parsed summary (tier, maker / taker rates, volume, next tier); `GET /orders/export.csv` exports every order with its fill and fee. The reporting uses recorded fills and fees (`order_fill`, `order_fee`: real / estimated / pending / default) and the account taker rate for the rest.

**`app/services/wallet.py`** — Exchange account: `read_wallet()` values every balance of `exchange.get_balances()` (read-only `fetch_balance`, also in paper trading / sandbox) at its last `<currency>/EUR` price (`None` if no pair), served by `GET /wallet` (503 if unreadable, e.g. no API key). `record_wallet_periodically()` is started in the lifespan and saves a `WalletSnapshot` (table `wallet_snapshots`, created by `upgrade_schema()`) every `WALLET_SNAPSHOT_INTERVAL` seconds (3600 by default, 0 = off); `GET /wallet/history?days=` returns them for the frontend chart.

**`app/infrastructure/adapters/market_data_provider_interface.py` (`MarketDataProviderInterface`)** — Abstract interface implemented by both:
- `CoinbaseAdapter` — live exchange, async `get_history()` calls Coinbase API. Coinbase has no testnet: with `USE_SANDBOX=True` it runs in paper trading mode (live prices, orders simulated, never sent). Supported timeframes: 1m, 5m, 15m, 30m, 1h, 2h, 6h, 1d. `get_history()` caps `limit` at 300 (Coinbase max per request; above it, the candles after `since` would be old ones, not the latest).
- `BinanceAdapter` — live exchange via the Binance API. With `USE_SANDBOX=True` orders go to the Binance testnet (`BINANCE_API_KEY_SANDBOX` / `BINANCE_API_SECRET_SANDBOX`), otherwise production keys (`BINANCE_API_KEY_PRODUCTION` / `BINANCE_API_SECRET_PRODUCTION`).
- `HistoricalExchange` — uses a cursor over a DataFrame for backtesting

**`app/services/order_service.py` (`OrderService`)** — `create_order()` persists to DB; `execute_order()` dispatches to the active adapter's `place_market_buy/sell()`.

**`app/repositories/`** — SQLAlchemy repositories. `OrderRepository` accepts an optional `Session`; if none given, it creates its own via `SessionLocal()` and must be explicitly closed. When a `Session` is injected (FastAPI `Depends`), closing is skipped.

**`app/api/`** — Routes split into `commands/` (write operations: `POST /bots`, `POST /bots/trend-volatility`) and `queries/` (read operations: `GET /bots`, `GET /bots/running`, `GET /reporting`, `GET /wallet`, `GET /wallet/history`, `GET /fees/summary`, `GET /orders/export.csv`, market data endpoints of the active exchange only: `/coinbase/...` or `/binance/...`).

### Database

PostgreSQL with SQLAlchemy ORM (no Alembic migrations yet — `app/infrastructure/migrations/schema.sql` only runs when the Docker Postgres volume is empty). Columns added later are added to existing databases at startup by `upgrade_schema()` (`app/infrastructure/adapters/database.py`, `ADD COLUMN IF NOT EXISTS`), also called by the test `engine` fixture: add new columns there too. Tables: `bots` (with `state` JSONB), `orders`, `bot_logs`, `wallet_snapshots`.

### Testing Patterns

- `tests/conftest.py` — `test_db` fixture wraps each test in a transaction that is rolled back, keeping the DB clean.
- Backtests live in `tests/backtests/`: the exchange-agnostic engine (`engine.py`: `run_backtest()`, `compute_pnl(orders, fee_rate)` net of fees) plus one folder per exchange, `coinbase/` (used) and `binance/` (unused for now). Each has a `market.py` (CSV loader, `load_year()`, taker `FEE_RATE`), its `data/` CSVs and its tests. Historical candles only; live trading uses the exchange selected by `EXCHANGE`.
- Coinbase candles are downloaded into `tests/backtests/coinbase/data/` with `python scripts/download_coinbase_candles.py --symbol BTC/EUR --timeframe 1h --start 2022-01 --end 2026-09` (no 4h on Coinbase, use 6h) (public endpoint, no API key). They have a header row, unlike the Binance ones (from `data.binance.vision`).
- `tests/backtests/conftest.py` saves what each backtest prints into `tests/backtests/reports/<exchange>/<test name>_<date>_<time>.txt` (gitignored).
- The parameter sweeps (`tests/backtests/coinbase/test_*_params_sweep.py`, built on `coinbase/sweep.py`; Binance has older ones) are slow and excluded in `pytest.ini`; run them with `-o addopts=""`.
- Walk-forward (out-of-sample) validation: `tests/backtests/validation.py` (equity curves, max drawdown, `walk_forward()`: config chosen on the 2 previous years, measured on the next one, several assets in equal shares, vs a fixed reference and buy & hold), unit-tested in `tests/backtests/test_validation.py`. `tests/backtests/coinbase/test_moving_avg_walk_forward.py` runs it on BTC/ETH/SOL-EUR 1d candles (download from 2019-01); slow, excluded in `pytest.ini` like the sweeps.
- `tests/backtests/vol_trend.py`: research model (not wired to the bots, it holds fractional positions), daily trend signal (`sma` / `mom` / `donchian`) × exposure scaled down to a target volatility, rebalanced past a threshold, fees on every change. Validated by `tests/backtests/coinbase/test_vol_trend_walk_forward.py` (27 configs + their ensemble + the current bot as reference; fast, ~6 s, but excluded like the other walk-forwards). `run_entry_sized()` is the variant the current bot engine can execute (one position, size = capital × volatility scale fixed at entry, full exit when the trend turns), validated by `tests/backtests/coinbase/test_vol_sized_walk_forward.py` against the current bot and the continuous ensemble (both excluded from the selection with `candidates`).
- `tests/backtests/rotation.py`: research model, rotation between cryptos (hold the `top_k` with the highest rise over `lookback` days, equal shares, rebalanced weekly or monthly, optional bear-market filter: BTC under its moving average → cash, or negative rise → cash), plus `equal_weight_hold()` (benchmark reset to equal shares every year). Validated by `tests/backtests/coinbase/test_rotation_walk_forward.py` on every Coinbase EUR pair (~30, downloaded from 2019-01) and on BTC/ETH/SOL only; the basket is passed to `walk_forward()` as a single asset, and buy & hold comparisons are excluded from the selection with `candidates`. Bias: only pairs still listed today.
- Walk-forward tests also write a JSON report (`validation.save_report()`, next to the `.txt` ones in `tests/backtests/reports/<exchange>/`), served by `GET /reports` / `GET /reports/{id}` (`app/api/queries/reports.py`, folder set by `REPORTS_DIR`, path traversal refused) and shown in the frontend "Backtests" tab. `tests/` is not in the Docker image, so on the server the list is empty unless reports are copied there and `REPORTS_DIR` points to them.
- `tests/test_restore_compatibility.py` freezes the bot `params` / `state` that deployed versions saved in the database (`SAVED_BOTS`) and checks that `build_bot_from_orm` still restores them (parameters and open position), so a strategy change that would break `restore_bots()` after a deploy fails before it. A new strategy must add a saved bot there (checked against `STRATEGY_REGISTRY`); never edit an existing entry to make a test pass, convert the old format in `load_state()` / the strategy instead. New strategy fields need a default value.
- `@pytest.mark.asyncio` is required for async test functions.

### Environment

- `.env` — production/dev secrets (`EXCHANGE`, Coinbase CDP API key: `COINBASE_API_KEY_NAME` + `COINBASE_API_PRIVATE_KEY` as an ECDSA PEM with `\n` separators, Binance keys, DB URL)
- `.env.test` — loaded automatically by `conftest.py` via `pytest_configure()`