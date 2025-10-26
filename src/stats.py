"""Simple pure stats builders for fills.
"""
import pandas as pd


def build_per_fill_stats(events_df: pd.DataFrame) -> pd.DataFrame:
    if events_df is None or events_df.empty:
        return pd.DataFrame(columns=["lane_id", "price", "qty", "ts", "event"])
    fills = events_df[events_df["event"] == "filled"]
    if fills.empty:
        return pd.DataFrame(columns=["lane_id", "price", "qty", "ts", "event"])
    # minimal stats
    out = fills[["lane_id", "price", "qty", "ts"]].copy()
    out = out.rename(columns={"ts": "filled_ts"})
    return out


def build_cumulative_stats(per_fill_df: pd.DataFrame) -> pd.DataFrame:
    if per_fill_df is None or per_fill_df.empty:
        return pd.DataFrame({"total_fills": [0], "total_qty": [0.0]})
    total_fills = len(per_fill_df)
    total_qty = per_fill_df["qty"].astype(float).sum()
    return pd.DataFrame({"total_fills": [total_fills], "total_qty": [total_qty]})
