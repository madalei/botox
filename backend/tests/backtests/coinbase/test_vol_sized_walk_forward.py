"""
Étape 2a : la version de l'étape 2 exécutable par le bot actuel (tests/backtests/vol_trend.py, run_entry_sized) :
signal de tendance journalier, achat d'une taille calculée selon la volatilité au moment de l'achat, revente
complète quand la tendance se retourne. Validée hors échantillon (walk-forward) sur BTC, ETH, SOL en EUR,
frais Coinbase.

Question : fait-elle mieux que le bot actuel (croisement 50/200, stop 20 %) ? Comparaisons fixes, jamais
choisies par le walk-forward : le bot actuel et l'ensemble de l'étape 2 (ajusté en continu, pas exécutable
par le bot) pour mesurer ce que coûte la simplification.

Données : voir test_moving_avg_walk_forward.py.
Slow: excluded from a plain `pytest` by pytest.ini, run it with:
    pytest tests/backtests/coinbase/test_vol_sized_walk_forward.py -s -o addopts=""
"""
import logging

import pandas as pd
import pytest

from app.bots.strategies.moving_average_crossover import MovingAverageCrossoverStrategy
from tests.backtests.coinbase.market import FEE_RATE, load_period
from tests.backtests.coinbase.test_vol_trend_walk_forward import ASSETS, FIRST_YEAR, LAST_YEAR, SIGNALS, TEST_YEARS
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
from tests.backtests.vol_trend import VolTrendConfig, run_entry_sized, run_vol_trend

logging.disable(logging.CRITICAL)

TARGET_VOLS = [0.0, 0.40, 0.60]
CONFIGS = [VolTrendConfig(signal, n, m, target_vol) for signal, n, m in SIGNALS for target_vol in TARGET_VOLS]

REFERENCE = "bot actuel : MA 50/200 SL20"
CONTINUOUS = "étape 2 : ensemble ajusté en continu"
REFERENCE_STRATEGY = dict(timeframe="1d", short_window=50, long_window=200, stop_loss_pct=0.20, take_profit_pct=0)


def mean_run(runs: list[BacktestRun]) -> BacktestRun:
    """Capital réparti à parts égales entre plusieurs runs, sans rééquilibrage."""
    return BacktestRun(
        curve=pd.concat([run.curve for run in runs], axis=1).mean(axis=1),
        entry_dates=pd.DatetimeIndex(sorted({d for run in runs for d in run.entry_dates})),
    )


@pytest.mark.asyncio
async def test_vol_sized_walk_forward():
    candles = {asset: load_period(asset, "1d", FIRST_YEAR, LAST_YEAR) for asset in ASSETS}
    candles = {asset: frame for asset, frame in candles.items() if not frame.empty}
    if not candles:
        pytest.skip("No 1d candles, see test_moving_avg_walk_forward.py")

    max_warmup = max([config.warmup for config in CONFIGS] + [200])
    ready = {asset: candle_dates(frame)[0] + pd.Timedelta(days=max_warmup) for asset, frame in candles.items()}
    holds = {asset: buy_and_hold_curve(frame) for asset, frame in candles.items()}

    runs = {config.name: {asset: run_entry_sized(frame, config, FEE_RATE) for asset, frame in candles.items()}
            for config in CONFIGS}
    candidates = list(runs)

    runs[CONTINUOUS] = {
        asset: mean_run([run_vol_trend(frame, config, FEE_RATE) for config in CONFIGS])
        for asset, frame in candles.items()
    }
    runs[REFERENCE] = {}
    for asset, frame in candles.items():
        trades = await run_backtest_trades(frame, MovingAverageCrossoverStrategy(symbol="BTC/EUR", **REFERENCE_STRATEGY))
        dates = candle_dates(frame)
        runs[REFERENCE][asset] = BacktestRun(
            curve=equity_curve(frame, trades, FEE_RATE),
            entry_dates=pd.DatetimeIndex([dates[t.entry_index] for t in trades]),
        )

    results = walk_forward(runs, holds, ready, yearly_folds(TEST_YEARS), reference=REFERENCE, candidates=candidates)
    print_walk_forward(results, REFERENCE, FEE_RATE)
    fixed_rows = fixed_config_results(runs, results)
    print_fixed_configs(fixed_rows, results)

    report = walk_forward_report(
        title="Tendance, taille selon la volatilité à l'achat (exécutable par le bot) — walk-forward",
        description=(
            "Version de l'étape 2 que le bot actuel sait exécuter : signal de tendance journalier (moyenne mobile, "
            "momentum ou cassure Donchian), achat d'une part du capital fixée selon la volatilité au moment de "
            "l'achat (100 % sans cible), revente complète quand la tendance se retourne. Config choisie chaque année "
            f"sur les 2 années précédentes parmi {len(CONFIGS)} configs, testée sur l'année suivante. Comparaisons "
            "fixes : le bot actuel et l'ensemble de l'étape 2 (ajusté en continu)."
        ),
        results=results, fixed_rows=fixed_rows, reference=REFERENCE, fee_rate=FEE_RATE,
    )
    print(f"\n  Rapport JSON : {save_report(report, 'coinbase', 'vol_sized_walk_forward')}")

    assert results, "No fold could be evaluated: download more history"
