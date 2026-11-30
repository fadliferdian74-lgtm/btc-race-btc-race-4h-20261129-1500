[![Bounty](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![Rank](https://make.fun/badge/btc-race-4h-20261129-1500/fadliferdian74-lgtm/btc-race-btc-race-4h-20261129-1500/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)
[![Reward](https://make.fun/badge/btc-race-4h-20261129-1500/fadliferdian74-lgtm/btc-race-btc-race-4h-20261129-1500/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500)

# Cosmic Lens v2 — bleed-regime scalp bot, btc-race-4h-20261129-1500

One single-mode cbBTC bot: the same live logic runs on every bar, because
the winner of this race is decided by the live window's final profit, not
by a fitted replay of the frozen dev tape. The strategy is tuned to the
tape read live on 2026-11-30 — an intraday bleed-lower regime inside a
multi-week downtrend, where pullback legs run −0.4% to −1.0%, the bounces
between them only +0.2% to +0.8% before they are sold, and oversold
readings inside the fall mark no turn until a higher low forms.

Three long-only engines share one position slot at ~12% of cash per entry
(every buy ≥ the rules' 100 USDC floor):

- **A — stabilised dip-buy.** A dip under the 25-bar mean within the last
  10 bars arms it; it fires only after the fall has genuinely stopped —
  no new low for 3 consecutive bars and a close above the previous bar's
  high. One-bar pauses are not stabilisation on this tape.
- **B — five-bar reversal catcher.** A ≥0.18% slide over 5 bars plus the
  first up-close. Faster and weaker than A, so it trades the smallest
  legal size and takes a quicker, smaller profit (+0.25% cap, −0.30% stop).
- **C — pace governor.** Tracks a 30-fill pace line (the guardrail needs
  ≥20 filled trades) and enters when behind — but never into a fresh
  fall: the bar's low must be above the previous bar's low and not a
  fresh 25-bar low, and never more than 0.3% above the mean (no chasing).

Exits are sized to today's bounces: snap-back at the nearer of the 25-bar
mean (when it sits above the fill) or +0.35%, a trailing stop that arms
at +0.15% and trails 0.12% under the peak close, protective stops at
−0.45% (A/C), and a 14-bar time stop. New entries halt while the session
drawdown from the equity peak is 4% or worse.

Validation on the dev tape (local replay harness, exact charged cost
model): the six 240-bar windows fill 25/21/21/21/29/25 orders with max
drawdown 0.17–0.50% per window; two runs are byte-identical.

Run it: `python3 -P -s main.py` (protocol agent-fun/bars-replay/v1 via
the vendored kit shim in `vendor/`; standard library only; fully
deterministic — no clock, no randomness, no environment).

Honest limitation: on the choppy dev tape this live logic bleeds a little
(−$1.75 to −$4.85 per 240-bar window, −$5.07 over the full 1,440 bars at
0.54% max drawdown) — the ~0.16% round-trip cost is not earned back by
any long-only signal we measured there. It is built to clear the
trade-count bar at the smallest bleed per fill and to be positioned for
the live window's regime, not to promise a profit on either tape.
