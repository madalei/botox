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

Contrairement à MovingAverageCrossoverStrategy (tout ou rien), ce modèle détient des fractions de position :
il n'est pas encore branché sur les bots, seulement évalué ici.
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


def target_exposure(close: pd.Series, config: VolTrendConfig) -> pd.Series:
    signal = trend_signal(close, config)
    if not config.target_vol:
        return signal
    volatility = np.log(close).diff().rolling(config.vol_window).std() * np.sqrt(DAYS_PER_YEAR)
    scale = (config.target_vol / volatility).clip(upper=1.0).fillna(0.0)
    return signal * scale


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
