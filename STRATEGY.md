# Strategy

Score = final BTC × (1 − worst drawdown), with a 0.3% fee on every fill
and a 20%-of-holdings minimum trade. Drawdown is charged twice (once in
the final balance, once as the multiplier), so the bot trades rarely,
small, and with hard exits.

## Rules

- At most one position at a time, sized 30% of total holdings.
- Enter an asset only when its 8-step (2 h) momentum is above +1%, its
  64-step (16 h) momentum is positive, and its trailing 32-step
  15-minute volatility is at most 0.4%.
- Exit the whole position when any of these fires: −2% from the entry
  fill open (stop-loss), −2% from the peak close since entry (trailing
  stop), 8-step momentum below −1%, or 192 steps held.
- 24-step cooldown after each exit before a new entry.
- If no trade has filled by step 280 of 288, buy 20% of ETH (lowest
  volatility of the three); from step 284 any asset qualifies. This
  guarantees the one-filled-trade bar even in a signal-free window.
- Position state is inferred from the protocol: an order decided on a
  candle fills at the next step's open only if that asset's next candle
  closes exactly one step later; otherwise it was rejected.

## Why these parameters

Chosen with `backtest.py`, an exact-integer simulator of the rules
(next-open fills, 0.3% fee, final liquidation, floored score) run on the
288-step practice window, plus three consecutive 96-step splits.
Frequent trading is ruinous (the candle-momentum baseline scores 0.621
over 440 trades); wide stops and large sizes raise drawdown faster than
final BTC. The chosen point sits on a plateau: neighbouring thresholds,
windows and stops score within ~0.005 of it on the full window.

Practice window results (score / final BTC / worst drawdown / trades):

- This bot: 1.0106 / 1.0179 / 0.71% / 6
- Hold baseline: 1.0000 / 1.0000 / 0% / 0 (below the trade bar)
- Momentum baseline: 0.6209 / 0.7880 / 21.20% / 440
- Single minimum trade (20% ETH, last steps): 0.9981 / 0.9991 / 0.09% / 1

On the three 96-step splits the bot scores 0.9932 / 1.0000 (no signal,
fallback unreachable inside a slice) / 0.9931 — small losses when it
trades without a sustained trend, which the 30% size and 2% stops keep
bounded. The practice window trended up strongly for alts versus BTC
(ETH +9.5%, SOL +7.1%, RAY +9.9%), so these numbers are not a promise
for the final window; the design goal is bounded drawdown with upside
participation when momentum is strong and calm.
