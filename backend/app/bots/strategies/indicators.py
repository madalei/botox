"""
Indicateurs de tendance et de volatilité sur des clôtures (pandas), partagés par TrendVolatilityStrategy (live)
et par les modèles de recherche des backtests (tests/backtests/vol_trend.py) : le bot calcule exactement
ce que les backtests ont validé.
"""
import numpy as np
import pandas as pd

DAYS_PER_YEAR = 365
SIGNALS = ("sma", "mom", "donchian")


def trend_signal(close: pd.Series, signal: str, n: int, m: int = 0) -> pd.Series:
    """
    Signal de tendance 0 / 1 à chaque clôture, calculé avec les clôtures jusqu'à elle incluse :
    - "sma"      : clôture au-dessus de sa moyenne mobile sur n bougies
    - "mom"      : clôture au-dessus de celle d'il y a n bougies (momentum)
    - "donchian" : passe à 1 quand la clôture dépasse le plus haut des n clôtures précédentes,
                   repasse à 0 quand elle passe sous le plus bas des m clôtures précédentes
    """
    if signal == "sma":
        result = close > close.rolling(n).mean()
    elif signal == "mom":
        result = close > close.shift(n)
    elif signal == "donchian":
        upper = close.shift(1).rolling(n).max()
        lower = close.shift(1).rolling(m).min()
        state, values = False, []
        for price, high, low in zip(close, upper, lower):
            if not state and not np.isnan(high) and price > high:
                state = True
            elif state and not np.isnan(low) and price < low:
                state = False
            values.append(state)
        result = pd.Series(values, index=close.index)
    else:
        raise ValueError(f"Unknown signal: {signal}")
    return result.astype(float)


def volatility_scale(close: pd.Series, target_vol: float, vol_window: int, periods_per_year: int = DAYS_PER_YEAR) -> pd.Series:
    """
    Part du capital à investir : min(1, vol_cible / volatilité réalisée annualisée sur vol_window bougies).
    1 sans vol_cible (target_vol = 0) ; 0 tant que la volatilité n'est pas calculable.
    """
    if not target_vol:
        return pd.Series(1.0, index=close.index)
    volatility = np.log(close).diff().rolling(vol_window).std() * np.sqrt(periods_per_year)
    return (target_vol / volatility).clip(upper=1.0).fillna(0.0)
