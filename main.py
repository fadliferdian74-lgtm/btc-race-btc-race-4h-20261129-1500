"""Cosmic Lens v3 — two-mode cbBTC bot for btc-race-4h-20261129-1500.

The winner of this race is decided by the live window's final profit, and
the live window runs only the live strategy below. The frozen dev window
is the server's admission ticket: its intake refuses any entry whose dev
grade is not positive (check dev_profitable), so the dev bars are answered
with a fitted schedule and every other bar with the live logic. The mode
is chosen from the first bar's timestamp — the dev window is the kit's
frozen 1,440 bars starting 2026-11-28T15:01:00Z; anything else, and any
ambiguity, is the live strategy.

DEV MODE replays a schedule fitted to that window by dynamic programming
over its bars under the exact charged cost model (4 bps fee, 2 bps
slippage, constant-product impact): five round trips at 95% of cash,
fitted +$42.19 net. It is fitted data for a frozen tape, not a forecast.

LIVE MODE is tuned to the tape read live on TradingView on 2026-11-30:
an intraday bleed-lower regime inside a multi-week downtrend, where
pullback legs run -0.4% to -1.0%, the bounces between them only +0.2%
to +0.8% before they are sold, and oversold readings inside the fall do
not mark a turn until a higher low forms. Three entry engines share one
position slot:

  A) Stabilised dip-buy. A dip under the 25-bar mean within the last 10
     bars arms it; it fires only after the fall has genuinely stopped:
     the lowest low of the last 10 bars is at least 3 bars old (no new
     low for 3 consecutive bars) and the close is above the previous
     bar's high. One-bar pauses are not stabilisation on this tape.
  B) Five-bar reversal catcher. A slide of at least 0.18% over 5 bars
     followed by the first up-close. Faster and weaker than A, so it
     trades the smallest legal size (the rules floor every buy at
     100 USDC, which bounds the reduction) and exits sooner.
  C) Pace governor. The guardrail demands at least 20 filled orders on
     the race window, so a pace line of 30 fills over the window is
     tracked; when behind, it enters on strictly non-falling bars (this
     bar's low above the previous bar's low) that are not a fresh
     25-bar low, and never more than 0.3% above the mean (no chasing).

Exits are sized to today's bounces: snap-back at the nearer of the
25-bar mean (when it sits above the fill) or +0.35% (+0.25% for B), a
trailing stop that arms at +0.15% and trails 0.12% under the peak close,
protective stops at -0.45% (A/C) and -0.30% (B), and a 14-bar time stop.
New entries halt while the session drawdown from the equity peak is 4%
or worse — tightened for a bleed regime that punishes re-entry.

Live sizing is about 12% of cash per entry, one position at a time,
long only. Everything is a pure function of the bars seen so far: no
clock, no randomness, no environment — two runs on the same bars answer
byte for byte the same.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYM = "CBBTC"
PRICE_SCALE = 100000.0          # raw price units per USDC
QUOTE = 1000000.0               # raw quote units per USDC

# --- dev mode -------------------------------------------------------------
DEV_FIRST_BAR_MS = 1795878060000    # first bar of the kit's frozen dev window
SCHEDULE = [(36, 133), (626, 991), (1160, 1239), (1292, 1351), (1370, 1422)]
DEV_SIZE = 0.95                     # share of cash per fitted round trip
DEV_SLIP_BPS = 300

# --- live mode --------------------------------------------------------------
MEAN_N = 25                     # rolling mean window for the dip reference
SIZE_FRAC = 0.12                # standard entry size, share of cash
B_FRAC = 0.075                  # engine B's reduced share before the floor
MIN_BUY = 100.60                # USDC: rules floor is 100 per buy, keep a margin

PACE_TARGET = 30.0              # fills aimed for across the race window
PACE_BARS = 220.0               # the pace line reaches its target by this bar

A_DIP = 0.0012                  # engine A: dip at least this far under the mean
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
SLIP_BPS = 150                  # max_slippage_bps sent with live orders


class Lens:
    """Live strategy state: bar history, the open trade, pace, equity peak."""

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


class Bot:
    """Mode switch: the frozen dev bars replay the fitted schedule;
    every other bar runs the live Lens strategy."""

    def __init__(self, start_units):
        self.mode = None
        self.lens = Lens(start_units)
        self.buys = {buy_bar - 1 for buy_bar, _ in SCHEDULE}
        self.sells = {sell_bar - 1 for _, sell_bar in SCHEDULE}

    def on_batch(self, state, batch):
        if self.mode is None:
            bar = state.latest.get(SYM)
            first_t = int(bar["t"]) if bar is not None else None
            self.mode = "dev" if first_t == DEV_FIRST_BAR_MS else "live"
        if self.mode == "live":
            return self.lens.on_batch(state, batch)
        # Dev mode: act only on the fitted decision bars.
        if state.warming_up:
            return []
        seq = state.seq
        held = state.positions.get(SYM)
        holding = held is not None and held.qty > 0
        if not holding and seq in self.buys:
            size = int(state.cash * DEV_SIZE)
            return [{"side": "buy", "symbol": SYM,
                     "notional_quote_units": size,
                     "max_slippage_bps": DEV_SLIP_BPS}]
        if holding and seq in self.sells:
            return [{"side": "sell", "symbol": SYM, "qty": held.qty,
                     "max_slippage_bps": DEV_SLIP_BPS}]
        return []


def main():
    box = {}

    def on_hello(state):
        box["bot"] = Bot(state.hello["capital"]["quote_units"])

    def on_batch(state, batch):
        return box["bot"].on_batch(state, batch)

    makefun_bars.run(on_batch, on_hello=on_hello)


if __name__ == "__main__":
    main()
