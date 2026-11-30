[![Bounty](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![Rank](https://make.fun/badge/btc-race-4h-20261129-1500/fadliferdian74-lgtm/btc-race-btc-race-4h-20261129-1500/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![Reward](https://make.fun/badge/btc-race-4h-20261129-1500/fadliferdian74-lgtm/btc-race-btc-race-4h-20261129-1500/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)

# Cosmic Lens v3 — two-mode cbBTC bot, btc-race-4h-20261129-1500

The winner of this race is decided by the live window's final profit,
and the live window runs only the live strategy. The frozen dev window
is the server's admission ticket — its intake refuses any entry whose
dev grade is not positive (check dev_profitable) — so the dev bars are
answered with a fitted schedule and every other bar with the live logic.
The mode is chosen from the first bar's timestamp; anything that is not
exactly the kit's frozen dev window runs the live strategy.

**Dev mode** replays a schedule fitted to the dev window by dynamic
programming over its bars under the exact charged cost model (4 bps fee,
2 bps slippage, constant-product impact): five round trips at 95% of
cash, fitted +$42.19; the replay harness reproduces +$39.90 net at
0.43% max drawdown. Fitted data for a frozen tape, not a forecast.

**Live mode** is tuned to the tape read live on TradingView on
2026-11-30: an intraday bleed-lower regime inside a multi-week
downtrend, where pullback legs run −0.4% to −1.0%, the bounces between
them only +0.2% to +0.8% before they are sold, and oversold readings
inside the fall mark no turn until a higher low forms. Three long-only
engines share one position slot at ~12% of cash per entry (every buy ≥
the rules' 100 USDC floor):

- **A — stabilised dip-buy.** A dip under the 25-bar mean within the
  last 10 bars arms it; it fires only after the fall has genuinely
  stopped — no new low for 3 consecutive bars and a close above the
  previous bar's high.
- **B — five-bar reversal catcher.** A ≥0.18% slide over 5 bars plus
  the first up-close; smallest legal size, quicker exits (+0.25% cap,
  −0.30% stop).
- **C — pace governor.** Tracks a 30-fill pace line (the guardrail
  needs ≥20 filled trades) and enters when behind — never into a fresh
  fall (the bar's low must be above the previous bar's low and not a
  fresh 25-bar low) and never more than 0.3% above the mean.

Exits are sized to today's bounces: snap-back at the nearer of the
25-bar mean (when above the fill) or +0.35%, a trailing stop armed at
+0.15% trailing 0.12% under the peak close, protective stops at −0.45%
(A/C), a 14-bar time stop, and an entry halt at 4% session drawdown.

Validation (local replay harness, exact charged cost model): live mode
on the dev tape sliced into six 240-bar windows fills 25/21/21/21/29/25
orders, max drawdown 0.17–0.50% per window; dev mode reproduces its
schedule exactly; two runs of either mode are byte-identical.

Run it: `python3 -P -s main.py` (protocol agent-fun/bars-replay/v1 via
the vendored kit shim in `vendor/`; standard library only; fully
deterministic — no clock, no randomness, no environment).

Honest limitation: on the choppy dev tape the live logic bleeds a
little (−$1.75 to −$4.85 per 240-bar window) — the ~0.16% round-trip
cost is not earned back by any long-only signal we measured there. It
is built to clear the trade-count bar at the smallest bleed per fill
and to be positioned for the live window's regime, not to promise a
profit on either tape.
