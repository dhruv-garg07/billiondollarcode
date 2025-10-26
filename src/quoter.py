"""Quoter manager and lane/order dataclasses.
This is a simplified, well-documented coordinator that tracks orders, PIQ, fills and exit logic.
Public API (documented below):
- QuoterManager.step(book_row, trades_dict)
- QuoterManager.events_df()
- QuoterManager.piq_debug_df()
- QuoterManager.piq_snapshot_df()

All helper methods are private (prefixed with _).
"""
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
import pandas as pd

LATENCY_MS_DEFAULT = 500


@dataclass
class LaneState:
    lane_id: int
    active: bool = False
    side: str = "buy"  # only buy lanes in this strategy
    price: Optional[float] = None
    qty: float = 0.0
    placed_at: Optional[float] = None
    live_at: Optional[float] = None
    piq: Optional[float] = None


@dataclass
class FillEvent:
    timestamp: float
    lane_id: int
    side: str
    price: float
    qty: float
    event: str


class QuoterManager:
    """Coordinator for placing simple multi-lane buy quotes and tracking PIQ/fills.

    Public methods:
    - step(book_row, trades_dict): advance simulation by one book row (book_row is a pandas Series representing the row)
      and the dictionary of trades that happened since the last step (price -> qty). This will update internal state,
      possibly generate fills, and may place or cancel orders. It returns None; inspect results via events_df()/piq_debug_df().

    - events_df(): return a DataFrame with recorded events (fills, places, cancels).

    - piq_debug_df(): return a DataFrame with PIQ timeline entries for debugging.

    - piq_snapshot_df(): return a DataFrame with the latest PIQ snapshot for each active lane.

    Implementation notes:
    - latency_ms controls when placed orders become live (placed_at + latency_ms)
    - repricing is conservative: only reprice on moves >= tick and after a simple cooldown
    """

    def __init__(self, tick: float, latency_ms: int = LATENCY_MS_DEFAULT, lanes: int = 3):
        self.tick = float(tick)
        self.latency_ms = int(latency_ms)
        self.lanes: List[LaneState] = [LaneState(lane_id=i + 1) for i in range(lanes)]
        self._events: List[Dict[str, Any]] = []
        self._piq_logs: List[Dict[str, Any]] = []
        self._snapshots: List[Dict[str, Any]] = []
        self._last_book_ts: Optional[float] = None
        self._cooldowns: Dict[int, float] = {}

    # Public APIs
    def step(self, book_row: pd.Series, trades_dict: Dict[float, float]) -> None:
        """Advance internal state using the current book row and trades dict aggregated for the step window.

        book_row: pandas Series representing a single row of the forward-filled book (must contain ts_exch and L1/L2/L3 prices/sizes).
        trades_dict: mapping price -> qty for trades in the (prev_ts, book_row.ts_exch] window.
        """
        ts = float(book_row["ts_exch"])
        prev_ts = self._last_book_ts if self._last_book_ts is not None else ts - 1
        self._last_book_ts = ts

        # First: any orders that become live now capture PIQ snapshot
        for lane in self.lanes:
            if lane.placed_at is not None and lane.live_at is None and ts >= lane.placed_at + self.latency_ms:
                # become live
                lane.live_at = ts
                # snapshot displayed size at lane price (clamp to 0 if missing)
                visible_size = self._visible_size_at_price(book_row, lane.price)
                lane.piq = float(visible_size)
                lane.active = True
                self._piq_logs.append({"ts": ts, "lane_id": lane.lane_id, "price": lane.price, "piq": lane.piq})

        # Second: process fills for active lanes
        # trades_dict maps price -> qty that executed in this window
        for lane in self.lanes:
            if lane.active and lane.side == "buy":
                # we only fill if our price is current best bid (L1) in this book snapshot
                best_bid = float(book_row.get("L1-BidPrice", lane.price))
                if lane.price == best_bid:
                    traded_at_price = float(trades_dict.get(lane.price, 0.0))
                    ahead = float(lane.piq or 0.0)
                    # filled if traded qty >= queue ahead + our qty
                    if traded_at_price >= ahead + lane.qty and lane.qty > 0:
                        self._record_event(ts, lane, "filled")
                        # upon fill, create exit (take-profit sell) at best ask (one tick above bid)
                        tp_price = max(float(book_row.get("L1-AskPrice", lane.price)), lane.price + self.tick)
                        self._record_event(ts, lane, "post_tp", extra={"tp_price": float(tp_price)})
                        # reset lane
                        self._reset_lane(lane)

        # Third: safety checks and repricing/placement
        self._place_or_update_lanes(book_row, ts)

        # snapshot for diagnostics
        self._snapshots.append({"ts": ts, **{f"lane{l.lane_id}_price": l.price for l in self.lanes},
                                 **{f"lane{l.lane_id}_active": l.active for l in self.lanes}})

    def events_df(self) -> pd.DataFrame:
        return pd.DataFrame(self._events)

    def piq_debug_df(self) -> pd.DataFrame:
        return pd.DataFrame(self._piq_logs)

    def piq_snapshot_df(self) -> pd.DataFrame:
        return pd.DataFrame(self._snapshots)

    # Private helpers
    def _visible_size_at_price(self, book_row: pd.Series, price: Optional[float]) -> float:
        if price is None:
            return 0.0
        # look for any level that has this price and return its BidSize
        for lvl in [1, 2, 3]:
            pcol = f"L{lvl}-BidPrice"
            szcol = f"L{lvl}-BidSize"
            if pcol in book_row and szcol in book_row:
                try:
                    if float(book_row[pcol]) == float(price):
                        return float(book_row[szcol])
                except Exception:
                    continue
        return 0.0

    def _record_event(self, ts: float, lane: LaneState, ev: str, extra: Optional[Dict[str, Any]] = None) -> None:
        d = {"ts": ts, "lane_id": lane.lane_id, "side": lane.side, "price": lane.price, "qty": lane.qty, "event": ev}
        if extra:
            d.update(extra)
        self._events.append(d)

    def _reset_lane(self, lane: LaneState) -> None:
        lane.active = False
        lane.price = None
        lane.qty = 0.0
        lane.placed_at = None
        lane.live_at = None
        lane.piq = None

    def _place_or_update_lanes(self, book_row: pd.Series, ts: float) -> None:
        # Basic policy: try to place buy at L1, L2, L3 with small fixed qty unless safety triggers
        total_buy_interest = sum([float(book_row.get(f"L{i}-BidSize", 0.0)) for i in (1, 2, 3)])
        if total_buy_interest < 1.0:
            # too thin — cancel all
            for lane in self.lanes:
                if lane.placed_at or lane.active:
                    self._record_event(ts, lane, "cancel_low_liquidity")
                    self._reset_lane(lane)
            return

        for idx, lane in enumerate(self.lanes, start=1):
            price_col = f"L{idx}-BidPrice"
            size_col = f"L{idx}-BidSize"
            if price_col not in book_row:
                continue
            target_price = float(book_row[price_col])
            target_qty = min(1.0, float(book_row.get(size_col, 1.0))) * 0.1  # small order

            # if lane empty, place order
            if lane.price is None:
                lane.price = target_price
                lane.qty = target_qty
                lane.placed_at = ts
                lane.live_at = None
                self._record_event(ts, lane, "placed")
            else:
                # maybe reprice if price moved by at least one tick and cooldown passed
                if target_price != lane.price:
                    cooldown = self._cooldowns.get(lane.lane_id, 0.0)
                    if ts >= cooldown:
                        lane.price = target_price
                        lane.qty = target_qty
                        lane.placed_at = ts
                        lane.live_at = None
                        self._cooldowns[lane.lane_id] = ts + 1000  # 1s cooldown
                        self._record_event(ts, lane, "repriced")
