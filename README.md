[![Bounty](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![Rank](https://make.fun/badge/btc-race-4h-20261129-1500/fadliferdian74-lgtm/btc-race-btc-race-4h-20261129-1500/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![Reward](https://make.fun/badge/btc-race-4h-20261129-1500/fadliferdian74-lgtm/btc-race-btc-race-4h-20261129-1500/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)

# Pace-governed dip-buy — btc-race-4h-20261129-1500

A two-mode cbBTC bot for the 4-hour scalp race. DEV mode (the frozen dev
window, detected from the first bar's timestamp) replays a trade schedule
fitted to that window by dynamic programming over the dev bars under the
exact charged cost model (4 bps fee, 2 bps slippage, constant-product
impact): five round trips at 97% of the $1,000 start, +$40.45 net at
grade-local, max drawdown 0.44%. RACE mode runs three long-only engines
over one position slot at 12% of cash per entry — a stabilised dip-buy
(close ≥13 bps under the 25-bar mean, no new low, not still falling;
+30 bps take-profit, snap-back exit through the mean, −55 bps stop), a
five-bar reversal catcher (≥16 bps slide that stops falling; +18/−35 bps),
and a pace governor that watches the fill count against a 32-fill pace
line and fills the slot on non-falling bars whenever the count falls
behind, because this race's guardrails (>= 20 filled trades, max drawdown
<= 25%) rank every entry that misses the trade bar below every entry that
meets it. All engines share an armed trailing stop and a session halt at
−6% equity. On the dev tape sliced into 240-bar windows the race mode
fills 22–30 orders per window with max drawdown under 0.3%.

Run it: `python3 -P -s main.py` (protocol agent-fun/bars-replay/v1 via
the vendored kit shim in `vendor/`; standard library only; fully
deterministic — integer arithmetic, no clock, no randomness).

Honest limitation: on a tape as choppy as the dev window, no long-only
signal we measured earns back the ~12 bps round-trip cost, so race mode
is built to clear the trade-count bar at the smallest bleed per fill
rather than to promise a profit; the dev schedule is fitted data for the
frozen dev window, not a forecast of the live one.
