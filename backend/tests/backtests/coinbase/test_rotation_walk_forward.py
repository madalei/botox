"""
Piste « battre le marché » n°1 : rotation entre cryptos selon leur hausse récente (tests/backtests/rotation.py),
validée hors échantillon (walk-forward) sur toutes les cryptos cotées en EUR sur Coinbase, bougies journalières,
frais Coinbase.

Objectif : faire mieux que le buy & hold à parts égales du même panier (remis à parts égales chaque année).
Comparaisons fixes, jamais choisies par le walk-forward : buy & hold BTC/ETH/SOL (le « marché » des rapports
précédents) et buy & hold BTC seul.

Données (from backend/, ~30 cryptos, quelques minutes) :
    for s in BTC ETH SOL ADA XRP ...; do python scripts/download_coinbase_candles.py --symbol $s/EUR --timeframe 1d --start 2019-01 --end 2026-11; done
Slow: excluded from a plain `pytest` by pytest.ini, run it with:
    pytest tests/backtests/coinbase/test_rotation_walk_forward.py -s -o addopts=""

Variante (piste n°2) : la même rotation limitée à BTC, ETH, SOL (test_rotation_btc_eth_sol_walk_forward).
"""
import logging

import pandas as pd
import pytest

from tests.backtests.coinbase.market import DATA_DIR, FEE_RATE, load_period
from tests.backtests.rotation import RotationConfig, close_matrix, equal_weight_hold, run_rotation
from tests.backtests.validation import (
    BacktestRun,
    fixed_config_results,
    print_fixed_configs,
    print_walk_forward,
    save_report,
    walk_forward,
    walk_forward_report,
    yearly_folds,
)

logging.disable(logging.CRITICAL)

FIRST_YEAR, LAST_YEAR = 2019, 2026
TEST_YEARS = [2021, 2022, 2023, 2024, 2025, 2026]
STABLECOINS = {"USDC-EUR", "USDT-EUR", "EURC-EUR"}
BASKET = "panier"  # tout le panier est un seul « actif » pour walk_forward : la rotation se fait à l'intérieur

CONFIGS = [
    RotationConfig(lookback, top_k, rebalance, filter)
    for lookback in (30, 60, 90, 180)
    for top_k in (3, 5)
    for rebalance in ("W", "M")
    for filter in ("none", "btc", "abs")
]
ENSEMBLE = f"ensemble des {len(CONFIGS)} configs"
REFERENCE = "buy & hold BTC/ETH/SOL"
HOLD_BTC = "buy & hold BTC"
MAJORS = ["BTC-EUR", "ETH-EUR", "SOL-EUR"]
MAJOR_CONFIGS = [
    RotationConfig(lookback, top_k, rebalance, filter)
    for lookback in (30, 60, 90, 180)
    for top_k in (1, 2)
    for rebalance in ("W", "M")
    for filter in ("none", "btc", "abs")
]
ENSEMBLE_MAJORS = f"ensemble des {len(MAJOR_CONFIGS)} configs"


def available_assets() -> list[str]:
    assets = {path.name.split("-1d-")[0] for path in DATA_DIR.glob("*-1d-*.csv")}
    return sorted(assets - STABLECOINS)


@pytest.mark.asyncio
async def test_rotation_walk_forward():
    candles = {asset: load_period(asset, "1d", FIRST_YEAR, LAST_YEAR) for asset in available_assets()}
    candles = {asset: frame for asset, frame in candles.items() if not frame.empty}
    if len(candles) < 5 or "BTC-EUR" not in candles:
        pytest.skip("Not enough 1d candles: download the EUR pairs, see the docstring")

    closes = close_matrix(candles)
    print(f"\n  Panier : {len(closes.columns)} cryptos ({', '.join(a.replace('-EUR', '') for a in closes.columns)})")
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        listed = closes.loc[str(year)].iloc[0].notna().sum()
        print(f"  Cotées au 1er janvier {year} : {listed}")

    runs = {config.name: {BASKET: run_rotation(closes, config, FEE_RATE)} for config in CONFIGS}
    runs[ENSEMBLE] = {BASKET: BacktestRun(
        curve=pd.concat([runs[c.name][BASKET].curve for c in CONFIGS], axis=1).mean(axis=1),
        entry_dates=pd.DatetimeIndex(sorted(d for c in CONFIGS for d in runs[c.name][BASKET].entry_dates)),
    )}
    candidates = list(runs)
    runs[REFERENCE] = {BASKET: equal_weight_hold(closes, MAJORS)}
    runs[HOLD_BTC] = {BASKET: equal_weight_hold(closes, ["BTC-EUR"])}

    holds = {BASKET: equal_weight_hold(closes).curve}
    max_warmup = max(config.warmup for config in CONFIGS)
    ready = {BASKET: closes.index[0] + pd.Timedelta(days=max_warmup)}

    results = walk_forward(
        runs, holds, ready, yearly_folds(TEST_YEARS), reference=REFERENCE, candidates=candidates
    )
    print_walk_forward(results, REFERENCE, FEE_RATE)
    fixed_rows = fixed_config_results(runs, results)
    print_fixed_configs(fixed_rows, results)

    report = walk_forward_report(
        title="Rotation entre cryptos (momentum) — walk-forward",
        description=(
            f"Chaque semaine ou chaque mois, garder les 3 ou 5 cryptos qui ont le plus monté sur 30 à 180 jours, "
            f"parmi les {len(closes.columns)} cotées en EUR sur Coinbase, avec ou sans filtre de marché baissier. "
            f"Config choisie chaque année sur les 2 années précédentes parmi {len(CONFIGS)} configs et leur "
            f"ensemble. Buy & hold : tout le panier à parts égales, remis à parts égales chaque année. "
            f"Biais : seules les cryptos encore cotées aujourd'hui sont dans le panier."
        ),
        results=results, fixed_rows=fixed_rows, reference=REFERENCE, fee_rate=FEE_RATE,
    )
    print(f"\n  Rapport JSON : {save_report(report, 'coinbase', 'rotation_walk_forward')}")

    assert results, "No fold could be evaluated: download more history"


@pytest.mark.asyncio
async def test_rotation_btc_eth_sol_walk_forward():
    candles = {asset: load_period(asset, "1d", FIRST_YEAR, LAST_YEAR) for asset in MAJORS}
    candles = {asset: frame for asset, frame in candles.items() if not frame.empty}
    if len(candles) < 2:
        pytest.skip("No 1d candles, see the docstring")

    closes = close_matrix(candles)
    runs = {config.name: {BASKET: run_rotation(closes, config, FEE_RATE)} for config in MAJOR_CONFIGS}
    runs[ENSEMBLE_MAJORS] = {BASKET: BacktestRun(
        curve=pd.concat([runs[c.name][BASKET].curve for c in MAJOR_CONFIGS], axis=1).mean(axis=1),
        entry_dates=pd.DatetimeIndex(sorted(d for c in MAJOR_CONFIGS for d in runs[c.name][BASKET].entry_dates)),
    )}
    candidates = list(runs)
    runs[HOLD_BTC] = {BASKET: equal_weight_hold(closes, ["BTC-EUR"])}

    # Ici le buy & hold du panier EST le buy & hold BTC/ETH/SOL : la référence fixe est le BTC seul
    holds = {BASKET: equal_weight_hold(closes).curve}
    ready = {BASKET: closes.index[0] + pd.Timedelta(days=max(config.warmup for config in MAJOR_CONFIGS))}

    results = walk_forward(runs, holds, ready, yearly_folds(TEST_YEARS), reference=HOLD_BTC, candidates=candidates)
    print_walk_forward(results, HOLD_BTC, FEE_RATE)
    fixed_rows = fixed_config_results(runs, results)
    print_fixed_configs(fixed_rows, results)

    report = walk_forward_report(
        title="Rotation BTC / ETH / SOL (momentum) — walk-forward",
        description=(
            f"Chaque semaine ou chaque mois, garder la ou les 2 cryptos parmi BTC, ETH, SOL qui ont le plus monté "
            f"sur 30 à 180 jours, avec ou sans filtre de marché baissier. Config choisie chaque année sur les 2 années "
            f"précédentes parmi {len(MAJOR_CONFIGS)} configs et leur ensemble. Buy & hold : BTC/ETH/SOL à parts égales, "
            f"remis à parts égales chaque année. Biais : BTC, ETH et SOL sont choisis en sachant qu'ils ont survécu."
        ),
        results=results, fixed_rows=fixed_rows, reference=HOLD_BTC, fee_rate=FEE_RATE,
    )
    print(f"\n  Rapport JSON : {save_report(report, 'coinbase', 'rotation_btc_eth_sol_walk_forward')}")

    assert results, "No fold could be evaluated: download more history"
