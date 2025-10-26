"""Data loader and simple schema validation for wide_book_clean and tas_min_48h.
"""
from typing import Tuple
import pandas as pd
import numpy as np

REQUIRED_BOOK_COLS = ["ts_exch", "L1-BidPrice", "L1-AskPrice"]
REQUIRED_TRADES_COLS = ["ts_exch", "price", "qty"]


def load_book(path: str) -> pd.DataFrame:
    """Load book CSV and normalize ts_exch to milliseconds since epoch (float).

    Accepts human-readable datetimes (e.g. "2025-09-15 07:02:00.044") or numeric timestamps.
    Returns DataFrame with `ts_exch` as float milliseconds and checks monotonic increasing.
    """
    df = pd.read_csv(path)
    validate_book_df(df)
    df = df.copy()
    # parse datetimes if needed, otherwise coerce numeric
    try:
        # try parsing as datetimes (works if strings like 'YYYY-MM-DD ...')
        dt = pd.to_datetime(df["ts_exch"])
        ms = (dt.astype('int64') // 1_000_000).astype(float)
        df["ts_exch"] = ms
    except Exception:
        # fall back to numeric coercion
        df["ts_exch"] = pd.to_numeric(df["ts_exch"])

    if not df["ts_exch"].is_monotonic_increasing:
        raise ValueError("book ts_exch must be monotonic increasing (in milliseconds)")
    return df


def load_trades(path: str) -> pd.DataFrame:
    """Load trades CSV and normalize ts_exch to milliseconds since epoch (float).

    Trades file may have human-readable datetimes or numeric timestamps.
    """
    df = pd.read_csv(path)
    validate_trades_df(df)
    df = df.copy()
    try:
        dt = pd.to_datetime(df["ts_exch"])
        ms = (dt.astype('int64') // 1_000_000).astype(float)
        df["ts_exch"] = ms
    except Exception:
        df["ts_exch"] = pd.to_numeric(df["ts_exch"])

    return df


def validate_book_df(df: pd.DataFrame) -> None:
    for c in REQUIRED_BOOK_COLS:
        if c not in df.columns:
            raise ValueError(f"missing book column: {c}")


def validate_trades_df(df: pd.DataFrame) -> None:
    for c in REQUIRED_TRADES_COLS:
        if c not in df.columns:
            raise ValueError(f"missing trades column: {c}")


def infer_tick(book_df: pd.DataFrame) -> float:
    # find min positive diff across L*-BidPrice and L1-AskPrice if present
    price_cols = [c for c in book_df.columns if c.endswith("-BidPrice") or c.endswith("-AskPrice")]
    if not price_cols:
        raise ValueError("no price columns found to infer tick")
    diffs = []
    for col in price_cols:
        vals = pd.to_numeric(book_df[col]).dropna().unique()
        if len(vals) < 2:
            continue
        s = np.sort(vals)
        d = np.diff(s)
        d = d[d > 0]
        if len(d):
            diffs.append(d.min())
    if not diffs:
        # fallback to small value
        return 0.01
    tick = float(np.min(diffs))
    # normalize to a reasonable float precision
    return float(np.round(tick, 8))


def load_data(book_path: str, trades_path: str) -> Tuple[pd.DataFrame, pd.DataFrame, float]:
    book = load_book(book_path)
    trades = load_trades(trades_path)
    tick = infer_tick(book)
    return book, trades, tick
