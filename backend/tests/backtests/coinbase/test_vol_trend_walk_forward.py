"""
Étape 2 : suivi de tendance avec mise ajustée à la volatilité (tests/backtests/vol_trend.py), validé hors
échantillon (walk-forward) sur BTC, ETH, SOL en EUR, bougies journalières, frais Coinbase.
Référence : le bot actuel (croisement 50/200, stop 20 %, config par défaut de POST /bots).

Données : voir test_moving_avg_walk_forward.py.
Slow: excluded from a plain `pytest` by pytest.ini, run it with:
    pytest tests/backtests/coinbase/test_vol_trend_walk_forward.py -s -o addopts=""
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
from tests.backtests.vol_trend import VolTrendConfig, run_vol_trend

logging.disable(logging.CRITICAL)

ASSETS = ["BTC-EUR", "ETH-EUR", "SOL-EUR"]
FIRST_YEAR, LAST_YEAR = 2019, 2026
TEST_YEARS = [2021, 2022, 2023, 2024, 2025, 2026]

SIGNALS = [
    ("sma", 50, 0), ("sma", 100, 0), ("sma", 200, 0),
    ("mom", 30, 0), ("mom", 90, 0), ("mom", 180, 0),
    ("donchian", 20, 10), ("donchian", 55, 20), ("donchian", 100, 50),
]
TARGET_VOLS = [0.0, 0.40, 0.60]
CONFIGS = [VolTrendConfig(signal, n, m, target_vol) for signal, n, m in SIGNALS for target_vol in TARGET_VOLS]

REFERENCE = "bot actuel : MA 50/200 SL20"
ENSEMBLE = f"ensemble des {len(CONFIGS)} configs"
REFERENCE_STRATEGY = dict(timeframe="1d", short_window=50, long_window=200, stop_loss_pct=0.20, take_profit_pct=0)


@pytest.mark.asyncio
async def test_vol_trend_walk_forward():
    candles = {asset: load_period(asset, "1d", FIRST_YEAR, LAST_YEAR) for asset in ASSETS}
    candles = {asset: frame for asset, frame in candles.items() if not frame.empty}
    if not candles:
        pytest.skip("No 1d candles, see test_moving_avg_walk_forward.py")

    max_warmup = max([config.warmup for config in CONFIGS] + [200])
    ready = {asset: candle_dates(frame)[0] + pd.Timedelta(days=max_warmup) for asset, frame in candles.items()}
    holds = {asset: buy_and_hold_curve(frame) for asset, frame in candles.items()}

    runs = {config.name: {asset: run_vol_trend(frame, config, FEE_RATE) for asset, frame in candles.items()}
            for config in CONFIGS}

    # Ensemble : capital de chaque actif réparti à parts égales entre les 27 configs, sans en choisir aucune
    runs[ENSEMBLE] = {
        asset: BacktestRun(
            curve=pd.concat([runs[c.name][asset].curve for c in CONFIGS], axis=1).mean(axis=1),
            entry_dates=pd.DatetimeIndex(sorted({d for c in CONFIGS for d in runs[c.name][asset].entry_dates})),
        )
        for asset in candles
    }

    runs[REFERENCE] = {}
    for asset, frame in candles.items():
        trades = await run_backtest_trades(frame, MovingAverageCrossoverStrategy(symbol="BTC/EUR", **REFERENCE_STRATEGY))
        dates = candle_dates(frame)
        runs[REFERENCE][asset] = BacktestRun(
            curve=equity_curve(frame, trades, FEE_RATE),
            entry_dates=pd.DatetimeIndex([dates[t.entry_index] for t in trades]),
        )

    results = walk_forward(runs, holds, ready, yearly_folds(TEST_YEARS), reference=REFERENCE)
    print_walk_forward(results, REFERENCE, FEE_RATE)
    fixed_rows = fixed_config_results(runs, results)
    print_fixed_configs(fixed_rows, results)

    report = walk_forward_report(
        title="Tendance + mise ajustée à la volatilité — walk-forward",
        description=(
            "Signal de tendance (moyenne mobile, momentum ou cassure Donchian) sur bougies journalières, exposition "
            "réduite quand la volatilité dépasse la cible. Config choisie chaque année sur les 2 années précédentes "
            "parmi 27 configs, leur ensemble (capital réparti entre les 27) et le bot actuel, testée sur l'année suivante."
        ),
        results=results, fixed_rows=fixed_rows, reference=REFERENCE, fee_rate=FEE_RATE,
    )
    print(f"\n  Rapport JSON : {save_report(report, 'coinbase', 'vol_trend_walk_forward')}")

    assert results, "No fold could be evaluated: download more history"
