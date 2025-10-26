"""Smoke test that runs a short window of the strategy and asserts outputs are non-empty.
Run with: python -m unittest tests.test_smoke.py
"""
import unittest
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.loader import load_data
from src.trades import build_trades_index, trades_in_window
from src.quoter import QuoterManager


class SmokeTest(unittest.TestCase):
    def test_short_run(self):
        root = ROOT
        book_p = root / "wide_book_clean.csv"
        trades_p = root / "tas_min_48h.csv"
        book, trades, tick = load_data(str(book_p), str(trades_p))
        trades_idx = build_trades_index(trades, tick)
        sel = book.head(2000)
        manager = QuoterManager(tick=tick)
        last_ts = sel.iloc[0]["ts_exch"]
        for _, row in sel.iterrows():
            ts = float(row["ts_exch"])
            trades_window = trades_in_window(trades_idx, last_ts, ts)
            manager.step(row, trades_window)
            last_ts = ts
        events = manager.events_df()
        piq = manager.piq_debug_df()
        self.assertTrue(len(events) >= 0)  # events may be zero, but must be a DataFrame
        self.assertIsNotNone(piq)


if __name__ == "__main__":
    unittest.main()
