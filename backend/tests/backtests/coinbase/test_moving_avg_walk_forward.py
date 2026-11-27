"""
Validation hors échantillon (walk-forward) du croisement de moyennes mobiles, bougies journalières,
sur plusieurs actifs Coinbase en EUR. Voir tests/backtests/validation.py pour le principe.

Données (from backend/) :
    for s in BTC/EUR ETH/EUR SOL/EUR; do
        python scripts/download_coinbase_candles.py --symbol $s --timeframe 1d --start 2019-01 --end 2026-10
    done

Slow (~3 min): excluded from a plain `pytest` by pytest.ini, run it with:
    pytest tests/backtests/coinbase/test_moving_avg_walk_forward.py -s -o addopts=""
"""
import logging

import pandas as pd
import pytest

from app.bots.strategies.moving_average_crossover import MovingAverageCrossoverStrategy
from tests.backtests.coinbase.market import FEE_RATE, load_period
from tests.backtests.engine import run_backtest_trades
from tests.backtests.validation import (
    BacktestRun,
    buy_and_hold_curve,
    candle_dates,
    equity_curve,
    fixed_config_results,
    print_fixed_configs,
    print_walk_forward,
    save_report,
    walk_forward,
    walk_forward_report,
    yearly_folds,
)

logging.disable(logging.CRITICAL)

ASSETS = ["BTC-EUR", "ETH-EUR", "SOL-EUR"]
FIRST_YEAR, LAST_YEAR = 2019, 2026
TEST_YEARS = [2021, 2022, 2023, 2024, 2025, 2026]
TIMEFRAME = "1d"

NO_STOP = 0.99  # stop si large qu'il ne se déclenche jamais
WINDOWS = [(10, 30), (20, 50), (30, 80), (20, 100), (50, 100), (50, 200)]
# Règles de sortie, combinées avec chaque paire de moyennes
EXITS = {
    "croisement":        {"stop_loss_pct": NO_STOP},
    "croisement SL20":   {"stop_loss_pct": 0.20},
    "BT trail20 noX":    {"stop_loss_pct": 0.20, "trailing_stop_pct": 0.20, "buy_while_trend": True, "exit_on_crossover": False},
    "BT trail30 noX":    {"stop_loss_pct": 0.30, "trailing_stop_pct": 0.30, "buy_while_trend": True, "exit_on_crossover": False},
}
CONFIGS = {
    f"{short}/{long} {exit_name}": {"short_window": short, "long_window": long, "take_profit_pct": 0, **exit_params}
    for short, long in WINDOWS
    for exit_name, exit_params in EXITS.items()
}
# Config par défaut de POST /bots (app/api/commands/bots.py)
REFERENCE = "50/200 croisement SL20"


def build_strategy(params: dict) -> MovingAverageCrossoverStrategy:
    return MovingAverageCrossoverStrategy(symbol="BTC/EUR", timeframe=TIMEFRAME, **params)


@pytest.mark.asyncio
async def test_moving_avg_walk_forward():
    candles = {asset: load_period(asset, TIMEFRAME, FIRST_YEAR, LAST_YEAR) for asset in ASSETS}
    candles = {asset: frame for asset, frame in candles.items() if not frame.empty}
    if not candles:
        pytest.skip("No 1d candles, see the download command in this file's docstring")

    max_warmup = max(build_strategy(params).warmup_window for params in CONFIGS.values())
    candle_duration = pd.Timedelta(TIMEFRAME)
    ready = {asset: candle_dates(frame)[0] + max_warmup * candle_duration for asset, frame in candles.items()}
    holds = {asset: buy_and_hold_curve(frame) for asset, frame in candles.items()}

    runs = {}
    for name, params in CONFIGS.items():
        runs[name] = {}
        for asset, frame in candles.items():
            trades = await run_backtest_trades(frame, build_strategy(params))
            dates = candle_dates(frame)
            runs[name][asset] = BacktestRun(
                curve=equity_curve(frame, trades, FEE_RATE),
                entry_dates=pd.DatetimeIndex([dates[t.entry_index] for t in trades]),
            )

    for asset, frame in candles.items():
        print(f"{asset}: {candle_dates(frame)[0]:%Y-%m-%d} → {candle_dates(frame)[-1]:%Y-%m-%d}, "
              f"utilisable à partir du {ready[asset]:%Y-%m-%d} (préchauffage {max_warmup} bougies)")

    results = walk_forward(runs, holds, ready, yearly_folds(TEST_YEARS), reference=REFERENCE)
    print_walk_forward(results, REFERENCE, FEE_RATE)
    fixed_rows = fixed_config_results(runs, results)
    print_fixed_configs(fixed_rows, results)

    report = walk_forward_report(
        title="Croisement de moyennes mobiles — walk-forward",
        description=(
            "Stratégie actuelle des bots (MovingAverageCrossoverStrategy), bougies journalières. Config choisie chaque "
            f"année sur les 2 années précédentes parmi {len(CONFIGS)} configs, testée sur l'année suivante."
        ),
        results=results, fixed_rows=fixed_rows, reference=REFERENCE, fee_rate=FEE_RATE,
    )
    print(f"\n  Rapport JSON : {save_report(report, 'coinbase', 'moving_avg_walk_forward')}")

    assert results, "No fold could be evaluated: download more history"
