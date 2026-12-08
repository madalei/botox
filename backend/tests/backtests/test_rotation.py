import numpy as np
import pandas as pd
import pytest

from tests.backtests.rotation import (
    RotationConfig,
    close_matrix,
    equal_weight_hold,
    rebalance_dates,
    run_rotation,
    simulate,
    target_weights,
)

DAY_MS = 86_400_000
START_MS = 1_577_836_800_000  # 2020-01-01


def frame(closes: list[float], first_day: int = 0) -> pd.DataFrame:
    timestamps = [START_MS + (first_day + i) * DAY_MS for i in range(len(closes))]
    return pd.DataFrame({"timestamp": timestamps, "close": closes})


def matrix(columns: dict[str, list[float]]) -> pd.DataFrame:
    index = pd.date_range("2020-01-01", periods=len(next(iter(columns.values()))), freq="D")
    return pd.DataFrame(columns, index=index, dtype=float)


def test_close_matrix_is_nan_before_listing_and_filled_after():
    candles = {"BTC-EUR": frame([1, 2, 3, 4]), "NEW-EUR": frame([10, 11], first_day=2)}
    # Jour sans trade : bougie manquante
    candles["BTC-EUR"] = candles["BTC-EUR"].drop(index=2)
    closes = close_matrix(candles)
    assert np.isnan(closes["NEW-EUR"].iloc[0]) and np.isnan(closes["NEW-EUR"].iloc[1])
    assert closes["NEW-EUR"].iloc[2] == 10
    assert closes["BTC-EUR"].tolist() == [1, 2, 2, 4]


def test_target_weights_keeps_the_top_k_risers_in_equal_shares():
    closes = matrix({"BTC-EUR": [100, 110], "A": [100, 150], "B": [100, 90], "C": [100, 120]})
    weights = target_weights(closes, closes.index[1], RotationConfig(lookback=1, top_k=2))
    assert weights.to_dict() == {"BTC-EUR": 0.0, "A": 0.5, "B": 0.0, "C": 0.5}


def test_target_weights_ignores_assets_without_enough_history():
    closes = matrix({"BTC-EUR": [100, 101, 102], "NEW": [np.nan, 100, 300]})
    weights = target_weights(closes, closes.index[2], RotationConfig(lookback=2, top_k=1))
    assert weights["BTC-EUR"] == 1.0 and weights["NEW"] == 0.0


def test_btc_filter_goes_to_cash_below_the_moving_average():
    closes = matrix({"BTC-EUR": [100, 100, 100, 50], "A": [100, 100, 100, 200]})
    config = RotationConfig(lookback=1, top_k=1, filter="btc", filter_n=3)
    assert target_weights(closes, closes.index[3], config).sum() == 0.0
    assert target_weights(closes, closes.index[2], config).sum() == 1.0


def test_abs_filter_keeps_cash_for_falling_assets():
    closes = matrix({"BTC-EUR": [100, 120], "A": [100, 80]})
    weights = target_weights(closes, closes.index[1], RotationConfig(lookback=1, top_k=2, filter="abs"))
    assert weights.to_dict() == {"BTC-EUR": 0.5, "A": 0.0}


def test_simulate_applies_weights_from_the_next_day_and_pays_fees_on_turnover():
    closes = matrix({"A": [100, 100, 200, 200], "B": [100, 100, 100, 50]})
    decide = lambda date: pd.Series({"A": 1.0, "B": 0.0}) if date == closes.index[1] else pd.Series({"A": 0.0, "B": 1.0})
    run = simulate(closes, decide, closes.index[1:3], fee_rate=0.01)
    # Jour 1 : achat de A (frais 1 %) ; jour 2 : A double ; à la clôture, vente de A et achat de B (2 × 1 %) ; jour 3 : B -50 %
    assert run.curve.iloc[0] == 1.0
    assert run.curve.iloc[1] == pytest.approx(0.99)
    assert run.curve.iloc[2] == pytest.approx(0.99 * 2 * 0.98)
    assert run.curve.iloc[3] == pytest.approx(0.99 * 2 * 0.98 * 0.5)
    assert len(run.entry_dates) == 2


def test_weights_drift_between_rebalances():
    closes = matrix({"A": [100, 100, 200], "B": [100, 100, 100]})
    run = simulate(closes, lambda date: pd.Series({"A": 0.5, "B": 0.5}), closes.index[:1], fee_rate=0.0)
    assert run.curve.iloc[-1] == pytest.approx(1.5)


def test_rebalance_dates_are_the_last_day_of_each_period():
    index = pd.date_range("2020-01-01", "2020-03-15", freq="D")
    assert list(rebalance_dates(index, "M")) == [pd.Timestamp("2020-01-31"), pd.Timestamp("2020-02-29"), index[-1]]
    assert all(date.dayofweek == 6 for date in rebalance_dates(index, "W")[:-1])


def test_equal_weight_hold_resets_to_equal_shares_each_year():
    index = pd.date_range("2020-12-29", "2021-01-02", freq="D")
    closes = pd.DataFrame({"A": [1, 1, 1, 2, 2], "B": [1, 1, 1, 1, 1]}, index=index, dtype=float)
    # Rien avant le 31 décembre (premier rééquilibrage), puis 50/50 : A double le 1er janvier → +50 %
    run = equal_weight_hold(closes, min_history=0)
    assert run.curve.iloc[2] == 1.0 and run.curve.iloc[3] == pytest.approx(1.5)


def test_run_rotation_follows_the_strongest_asset():
    days = 120
    closes = matrix({"BTC-EUR": list(np.linspace(100, 110, days)), "A": list(np.linspace(100, 300, days))})
    run = run_rotation(closes, RotationConfig(lookback=30, top_k=1, rebalance="W"), fee_rate=0.0)
    # Premier dimanche avec 30 jours d'historique : 2 février (index 32), A acheté et gardé jusqu'au bout
    first = rebalance_dates(closes.index, "W")[rebalance_dates(closes.index, "W") >= closes.index[30]][0]
    assert first == pd.Timestamp("2020-02-02")
    assert run.curve.iloc[-1] == pytest.approx(closes["A"].iloc[-1] / closes.loc[first, "A"])
