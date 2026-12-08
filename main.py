#!/usr/bin/env python3
"""BTC Ledger bot (agent-fun/btc-ledger/v1), Python 3.13 stdlib only.

Protocol: one JSON candle line in per asset per 15-minute step
({"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...",
"close":"...","volume":"0"}, prices pBTC per unit, quoted in BTC),
exactly one JSON decision line out per candle line:
{"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N},
N a whole number 20..100 (percent of total holdings). An order fills at
the next candle's open with a 0.3% fee. Deterministic, no network,
no randomness, no API keys.

Strategy (chosen by exact-integer backtest on the practice window; see
STRATEGY.md): the score is final BTC x (1 - worst drawdown), so the bot
trades rarely and small. It holds at most one position of 30% of total
holdings, entering only on strong multi-horizon momentum (8-step gain
above 1% with the 64-step trend positive) while the asset's recent
15-minute volatility is capped, and exits the whole position on a 2%
stop-loss, a 2% trailing stop from the peak close since entry, an
8-step momentum reversal below -1%, or after 192 steps. A 24-step
cooldown follows each exit. If no trade has filled by step 280 of 288,
it buys 20% of ETH (the lowest-volatility asset) so the entry always
clears the one-filled-trade bar; from step 284 any asset will do, in
case ETH candles are missing. Position state is inferred from fills:
an order decided on a candle fills at the next step's open only if
that asset's next candle closes exactly one step later.
"""

import json
import math
import sys

STEP_MS = 900_000
SIZE = 30
FAST = 8
SLOW = 64
THRESH = 0.01
STOP = 0.02
TRAIL = 0.02
VOL_CAP = 0.004
VOL_WINDOW = 32
COOLDOWN = 24
MAX_HOLD = 192
FALLBACK_STEP = 280
FALLBACK_ANY_STEP = 284
HOLD = {"action": "hold"}


class Bot:
    def __init__(self):
        self.hist = {}
        self.held = None
        self.pending = None  # (side, asset, t)
        self.entry_ref = 0
        self.peak_ref = 0
        self.held_steps = 0
        self.cool = 0
        self.step = -1
        self.last_t = None
        self.fills = 0

    def decide(self, asset, t, open_, close):
        if t != self.last_t:
            self.step += 1
            self.last_t = t
            if self.cool > 0:
                self.cool -= 1
            if self.held:
                self.held_steps += 1
        hist = self.hist.setdefault(asset, [])
        hist.append(close)
        # Resolve the pending order: it filled at this candle's open only
        # when this candle is the very next step after the decision.
        if self.pending and self.pending[1] == asset:
            side, _, pt = self.pending
            if t == pt + STEP_MS:
                self.fills += 1
                if side == "buy":
                    self.held, self.entry_ref, self.peak_ref = asset, open_, open_
                    self.held_steps = 0
                else:
                    self.held, self.cool = None, COOLDOWN
            self.pending = None
        if self.held == asset:
            self.peak_ref = max(self.peak_ref, close)
            mom_fast = close / hist[-FAST - 1] - 1 if len(hist) > FAST else 0.0
            if (close / self.entry_ref - 1 <= -STOP
                    or close / self.peak_ref - 1 <= -TRAIL
                    or mom_fast < -THRESH
                    or self.held_steps >= MAX_HOLD):
                self.pending = ("sell", asset, t)
                return {"action": "sell", "pct": 100}
            return HOLD
        if self.held or self.pending:
            return HOLD
        # Guarantee at least one filled trade before the window ends.
        if self.fills == 0 and ((self.step >= FALLBACK_STEP and asset == "ETH")
                                 or self.step >= FALLBACK_ANY_STEP):
            self.pending = ("buy", asset, t)
            return {"action": "buy", "pct": 20}
        if self.cool > 0 or len(hist) <= SLOW:
            return HOLD
        mom_fast = close / hist[-FAST - 1] - 1
        mom_slow = close / hist[-SLOW - 1] - 1
        if mom_fast <= THRESH or mom_slow <= 0:
            return HOLD
        rets = [math.log(hist[i] / hist[i - 1])
                for i in range(len(hist) - VOL_WINDOW, len(hist))]
        mean = sum(rets) / len(rets)
        vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
        if vol > VOL_CAP:
            return HOLD
        self.pending = ("buy", asset, t)
        return {"action": "buy", "pct": SIZE}


def main():
    bot = Bot()
    out = sys.stdout
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").strip()
        decision = HOLD
        try:
            c = json.loads(line)
            asset, t = c["asset"], c["t"]
            open_, close = int(c["open"]), int(c["close"])
            if isinstance(asset, str) and type(t) is int and open_ > 0 and close > 0:
                decision = bot.decide(asset, t, open_, close)
        except Exception:
            decision = HOLD
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
