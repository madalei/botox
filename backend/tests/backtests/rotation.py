"""
Modèle de recherche : rotation entre cryptos selon leur hausse récente (momentum « cross-sectional »),
exchange-agnostic, bougies journalières.

À chaque date de rééquilibrage (fin de semaine ou de mois), à la clôture :
1. Univers : les cryptos qui ont au moins `lookback` jours d'historique à cette date (une crypto cotée plus
   tard entre dans l'univers quand elle a assez d'historique : aucune information future n'est utilisée).
2. Classement par hausse sur les `lookback` derniers jours ; on garde les `top_k` premières, à parts égales.
3. Filtre (optionnel) :
   - "btc" : tout en cash si le BTC est sous sa moyenne mobile sur `filter_n` jours (marché baissier)
   - "abs" : une crypto retenue dont la hausse est négative est remplacée par du cash (sa part reste en cash)
Entre deux rééquilibrages, les parts dérivent avec les prix (pas de trade). Les poids décidés à la clôture
s'appliquent au rendement du lendemain. Frais : fee_rate × montant échangé (achats + ventes), à chaque
rééquilibrage.

Biais à garder en tête : l'univers ne contient que les cryptos encore cotées en EUR sur Coinbase aujourd'hui
(celles qui ont été retirées manquent), ce qui avantage un peu la stratégie ET le buy & hold du panier.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from tests.backtests.validation import BacktestRun, candle_dates

BTC = "BTC-EUR"


@dataclass(frozen=True)
class RotationConfig:
    lookback: int       # jours pour mesurer la hausse
    top_k: int          # nombre de cryptos détenues
    rebalance: str = "W"  # "W" : chaque semaine, "M" : chaque mois
    filter: str = "none"  # "none", "btc" ou "abs"
    filter_n: int = 100   # filtre "btc" : moyenne mobile du BTC (jours)

    @property
    def name(self) -> str:
        period = {"W": "hebdo", "M": "mensuel"}[self.rebalance]
        filters = {"none": "", "btc": f" · filtre BTC>MM{self.filter_n}", "abs": " · filtre hausse>0"}
        return f"top {self.top_k} sur {self.lookback} j · {period}{filters[self.filter]}"

    @property
    def warmup(self) -> int:
        return max(self.lookback, self.filter_n if self.filter == "btc" else 0) + 1


def close_matrix(candles: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Clôtures journalières, une colonne par crypto, NaN avant sa cotation ; jours sans trade : dernière clôture."""
    closes = pd.concat(
        {asset: pd.Series(frame["close"].to_numpy(float), index=candle_dates(frame)) for asset, frame in candles.items()},
        axis=1,
    ).sort_index()
    closes = closes.asfreq("D")
    # ffill seulement après la première cotation (avant : NaN, la crypto n'existe pas encore)
    return closes.ffill().where(closes.notna().cumsum() > 0)


def rebalance_dates(index: pd.DatetimeIndex, rebalance: str) -> pd.DatetimeIndex:
    """Dernier jour de chaque semaine (dimanche) ou de chaque mois présent dans l'index."""
    key = index.to_period("W" if rebalance == "W" else "M")
    return index[~key.duplicated(keep="last")]


def target_weights(closes: pd.DataFrame, date: pd.Timestamp, config: RotationConfig) -> pd.Series:
    """Poids visés à la clôture de `date` (somme ≤ 1, le reste en cash)."""
    position = closes.index.get_loc(date)
    weights = pd.Series(0.0, index=closes.columns)
    if position < config.lookback:
        return weights
    now, before = closes.iloc[position], closes.iloc[position - config.lookback]
    momentum = (now / before - 1).dropna()  # dropna : pas encore `lookback` jours d'historique
    if momentum.empty:
        return weights
    if config.filter == "btc":
        btc = closes[BTC].iloc[: position + 1].dropna()
        if len(btc) < config.filter_n or btc.iloc[-1] < btc.iloc[-config.filter_n:].mean():
            return weights
    chosen = momentum.nlargest(config.top_k)
    if config.filter == "abs":
        chosen = chosen[chosen > 0]
    weights[chosen.index] = 1.0 / config.top_k
    return weights


def simulate(closes: pd.DataFrame, decide, rebalance_on: pd.DatetimeIndex, fee_rate: float) -> BacktestRun:
    """
    Capital (1.0 au départ) jour par jour. decide(date) -> poids visés à la clôture de date, pour chaque date
    de rebalance_on. entry_dates : une date par crypto achetée alors qu'elle n'était pas détenue (trades).
    """
    returns = (closes / closes.shift(1) - 1).fillna(0.0).to_numpy(float)
    rebalance_on = set(rebalance_on)
    weights = np.zeros(closes.shape[1])  # part du capital dans chaque crypto, à la clôture
    capital, curve, entries = 1.0, [], []
    for i, date in enumerate(closes.index):
        if i > 0:
            # Rendement du jour avec les poids de la veille, puis dérive des poids
            grown = weights * (1 + returns[i])
            day_return = grown.sum() - weights.sum()
            capital *= 1 + day_return
            weights = grown / (1 + day_return)
        if date in rebalance_on:
            target = decide(date).to_numpy(float)
            turnover = np.abs(target - weights).sum()
            if turnover > 1e-9:
                capital *= 1 - fee_rate * turnover
                entries += [date] * int(((target > 0) & (weights <= 1e-9)).sum())
                weights = target
        curve.append(capital)
    return BacktestRun(curve=pd.Series(curve, index=closes.index), entry_dates=pd.DatetimeIndex(entries))


def run_rotation(closes: pd.DataFrame, config: RotationConfig, fee_rate: float) -> BacktestRun:
    return simulate(
        closes, lambda date: target_weights(closes, date, config), rebalance_dates(closes.index, config.rebalance), fee_rate
    )


def equal_weight_hold(closes: pd.DataFrame, assets: list[str] | None = None, min_history: int = 90) -> BacktestRun:
    """
    Buy & hold à parts égales, remis à parts égales chaque 1er janvier (comme le buy & hold des walk-forwards,
    remis à parts égales au début de chaque année de test) entre les cryptos cotées depuis min_history jours.
    Sans frais, comme les autres buy & hold.
    """
    columns = assets or list(closes.columns)

    def decide(date):
        position = closes.index.get_loc(date)
        history = closes[columns].iloc[max(position - min_history, 0)]
        listed = [a for a in columns if position >= min_history and not np.isnan(history[a])]
        weights = pd.Series(0.0, index=closes.columns)
        if listed:
            weights[listed] = 1.0 / len(listed)
        return weights

    # Rééquilibrage au 31 décembre à la clôture = parts égales pour le rendement du 1er janvier
    year_ends = closes.index[(closes.index.month == 12) & (closes.index.day == 31)]
    run = simulate(closes, decide, year_ends, fee_rate=0.0)
    return BacktestRun(curve=run.curve, entry_dates=pd.DatetimeIndex([]))
