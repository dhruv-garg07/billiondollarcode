"""Trade indexing utilities.
Pure functions: build_trades_index and trades_in_window.
"""
from typing import Dict, Any
import pandas as pd
import numpy as np


def build_trades_index(trades_df: pd.DataFrame, tick: float) -> pd.DataFrame:
    # Pure transformation: return trades_df with price_rounded column
    t = trades_df.copy()
    t["price"] = pd.to_numeric(t["price"]) 
    # round to nearest tick
    t["price_r"] = (np.round(t["price"].astype(float) / float(tick)) * float(tick)).astype(float)
    return t


def trades_in_window(trades_index_df: pd.DataFrame, t0: float, t1: float) -> Dict[float, float]:
    """Return mapping price -> aggregated qty for trades with t0 < ts_exch <= t1.
    pure function: does not change inputs.
    """
    if trades_index_df.empty:
        return {}
    sel = trades_index_df[(trades_index_df["ts_exch"] > t0) & (trades_index_df["ts_exch"] <= t1)]
    if sel.empty:
        return {}
    agg = sel.groupby("price_r")["qty"].sum()
    return {float(p): float(q) for p, q in agg.items()}
