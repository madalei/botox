"""
Validation hors échantillon (walk-forward), exchange-agnostic.

Principe : pour chaque période de test (ex. l'année 2023), la config est choisie uniquement sur les années
précédentes (ex. 2021-2022), puis on mesure son résultat sur la période de test, qu'elle n'a jamais vue.
Les périodes de test mises bout à bout donnent une performance « hors échantillon » : celle qu'on aurait eue
en choisissant ses paramètres au fur et à mesure, sans connaître l'avenir.

Les courbes de capital sont calculées une seule fois par config et par actif sur toute la période (la position
ouverte à la date de début d'une fenêtre est donc conservée, comme en live), puis découpées par fenêtre.
Portefeuille : capital réparti à parts égales entre les actifs au début de chaque fenêtre, sans rééquilibrage
pendant la fenêtre. Les frais d'un changement de config entre deux fenêtres ne sont pas comptés.
"""
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from tests.backtests.engine import Trade

PERIODS_PER_YEAR = {"1d": 365, "6h": 365 * 4, "1h": 365 * 24}
MIN_DRAWDOWN_PCT = 5.0  # plancher du dénominateur du score : évite qu'une config qui ne trade pas gagne
MIN_TRAIN = pd.Timedelta(days=365)  # entraînement minimum, après le préchauffage, pour qu'un actif entre dans une fenêtre


# --- Courbes de capital et métriques ---------------------------------------------------------------

def equity_curve(candles: pd.DataFrame, trades: list[Trade], fee_rate: float) -> pd.Series:
    """
    Capital (1.0 au départ) à la clôture de chaque bougie, tout le capital investi à chaque trade,
    frais payés à l'achat et à la vente. Indexé par date.
    """
    close = candles["close"].to_numpy(float)
    equity = np.ones(len(candles))
    cash, last = 1.0, 0
    for trade in trades:
        equity[last:trade.entry_index] = cash
        units = cash * (1 - fee_rate) / trade.entry_price
        equity[trade.entry_index:trade.exit_index] = units * close[trade.entry_index:trade.exit_index]
        cash = units * trade.exit_price * (1 - fee_rate)
        equity[trade.exit_index] = cash
        last = trade.exit_index + 1
    equity[last:] = cash
    return pd.Series(equity, index=candle_dates(candles))


def buy_and_hold_curve(candles: pd.DataFrame) -> pd.Series:
    close = candles["close"].to_numpy(float)
    return pd.Series(close / close[0], index=candle_dates(candles))


def candle_dates(candles: pd.DataFrame) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.to_datetime(candles["timestamp"], unit="ms"))


def total_return_pct(curve: pd.Series) -> float:
    return (curve.iloc[-1] / curve.iloc[0] - 1) * 100


def max_drawdown_pct(curve: pd.Series) -> float:
    """Plus forte baisse depuis un sommet, en % (négatif)."""
    values = curve.to_numpy(float)
    return float(((values / np.maximum.accumulate(values)) - 1).min() * 100)


def annualized_return_pct(curve: pd.Series) -> float:
    years = (curve.index[-1] - curve.index[0]).days / 365.25
    if years <= 0:
        return 0.0
    return ((curve.iloc[-1] / curve.iloc[0]) ** (1 / years) - 1) * 100


def calmar_score(curve: pd.Series) -> float:
    """Rendement annualisé / pire baisse : récompense le rendement, pénalise les grosses baisses."""
    return annualized_return_pct(curve) / max(abs(max_drawdown_pct(curve)), MIN_DRAWDOWN_PCT)


# --- Fenêtres ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Fold:
    train_start: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp  # exclu

    @property
    def label(self) -> str:
        return f"{self.test_start:%Y-%m} → {self.test_end - pd.Timedelta(days=1):%Y-%m}"


def yearly_folds(test_years: list[int], train_years: int = 2) -> list[Fold]:
    """Une fenêtre de test par année, entraînée sur les train_years années précédentes."""
    return [
        Fold(
            train_start=pd.Timestamp(year - train_years, 1, 1),
            test_start=pd.Timestamp(year, 1, 1),
            test_end=pd.Timestamp(year + 1, 1, 1),
        )
        for year in test_years
    ]


def window(curve: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """
    Partie de la courbe entre start (inclus) et end (exclu), ramenée à 1.0 à la clôture précédant start,
    ce point de départ étant inclus : le rendement du premier jour de la fenêtre est compté.
    """
    before = curve[curve.index < start]
    inside = curve[(curve.index >= start) & (curve.index < end)]
    if inside.empty:
        return inside
    if before.empty:
        return inside / inside.iloc[0]
    return pd.concat([before.iloc[-1:], inside]) / before.iloc[-1]


def portfolio_window(curves: dict[str, pd.Series], assets: list[str], start, end) -> pd.Series:
    """Parts égales entre les actifs au début de la fenêtre, sans rééquilibrage : moyenne des courbes."""
    frame = pd.concat({asset: window(curves[asset], start, end) for asset in assets}, axis=1).ffill().bfill()
    return frame.mean(axis=1)


def chain(segments: list[pd.Series]) -> pd.Series:
    """
    Met bout à bout des courbes ramenées à 1.0 : chaque segment repart du capital final du précédent.
    Le point de départ d'un segment est la date de fin du précédent : il n'est gardé que pour le premier.
    """
    capital, parts = 1.0, []
    for segment in segments:
        if segment.empty:
            continue
        parts.append(segment * capital if not parts else segment.iloc[1:] * capital)
        capital *= segment.iloc[-1]
    return pd.concat(parts)


# --- Walk-forward --------------------------------------------------------------------------------------

@dataclass
class BacktestRun:
    """Résultat d'une config sur un actif, sur toute la période."""
    curve: pd.Series
    entry_dates: pd.DatetimeIndex


@dataclass
class FoldResult:
    fold: Fold
    assets: list[str]
    chosen: str
    train_score: float
    test_curve: pd.Series
    reference_curve: pd.Series
    hold_curve: pd.Series
    trades: int
    best_in_test: str  # pour information seulement : la meilleure config a posteriori
    per_asset_test_pct: dict[str, float] = field(default_factory=dict)
    per_asset_hold_pct: dict[str, float] = field(default_factory=dict)


def walk_forward(
    runs: dict[str, dict[str, BacktestRun]],
    holds: dict[str, pd.Series],
    ready: dict[str, pd.Timestamp],
    folds: list[Fold],
    reference: str,
    score: Callable[[pd.Series], float] = calmar_score,
) -> list[FoldResult]:
    """
    runs[config][asset] : résultat de chaque config sur chaque actif, sur toute la période.
    holds[asset]        : courbe du buy & hold.
    ready[asset]        : première date où toutes les moyennes mobiles sont calculables (fin du préchauffage).
    reference           : config fixe comparée à la sélection (ex. la config par défaut de POST /bots).
    Un actif n'entre dans une fenêtre que s'il a au moins MIN_TRAIN d'entraînement après son préchauffage ;
    l'entraînement commence quand le préchauffage de tous les actifs de la fenêtre est fini.
    """
    results = []
    for fold in folds:
        assets = [
            asset for asset in holds
            if ready[asset] <= fold.test_start - MIN_TRAIN and holds[asset].index[-1] >= fold.test_start
        ]
        if not assets:
            continue
        train_start = max([fold.train_start] + [ready[asset] for asset in assets])

        def curve_of(config: str, start, end) -> pd.Series:
            return portfolio_window({a: runs[config][a].curve for a in assets}, assets, start, end)

        train_scores = {config: score(curve_of(config, train_start, fold.test_start)) for config in runs}
        chosen = max(train_scores, key=train_scores.get)
        test_curve = curve_of(chosen, fold.test_start, fold.test_end)
        test_returns = {config: total_return_pct(curve_of(config, fold.test_start, fold.test_end)) for config in runs}

        results.append(FoldResult(
            fold=fold,
            assets=assets,
            chosen=chosen,
            train_score=train_scores[chosen],
            test_curve=test_curve,
            reference_curve=curve_of(reference, fold.test_start, fold.test_end),
            hold_curve=portfolio_window(holds, assets, fold.test_start, fold.test_end),
            trades=sum(
                int(((d >= fold.test_start) & (d < fold.test_end)).sum())
                for d in (runs[chosen][a].entry_dates for a in assets)
            ),
            best_in_test=max(test_returns, key=test_returns.get),
            per_asset_test_pct={
                a: total_return_pct(window(runs[chosen][a].curve, fold.test_start, fold.test_end)) for a in assets
            },
            per_asset_hold_pct={a: total_return_pct(window(holds[a], fold.test_start, fold.test_end)) for a in assets},
        ))
    return results


def print_walk_forward(results: list[FoldResult], reference: str, fee_rate: float):
    """Une ligne par fenêtre de test, puis le résultat hors échantillon de bout en bout."""
    if not results:
        print("No fold: not enough data")
        return
    print(f"\n{'=' * 118}")
    print(f"  Walk-forward — config choisie sur les 2 années précédentes (score : rendement annualisé / pire baisse),")
    print(f"  testée sur l'année suivante. Frais {fee_rate * 100:.2f}% par côté. Parts égales entre les actifs.")
    print(f"  Référence fixe : {reference}")
    print(f"{'=' * 118}")
    print(f"  {'Test':<17} {'Actifs':<24} {'Config choisie':<30} {'Choisie':>9} {'Référence':>10} {'Buy&hold':>9} {'Trades':>6}  Meilleure a posteriori")
    for r in results:
        print(
            f"  {r.fold.label:<17} {','.join(r.assets):<24} {r.chosen:<30} "
            f"{total_return_pct(r.test_curve):>+8.1f}% {total_return_pct(r.reference_curve):>+9.1f}% "
            f"{total_return_pct(r.hold_curve):>+8.1f}% {r.trades:>6}  {r.best_in_test}"
        )

    print(f"\n  Hors échantillon de bout en bout ({results[0].fold.test_start:%Y-%m} → {results[-1].test_curve.index[-1]:%Y-%m}) :")
    print(f"  {'':<30} {'Total':>9} {'Par an':>8} {'Pire baisse':>12}")
    for label, curve in (
        ("Sélection walk-forward", chain([r.test_curve for r in results])),
        (f"Référence fixe", chain([r.reference_curve for r in results])),
        ("Buy & hold", chain([r.hold_curve for r in results])),
    ):
        print(f"  {label:<30} {total_return_pct(curve):>+8.1f}% {annualized_return_pct(curve):>+7.1f}% {max_drawdown_pct(curve):>+11.1f}%")
    print(f"  Trades hors échantillon (config choisie) : {sum(r.trades for r in results)}")

    print(f"\n  Par actif, fenêtres où il est présent (config choisie / buy & hold) :")
    for asset in sorted({a for r in results for a in r.assets}):
        chosen = hold = 1.0
        for r in results:
            if asset in r.per_asset_test_pct:
                chosen *= 1 + r.per_asset_test_pct[asset] / 100
                hold *= 1 + r.per_asset_hold_pct[asset] / 100
        first = next(r.fold.test_start for r in results if asset in r.assets)
        print(f"  {asset:<10} depuis {first:%Y}  {(chosen - 1) * 100:>+8.1f}% / {(hold - 1) * 100:>+8.1f}%")
