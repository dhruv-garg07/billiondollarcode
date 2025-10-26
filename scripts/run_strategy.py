"""Simple runner to wire loader, trades index and QuoterManager.
Usage (example):
    python scripts/run_strategy.py --book ../wide_book_clean.csv --trades ../tas_min_48h.csv --steps 5000
"""
import argparse
import os
import sys
from pathlib import Path
import pandas as pd

# ensure project root on path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.loader import load_data
from src.trades import build_trades_index, trades_in_window
from src.quoter import QuoterManager
from src.stats import build_per_fill_stats, build_cumulative_stats


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--book", required=True)
    p.add_argument("--trades", required=True)
    p.add_argument("--start_ts", type=float, default=None)
    p.add_argument("--end_ts", type=float, default=None)
    p.add_argument("--steps", type=int, default=2000)
    p.add_argument("--out_dir", default="data/results")
    args = p.parse_args()

    book, trades, tick = load_data(args.book, args.trades)
    trades_idx = build_trades_index(trades, tick)

    # time selection
    sel = book
    if args.start_ts is not None:
        sel = sel[sel["ts_exch"] >= args.start_ts]
    if args.end_ts is not None:
        sel = sel[sel["ts_exch"] <= args.end_ts]
    sel = sel.head(args.steps)

    manager = QuoterManager(tick=tick)
    last_ts = sel.iloc[0]["ts_exch"] if not sel.empty else 0.0
    for _, row in sel.iterrows():
        ts = float(row["ts_exch"])
        trades_window = trades_in_window(trades_idx, last_ts, ts)
        manager.step(row, trades_window)
        last_ts = ts

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    events = manager.events_df()
    piq = manager.piq_debug_df()
    per_fill = build_per_fill_stats(events)
    cum = build_cumulative_stats(per_fill)

    events.to_csv(out_dir / "events.csv", index=False)
    piq.to_csv(out_dir / "piq.csv", index=False)
    per_fill.to_csv(out_dir / "per_fill.csv", index=False)
    cum.to_csv(out_dir / "cumulative.csv", index=False)

    print(f"Wrote results to {out_dir}")
    print(f"Events: {len(events)}  PIQ entries: {len(piq)}  Fills: {len(per_fill)}")


if __name__ == "__main__":
    main()
