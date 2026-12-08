"""
Modèle de recherche : suivi de tendance avec mise ajustée à la volatilité (exchange-agnostic, bougies journalières).

Chaque jour, à la clôture, pour chaque actif :
1. Signal de tendance 0 / 1, calculé avec les clôtures jusqu'à ce jour inclus :
   - "sma"      : clôture au-dessus de sa moyenne mobile sur n jours
   - "mom"      : clôture au-dessus de celle d'il y a n jours (momentum)
   - "donchian" : achat quand la clôture dépasse le plus haut des n jours précédents,
                  vente quand elle passe sous le plus bas des m jours précédents
2. Exposition visée = signal × min(1, vol_cible / volatilité réalisée sur vol_window jours), annualisée.
   Sans vol_cible : 0 ou 100 % du capital de l'actif.
3. L'exposition n'est réajustée que si elle s'écarte de plus de `threshold` de l'actuelle (sortie complète
   et entrée toujours exécutées), pour ne pas payer des frais à chaque petite variation.

L'exposition décidée à la clôture du jour t s'applique au rendement du jour t+1 (le bot passe l'ordre à la clôture).
Frais : fee_rate × variation d'exposition, à chaque réajustement.

Contrairement à MovingAverageCrossoverStrategy (une position à la fois, taille fixée à l'achat, revente complète),
ce modèle ajuste la position en continu : il n'est pas branché sur les bots, seulement évalué ici.
run_entry_sized() en est la version exécutable par le bot : taille calculée une seule fois, à l'achat.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from tests.backtests.validation import BacktestRun, candle_dates

DAYS_PER_YEAR = 365


@dataclass(frozen=True)
class VolTrendConfig:
    signal: str          # "sma", "mom" ou "donchian"
    n: int               # fenêtre du signal (jours)
    m: int = 0           # donchian : fenêtre de sortie (jours)
    target_vol: float = 0.0  # volatilité annualisée visée, ex. 0.5 = 50 % ; 0 = pas d'ajustement (tout ou rien)
    vol_window: int = 30
    threshold: float = 0.10

    @property
    def name(self) -> str:
        signal = f"donchian {self.n}/{self.m}" if self.signal == "donchian" else f"{self.signal} {self.n}"
        sizing = f"vol {self.target_vol:.0%}" if self.target_vol else "tout ou rien"
        return f"{signal} · {sizing}"

    @property
    def warmup(self) -> int:
        return max(self.n, self.m, self.vol_window if self.target_vol else 0) + 1


def trend_signal(close: pd.Series, config: VolTrendConfig) -> pd.Series:
    if config.signal == "sma":
        signal = close > close.rolling(config.n).mean()
    elif config.signal == "mom":
        signal = close > close.shift(config.n)
    elif config.signal == "donchian":
        upper = close.shift(1).rolling(config.n).max()
        lower = close.shift(1).rolling(config.m).min()
        state, values = False, []
        for price, high, low in zip(close, upper, lower):
            if not state and not np.isnan(high) and price > high:
                state = True
            elif state and not np.isnan(low) and price < low:
                state = False
            values.append(state)
        signal = pd.Series(values, index=close.index)
    else:
        raise ValueError(f"Unknown signal: {config.signal}")
    return signal.astype(float)


def volatility_scale(close: pd.Series, config: VolTrendConfig) -> pd.Series:
    """min(1, vol_cible / volatilité réalisée annualisée) ; 1 sans vol_cible ; 0 tant que la volatilité est inconnue."""
    if not config.target_vol:
        return pd.Series(1.0, index=close.index)
    volatility = np.log(close).diff().rolling(config.vol_window).std() * np.sqrt(DAYS_PER_YEAR)
    return (config.target_vol / volatility).clip(upper=1.0).fillna(0.0)


def target_exposure(close: pd.Series, config: VolTrendConfig) -> pd.Series:
    return trend_signal(close, config) * volatility_scale(close, config)


def apply_threshold(target: pd.Series, threshold: float) -> pd.Series:
    """Exposition réellement détenue : ne bouge que pour un écart > threshold, une entrée ou une sortie complète."""
    held, current = [], 0.0
    for value in target.to_numpy(float):
        if value == 0.0 or current == 0.0 or abs(value - current) > threshold:
            current = value
        held.append(current)
    return pd.Series(held, index=target.index)


def run_vol_trend(candles: pd.DataFrame, config: VolTrendConfig, fee_rate: float) -> BacktestRun:
    close = pd.Series(candles["close"].to_numpy(float), index=candle_dates(candles))
    exposure = apply_threshold(target_exposure(close, config), config.threshold)
    daily_return = exposure.shift(1).fillna(0.0) * close.pct_change().fillna(0.0)
    fees = fee_rate * exposure.diff().abs().fillna(exposure.iloc[0])
    curve = (1 + daily_return - fees).cumprod()
    entries = exposure.index[(exposure > 0) & (exposure.shift(1).fillna(0.0) == 0)]
    return BacktestRun(curve=curve, entry_dates=pd.DatetimeIndex(entries))


def run_entry_sized(candles: pd.DataFrame, config: VolTrendConfig, fee_rate: float) -> BacktestRun:
    """
    Version exécutable par le bot actuel (une position à la fois, taille fixée à l'achat, revente complète) :
    achat à la clôture quand le signal de tendance passe à 1, pour capital × échelle de volatilité du jour
    (100 % sans vol_cible) ; revente de toute la quantité quand le signal repasse à 0. Entre les deux, la
    quantité ne change pas (l'exposition dérive avec le prix), le reste du capital attend en cash.
    Frais à l'achat et à la vente.
    """
    close = pd.Series(candles["close"].to_numpy(float), index=candle_dates(candles))
    signal = trend_signal(close, config).to_numpy(float)
    scale = volatility_scale(close, config).to_numpy(float)
    prices = close.to_numpy(float)
    cash, units, curve, entries = 1.0, 0.0, [], []
    for i, price in enumerate(prices):
        if units == 0.0 and signal[i] == 1.0 and scale[i] > 0.0:
            spend = cash * scale[i]
            units = spend * (1 - fee_rate) / price
            cash -= spend
            entries.append(close.index[i])
        elif units > 0.0 and signal[i] == 0.0:
            cash += units * price * (1 - fee_rate)
            units = 0.0
        curve.append(cash + units * price)
    return BacktestRun(curve=pd.Series(curve, index=close.index), entry_dates=pd.DatetimeIndex(entries))
