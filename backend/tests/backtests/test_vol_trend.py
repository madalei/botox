"""Tests rapides du modèle tendance + volatilité (tests/backtests/vol_trend.py), sur des prix fabriqués."""
import pandas as pd
import pytest

from tests.backtests.vol_trend import (
    VolTrendConfig,
    apply_threshold,
    run_entry_sized,
    run_vol_trend,
    target_exposure,
    trend_signal,
    volatility_scale,
)


def prices(values) -> pd.Series:
    return pd.Series(values, index=pd.date_range("2020-01-01", periods=len(values), freq="D"), dtype=float)


def candles(values) -> pd.DataFrame:
    dates = pd.date_range("2020-01-01", periods=len(values), freq="D")
    return pd.DataFrame({"timestamp": dates.astype("int64") // 1_000_000, "close": values})


def test_sma_signal_is_on_above_the_moving_average():
    signal = trend_signal(prices([10, 10, 10, 13, 7]), VolTrendConfig("sma", 3))

    assert list(signal) == [0, 0, 0, 1, 0]  # MA 3 : 11 au jour 3 (13 au-dessus), 10 au jour 4 (7 en dessous)


def test_donchian_enters_above_previous_high_and_exits_below_previous_low():
    # Entrée au jour 2 : 12 dépasse le plus haut des 2 jours précédents (11).
    # Jour 4 : 11.5 reste au-dessus du plus bas des 3 jours précédents (11) ; jour 5 : 9 passe sous 11.5 -> sortie
    signal = trend_signal(prices([10, 11, 12, 13, 11.5, 9]), VolTrendConfig("donchian", 2, 3))

    assert list(signal) == [0, 0, 1, 1, 1, 0]


def test_threshold_ignores_small_changes_but_always_enters_and_exits():
    held = apply_threshold(prices([0.0, 0.5, 0.55, 0.8, 0.0]), threshold=0.1)

    assert list(held) == [0.0, 0.5, 0.5, 0.8, 0.0]


def test_exposure_applies_from_the_next_day_and_pays_fees_on_changes():
    # mom 1 : exposé quand la clôture dépasse celle de la veille
    # Jour 1 : 11 > 10 -> exposé à 100 % à la clôture du jour 1, gagne le rendement du jour 2 (+10 %)
    # Jour 2 : 12.1 > 11 -> reste exposé ; jour 3 : 12.1 = 12.1 -> sortie, frais à l'entrée et à la sortie
    run = run_vol_trend(candles([10, 11, 12.1, 12.1]), VolTrendConfig("mom", 1), fee_rate=0.01)

    curve = list(run.curve)
    assert curve[1] == pytest.approx(0.99)  # entrée : frais, mais pas encore de rendement (pas d'anticipation)
    assert curve[2] == pytest.approx(0.99 * 1.1)
    assert curve[3] == pytest.approx(0.99 * 1.1 * 0.99)  # sortie : frais
    assert list(run.entry_dates) == [pd.Timestamp("2020-01-02")]


def test_volatility_target_reduces_exposure_when_the_market_is_wild():
    # Prix qui alterne ±10 % chaque jour : volatilité annualisée ~190 %, bien au-dessus d'une cible de 50 %
    values = [100 * (1.1 if i % 2 else 1.0) for i in range(40)] + [120] * 5
    config = VolTrendConfig("mom", 1, target_vol=0.5, vol_window=10, threshold=0.0)

    exposure = target_exposure(prices(values), config)

    assert 0 < exposure.max() < 0.5


def test_entry_sized_buys_once_keeps_the_quantity_and_sells_everything():
    # SMA 2 : signal à 1 aux jours 2 à 4 (achat jour 2 à 12), 0 au jour 5 (vente à 10)
    run = run_entry_sized(candles([10, 10, 12, 15, 18, 10]), VolTrendConfig("sma", 2), fee_rate=0.01)
    units = 0.99 / 12
    assert run.curve.iloc[3] == pytest.approx(units * 15)  # quantité inchangée, pas de réajustement
    assert run.curve.iloc[-1] == pytest.approx(units * 10 * 0.99)
    assert list(run.entry_dates) == [pd.Timestamp("2020-01-03")]


def test_entry_sized_invests_only_the_volatility_share_and_keeps_the_rest_in_cash():
    # Prix agités (alternance +10 % / -10 %) puis bond à 200 : la position est prise avant le bond
    values = [100 * (1.1 if i % 2 else 1.0) for i in range(12)] + [200, 200]
    config = VolTrendConfig("sma", 3, target_vol=0.5, vol_window=10)
    close = prices(values)
    scale = volatility_scale(close, config)

    run = run_entry_sized(candles(values), config, fee_rate=0.0)

    entry = run.curve.index.get_loc(run.entry_dates[0])
    assert 0 < scale.iloc[entry] < 1
    # Seule la part « scale » profite de la hausse vers 200, le reste est resté en cash
    assert run.curve.iloc[-1] == pytest.approx(1 - scale.iloc[entry] + scale.iloc[entry] * 200 / values[entry])
