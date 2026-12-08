"""Bougies vues en live : timestamps et séparation de la bougie encore en formation, partagés par les stratégies."""
from datetime import datetime
from typing import Optional, Tuple

import pandas as pd


def to_ms(timestamp) -> Optional[int]:
    """Timestamp d'une bougie en ms : int en backtest (CSV), pandas.Timestamp (UTC) en live."""
    if timestamp is None:
        return None
    if isinstance(timestamp, (pd.Timestamp, datetime)):
        return pd.Timestamp(timestamp).value // 1_000_000
    return int(timestamp)


def split_forming_candle(history_df: pd.DataFrame, timeframe: str, now_ms: int) -> Tuple[pd.DataFrame, Optional[pd.Series]]:
    """
    Sépare la bougie en cours de formation des bougies closes.
    En live, l'exchange renvoie aussi la bougie en cours : ses indicateurs changent jusqu'à sa clôture, un signal
    peut y apparaître puis disparaître. Les signaux ne sont calculés que sur les bougies closes.
    En backtest, toutes les bougies sont closes.
    """
    if history_df.empty or "timestamp" not in history_df.columns:
        return history_df, None
    candle_end_ms = to_ms(history_df["timestamp"].iloc[-1]) + pd.Timedelta(timeframe) // pd.Timedelta(milliseconds=1)
    if candle_end_ms > now_ms:
        return history_df.iloc[:-1].reset_index(drop=True), history_df.iloc[-1]
    return history_df, None
