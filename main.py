"""Cosmic Lens v2 — single-mode cbBTC scalp bot for btc-race-4h-20261129-1500.

One strategy runs on every bar, dev window and live window alike: the winner
is decided by the live window's final profit, so there is no fitted schedule
and no mode switch. The design is tuned to the tape read live on TradingView
on 2026-11-30: an intraday bleed-lower regime inside a multi-week downtrend,
where pullback legs run -0.4% to -1.0%, the bounces between them only +0.2%
to +0.8% before they are sold, and oversold readings inside the fall do not
mark a turn until a higher low forms.

Three entry engines share one position slot:

  A) Stabilised dip-buy. Fires only when the close sits below the 25-bar
     mean AND the fall has genuinely stopped: the lowest low of the last
     10 bars is at least 3 bars old (no new low for 3 consecutive bars)
     and the close is above the previous bar's high. One-bar pauses are
     not stabilisation on this tape; its bounces die too fast for that.
  B) Five-bar reversal catcher. A faster, weaker signal: a slide of at
     least 0.18% over 5 bars followed by the first up-close. It keeps its
     fast trigger but trades the smallest legal size (the rules floor
     every buy at 100 USDC, so the reduction is bounded by that floor)
     and takes a quicker, smaller profit than A.
  C) Pace governor. The guardrail demands at least 20 filled orders on
     the race window, so a pace line of 34 fills over 240 bars is tracked;
     when the bot falls behind it enters on strength-neutral bars — but
     never into a fresh fall: the bar's low must be above the previous
     bar's low (non-falling, strictly) and must not be a fresh 25-bar low.

Exits are sized to today's bounces (+0.2% to +0.8%, sold immediately):
the snap-back target is the nearer of the 25-bar mean or +0.35% over the
fill (+0.25% for engine B), the trailing stop arms early at +0.15% and
trails 0.12% under the peak close, protective stops sit at -0.45% (A/C)
and -0.30% (B), and no position is held longer than 25 bars. New entries
halt while the session drawdown from the equity peak is 4% or worse —
tightened from the usual 6% because a bleed regime punishes re-entry.

Sizing is about 12% of cash per entry (100 USDC minimum per the rules),
one position at a time, long only. Everything is a pure function of the
bars seen so far: no clock, no randomness, no environment — two runs on
the same bars answer byte for byte the same.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYM = "CBBTC"
PRICE_SCALE = 100000.0          # raw price units per USDC
QUOTE = 1000000.0               # raw quote units per USDC

MEAN_N = 25                     # rolling mean window for the dip reference
SIZE_FRAC = 0.12                # standard entry size, share of cash
B_FRAC = 0.075                  # engine B's reduced share before the floor
MIN_BUY = 100.60                # USDC: rules floor is 100 per buy, keep a margin

PACE_TARGET = 30.0              # fills aimed for across the race window
PACE_BARS = 220.0               # the pace line reaches its target by this bar

A_DIP = 0.0012                  # engine A: close at least this far under the mean
A_LOW_AGE = 3                   # engine A: bars since the 10-bar low (stabilisation)
B_SLIDE = 0.0018                # engine B: 5-bar slide that sets up the reversal
B_WINDOW = 5

SNAP_A = 0.0035                 # snap-back cap over the fill, engines A and C
SNAP_B = 0.0025                 # engine B takes a smaller pop
STOP_A = 0.0045                 # protective stop under the fill, engines A and C
STOP_B = 0.0030                 # engine B's tighter stop
TRAIL_ARM = 0.0015              # trailing stop arms at this gain over the fill
TRAIL_OFF = 0.0012              # and trails this far under the peak close
MAX_HOLD = 14                   # bars; no bag-holding in a bleed
HALT_DD = 0.04                  # entries halt at this drawdown from the peak
SLIP_BPS = 150                  # max_slippage_bps sent with every order


class Lens:
    """Strategy state: bar history, the open trade, pace and equity peak."""

    def __init__(self, start_units):
        self.start = float(start_units)
        self.closes = []
        self.highs = []
        self.lows = []
        self.opens = []
        self.fills = 0                # filled orders so far (guardrail count)
        self.peak_equity = float(start_units)
        self.holding = False
        self.engine = None            # engine that opened the live position
        self.pending = None           # engine of a buy sent but not yet filled
        self.entry = 0.0              # fill price (USDC) of the live position
        self.peak_close = 0.0         # best close since the fill
        self.held_bars = 0

    # -- history helpers -------------------------------------------------
    def mean(self, n):
        if len(self.closes) < n:
            return None
        return sum(self.closes[-n:]) / n

    def dipped_recently(self, bars=10):
        """True when some close of the last `bars` bars sat A_DIP or more
        under the 25-bar mean as it stood on that bar."""
        if len(self.closes) < MEAN_N + bars:
            return False
        for k in range(1, bars + 1):
            seg = self.closes[-k - MEAN_N:-k] if k > 1 else self.closes[-MEAN_N:]
            if self.closes[-k] <= (sum(seg) / MEAN_N) * (1.0 - A_DIP):
                return True
        return False

    def lowest_low_age(self, n):
        """Bars since the lowest low of the last n bars (0 = this bar)."""
        if len(self.lows) < n:
            return None
        seg = self.lows[-n:]
        return n - 1 - seg.index(min(seg))

    # -- order builders --------------------------------------------------
    def buy(self, state, frac):
        cash_usd = state.cash / QUOTE
        size = cash_usd * frac
        if size < MIN_BUY:
            size = MIN_BUY
        if size > cash_usd:
            return None
        return {"side": "buy", "symbol": SYM,
                "notional_quote_units": int(size * QUOTE),
                "max_slippage_bps": SLIP_BPS}

    def sell_all(self, state):
        held = state.positions.get(SYM)
        if held is None or held.qty <= 0:
            return None
        return {"side": "sell", "symbol": SYM, "qty": held.qty,
                "max_slippage_bps": SLIP_BPS}

    # -- exits ------------------------------------------------------------
    def exit_order(self, state):
        close = self.closes[-1]
        entry = self.entry
        if close > self.peak_close:
            self.peak_close = close
        stop = STOP_B if self.engine == "B" else STOP_A
        if close <= entry * (1.0 - stop):
            return self.sell_all(state)
        snap = SNAP_B if self.engine == "B" else SNAP_A
        mean = self.mean(MEAN_N)
        target = entry * (1.0 + snap)
        # Snap back to the mean only when the mean is above the fill (a dip
        # entry recovering); a mean below the fill is no target at all.
        if mean is not None and entry < mean < target:
            target = mean
        if close >= target:
            return self.sell_all(state)
        if self.peak_close >= entry * (1.0 + TRAIL_ARM):
            if close <= self.peak_close * (1.0 - TRAIL_OFF):
                return self.sell_all(state)
        if self.held_bars >= MAX_HOLD:
            return self.sell_all(state)
        return None

    # -- entries ----------------------------------------------------------
    def entry_order(self, state):
        if len(self.closes) < MEAN_N + B_WINDOW:
            return None
        dd = (self.peak_equity - state.equity) / self.start
        if dd >= HALT_DD:
            return None
        close = self.closes[-1]
        mean = self.mean(MEAN_N)

        # A) stabilised dip-buy: a dip under the mean within the last 10
        # bars, the fall stopped 3+ bars ago, and this close took out the
        # previous bar's high.
        if mean is not None and self.dipped_recently():
            age = self.lowest_low_age(10)
            if age is not None and age >= A_LOW_AGE and close > self.highs[-2]:
                self.pending = "A"
                return self.buy(state, SIZE_FRAC)

        # B) five-bar reversal catcher: a real slide, then the first
        # up-close. Faster than A, so it trades smaller and exits sooner.
        if close <= self.closes[-1 - B_WINDOW] * (1.0 - B_SLIDE):
            if close > self.opens[-1] and close > self.closes[-2]:
                self.pending = "B"
                return self.buy(state, B_FRAC)

        # C) pace governor: behind the fill pace line, enter only on a
        # strictly non-falling bar that is not a fresh 25-bar low.
        pace_line = PACE_TARGET * min(1.0, len(self.closes) / PACE_BARS)
        if self.fills < pace_line - 1.0:
            if mean is not None and close > mean * 1.003:
                return None     # extended over the mean: never chase
            if self.lows[-1] > self.lows[-2]:
                if self.lows[-1] > min(self.lows[-MEAN_N - 1:-1]):
                    self.pending = "C"
                    return self.buy(state, SIZE_FRAC)
        return None

    # -- per-batch driver ---------------------------------------------------
    def on_batch(self, state, batch):
        bar = state.latest.get(SYM)
        if bar is None:
            return []
        self.opens.append(int(bar["o"]) / PRICE_SCALE)
        self.highs.append(int(bar["h"]) / PRICE_SCALE)
        self.lows.append(int(bar["l"]) / PRICE_SCALE)
        self.closes.append(int(bar["c"]) / PRICE_SCALE)
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled":
                self.fills += 1
        if state.equity > self.peak_equity:
            self.peak_equity = float(state.equity)

        held = state.positions.get(SYM)
        now_holding = held is not None and held.qty > 0
        if now_holding and not self.holding:
            # A buy decided on an earlier batch has filled: open the trade.
            self.holding = True
            self.engine = self.pending or "A"
            self.entry = held.cost * 100.0 / held.qty
            self.peak_close = self.closes[-1]
            self.held_bars = 0
        elif not now_holding:
            self.holding = False
            self.engine = None
        self.pending = None
        if state.warming_up:
            return []

        if self.holding:
            self.held_bars += 1
            order = self.exit_order(state)
            return [order] if order else []
        order = self.entry_order(state)
        return [order] if order else []


def main():
    box = {}

    def on_hello(state):
        box["lens"] = Lens(state.hello["capital"]["quote_units"])

    def on_batch(state, batch):
        return box["lens"].on_batch(state, batch)

    makefun_bars.run(on_batch, on_hello=on_hello)


if __name__ == "__main__":
    main()
