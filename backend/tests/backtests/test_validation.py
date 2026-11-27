"""Tests rapides de l'outil de validation walk-forward (tests/backtests/validation.py), sur des données fabriquées."""
import pandas as pd
import pytest

from tests.backtests.engine import Trade
from tests.backtests.validation import (
    BacktestRun,
    Fold,
    chain,
    equity_curve,
    max_drawdown_pct,
    portfolio_window,
    total_return_pct,
    walk_forward,
    window,
)


def daily(values, start="2020-01-01") -> pd.Series:
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="D"), dtype=float)


def candles(closes) -> pd.DataFrame:
    dates = pd.date_range("2020-01-01", periods=len(closes), freq="D")
    return pd.DataFrame({"timestamp": dates.astype("int64") // 1_000_000, "close": closes})


def test_equity_curve_follows_price_while_invested_and_pays_fees_on_both_sides():
    # Achat à 100 (bougie 1), vente à 120 (bougie 3), 1 % de frais par côté
    curve = equity_curve(candles([100, 100, 110, 120, 130]), [Trade(1, 100, 3, 120)], fee_rate=0.01)

    assert curve.iloc[0] == 1.0
    assert curve.iloc[2] == pytest.approx(0.99 * 110 / 100)  # investi : suit le prix
    assert curve.iloc[3] == pytest.approx(0.99 * 1.2 * 0.99)  # vendu, frais payés deux fois
    assert curve.iloc[4] == curve.iloc[3]  # en cash : ne bouge plus


def test_max_drawdown_is_the_largest_drop_from_a_peak():
    assert max_drawdown_pct(daily([1.0, 2.0, 1.0, 1.5, 0.5, 3.0])) == pytest.approx(-75.0)


def test_window_counts_the_first_day_return():
    curve = daily([1.0, 2.0, 3.0, 6.0])  # 2020-01-01 → 2020-01-04

    part = window(curve, pd.Timestamp("2020-01-03"), pd.Timestamp("2020-01-05"))

    assert list(part) == [1.0, 1.5, 3.0]  # repart de la clôture du 01-02 (2.0)
    assert total_return_pct(part) == pytest.approx(200.0)


def test_chain_compounds_segments():
    first = daily([1.0, 1.5, 2.0])
    second = daily([1.0, 0.5], start="2020-01-03")  # repart de la fin du premier

    chained = chain([first, second])

    assert chained.iloc[-1] == pytest.approx(1.0)  # ×2 puis ÷2
    assert len(chained) == 4


def test_portfolio_window_splits_capital_equally():
    curves = {"A": daily([1.0, 2.0]), "B": daily([1.0, 1.0])}

    portfolio = portfolio_window(curves, ["A", "B"], pd.Timestamp("2020-01-01"), pd.Timestamp("2020-01-03"))

    assert portfolio.iloc[-1] == pytest.approx(1.5)


def test_walk_forward_picks_config_on_train_only_and_reports_its_test_result():
    # "good_then_bad" brille sur l'entraînement (2020) puis s'effondre sur le test (2021) : c'est quand même
    # elle qui doit être choisie, sans regarder 2021, et son mauvais résultat doit apparaître
    train_days, test_days = 366, 365
    good_then_bad = daily([1.0 + i / train_days for i in range(train_days)] + [2.0 - i / test_days for i in range(test_days)])
    flat = daily([1.0] * (train_days + test_days))
    runs = {
        "good_then_bad": {"A": BacktestRun(good_then_bad, pd.DatetimeIndex([]))},
        "flat": {"A": BacktestRun(flat, pd.DatetimeIndex([]))},
    }
    fold = Fold(pd.Timestamp("2020-01-01"), pd.Timestamp("2021-01-01"), pd.Timestamp("2022-01-01"))

    [result] = walk_forward(runs, {"A": flat}, {"A": pd.Timestamp("2020-01-01")}, [fold], reference="flat")

    assert result.chosen == "good_then_bad"
    assert total_return_pct(result.test_curve) < -40
    assert result.best_in_test == "flat"


def test_walk_forward_skips_assets_still_warming_up():
    # B finit son préchauffage en juin 2020 : moins d'un an d'entraînement avant le test 2021
    flat = daily([1.0] * 800)
    runs = {"cfg": {"A": BacktestRun(flat, pd.DatetimeIndex([])), "B": BacktestRun(flat, pd.DatetimeIndex([]))}}
    ready = {"A": pd.Timestamp("2019-06-01"), "B": pd.Timestamp("2020-06-01")}
    fold = Fold(pd.Timestamp("2020-01-01"), pd.Timestamp("2021-01-01"), pd.Timestamp("2022-01-01"))

    [result] = walk_forward(runs, {"A": flat, "B": flat}, ready, [fold], reference="cfg")

    assert result.assets == ["A"]
