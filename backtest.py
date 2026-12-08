#!/usr/bin/env python3
"""Local exact-integer simulator for the btc-ledger rules + strategy search.

Mirrors RULES.txt: 1 BTC start (pBTC), buy/sell pct of total holdings E,
fills at next candle open, 0.3% fee, final liquidation at latest close,
score = F * (1 - worst drawdown) floored once. Prices are the practice
dataset quoted in BTC exactly as ledger.ts btcQuotedCandle does (floor div).
"""
import gzip, json, math, os, statistics as st

KIT = os.path.expanduser(
    "~/workspace/makefun/kits/btc/u-elha-btc-ledger-trade-14-assets-"
    "keep-the-most-2f05f6c4-kit")
ASSETS = ["ETH", "SOL", "RAY"]
P = 10**12

def load():
    raw = {}
    for a in ["BTC"] + ASSETS:
        with gzip.open(f"{KIT}/dataset/candles/{a}.ndjson.gz", "rt") as f:
            raw[a] = [json.loads(x) for x in f]
    steps = []
    for i, b in enumerate(raw["BTC"]):
        step = {}
        for a in ASSETS:
            c = raw[a][i]
            assert c["t"] == b["t"]
            step[a] = {
                "t": c["t"],
                "o": int(c["o"]) * P // int(b["o"]),
                "c": int(c["c"]) * P // int(b["c"]),
                "h": max(int(c["o"]) * P // int(b["o"]), int(c["c"]) * P // int(b["c"]),
                         int(c["h"]) * P // int(b["l"])),
                "l": min(int(c["o"]) * P // int(b["o"]), int(c["c"]) * P // int(b["c"]),
                         int(c["l"]) * P // int(b["h"])),
            }
        steps.append(step)
    return steps

STEPS = load()

def simulate(decide, steps=STEPS):
    """decide(asset, t, o, h, l, c) -> (action, pct). Returns dict."""
    btc = P
    pos = {a: 0 for a in ASSETS}          # qty in 1e-12 units
    latest = {}                            # asset -> latest close
    pending = []                           # orders decided this step
    trades = 0
    equity = [P]
    def holdings():
        return btc + sum(pos[a] * latest[a] // P for a in ASSETS if a in latest)
    for si, step in enumerate(steps):
        # fill pending orders at this step's opens, in decision order
        for (a, action, pct, spend, qty) in pending:
            if a not in step:
                continue
            op = step[a]["o"]
            if action == "buy":
                q = (spend * 9970 // 10000) * P // op
                if q == 0 or spend > btc:
                    continue
                btc -= spend; pos[a] += q; trades += 1
            else:
                q = min(qty, pos[a])
                if q == 0:
                    continue
                pos[a] -= q
                btc += (q * op // P) * 9970 // 10000
                trades += 1
        pending = []
        for a in ASSETS:
            if a not in step:
                continue
            cd = step[a]
            latest[a] = cd["c"]
            action, pct = decide(a, cd["t"], cd["o"], cd["h"], cd["l"], cd["c"])
            if action not in ("buy", "sell") or not (20 <= pct <= 100):
                continue
            if si == len(steps) - 1:
                continue  # decided on last step: never fills
            E = holdings()
            if action == "buy":
                spend = E * pct // 100
                reserved = sum(o[3] for o in pending if o[1] == "buy")
                if spend > btc - reserved:
                    continue
                pending.append((a, action, pct, spend, 0))
            else:
                qty = (E * pct // 100) * P // cd["c"]
                if qty >= pos[a]:
                    qty = pos[a]
                # subtract qty already queued to sell
                qty -= sum(o[4] for o in pending if o[1] == "sell" and o[0] == a)
                if qty <= 0:
                    continue
                pending.append((a, action, pct, 0, qty))
        equity.append(holdings())
    final = btc
    for a in ASSETS:
        if pos[a] and a in latest:
            final += (pos[a] * latest[a] // P) * 9970 // 10000
    equity.append(final)
    peak, worst = equity[0], (equity[0], equity[0])
    for e in equity:
        peak = max(peak, e)
        if e * worst[1] < worst[0] * peak:
            worst = (e, peak)
    score = final * worst[0] // worst[1]
    return {"score": score / P, "final": final / P,
            "dd": 1 - worst[0] / worst[1], "trades": trades}

# ---------- strategies (bot-view only: candle history, inferred position) ----

def hold_strategy():
    return lambda a, t, o, h, l, c: ("hold", 0)

def momentum_baseline():
    held, pend = {}, {}
    def decide(a, t, o, h, l, c):
        if a in pend and t == pend[a][1] + 900_000:
            held[a] = pend[a][0] == "buy"
        pend.pop(a, None)
        if c > o and not held.get(a):
            pend[a] = ("buy", t); return ("buy", 20)
        if c < o and held.get(a):
            pend[a] = ("sell", t); return ("sell", 100)
        return ("hold", 0)
    return decide

def min_trade(asset="ETH", at_step=286, total=288):
    seen = {a: 0 for a in ASSETS}
    def decide(a, t, o, h, l, c):
        i = seen[a]; seen[a] += 1
        if a == asset and i == at_step:
            return ("buy", 20)
        return ("hold", 0)
    return decide

class Trend:
    """Multi-horizon momentum entry, trailing-stop / reversal exit, one
    position at a time (inferred), fixed pct size."""
    def __init__(self, size=30, fast=8, slow=32, thresh=0.004, stop=0.015,
                 trail=0.02, cooldown=8, assets=ASSETS, max_hold=192,
                 mr_thresh=None, vol_cap=None, exit_mom=None):
        self.size, self.fast, self.slow = size, fast, slow
        self.thresh, self.stop, self.trail = thresh, stop, trail
        self.cooldown, self.assets, self.max_hold = cooldown, assets, max_hold
        self.mr_thresh, self.vol_cap = mr_thresh, vol_cap
        self.exit_mom = thresh if exit_mom is None else exit_mom
        self.hist = {a: [] for a in ASSETS}
        self.held = None          # asset held (inferred after fill)
        self.pending = None       # (side, asset, t, ref_close)
        self.entry_ref = 0
        self.peak_ref = 0
        self.held_steps = 0
        self.cool = 0
        self.step = -1
        self.fills = 0
        self.last_t = None

    def decide(self, a, t, o, h, l, c):
        if t != self.last_t:
            self.step += 1; self.last_t = t
            if self.cool > 0: self.cool -= 1
            if self.held: self.held_steps += 1
        self.hist[a].append(c)
        # resolve pending fill (next step candle exists -> filled at its open)
        if self.pending and self.pending[1] == a:
            side, _, pt, ref = self.pending
            if t == pt + 900_000:
                self.fills += 1
                if side == "buy":
                    self.held, self.entry_ref, self.peak_ref = a, o, o
                    self.held_steps = 0
                else:
                    self.held = None; self.cool = self.cooldown
            self.pending = None
        hist = self.hist[a]
        if self.held == a:
            self.peak_ref = max(self.peak_ref, c)
            drop_from_peak = c / self.peak_ref - 1
            pnl = c / self.entry_ref - 1
            mom_fast = c / hist[-self.fast - 1] - 1 if len(hist) > self.fast else 0
            if (pnl <= -self.stop or drop_from_peak <= -self.trail
                    or mom_fast < -self.exit_mom or self.held_steps >= self.max_hold):
                self.pending = ("sell", a, t, c)
                return ("sell", 100)
            return ("hold", 0)
        if self.held or self.pending or a not in self.assets:
            return ("hold", 0)
        # fallback: guarantee the one-filled-trade bar late in the window
        if self.fills == 0 and ((self.step >= 280 and a == "ETH") or self.step >= 284):
            self.pending = ("buy", a, t, c)
            return ("buy", 20)
        if self.cool > 0:
            return ("hold", 0)
        if len(hist) <= self.slow:
            return ("hold", 0)
        mom_fast = c / hist[-self.fast - 1] - 1
        mom_slow = c / hist[-self.slow - 1] - 1
        rets = [math.log(hist[i] / hist[i-1]) for i in range(len(hist)-32, len(hist))]
        vol = st.pstdev(rets)
        if self.vol_cap and vol > self.vol_cap:
            return ("hold", 0)
        enter = mom_fast > self.thresh and mom_slow > 0
        if self.mr_thresh is not None:
            enter = enter or mom_slow < -self.mr_thresh and mom_fast > 0
        if enter:
            self.pending = ("buy", a, t, c)
            return ("buy", self.size)
        return ("hold", 0)

def run(factory, steps=STEPS):
    return simulate(factory(), steps)

def splits(factory):
    """Walk-forward-ish: score on 3 consecutive 96-step slices (fresh 1 BTC
    each, strategy state reset, but history warmup lost - conservative)."""
    out = []
    for k in range(3):
        out.append(run(factory, STEPS[k*96:(k+1)*96]))
    return out

if __name__ == "__main__":
    for a in ASSETS:
        closes = [s[a]["c"] for s in STEPS]
        rets = [math.log(closes[i]/closes[i-1]) for i in range(1, len(closes))]
        print(a, "3d ret %.2f%%" % ((closes[-1]/closes[0]-1)*100),
              "15m vol %.3f%%" % (st.pstdev(rets)*100),
              "lag1 autocorr %.3f" % (st.correlation(rets[:-1], rets[1:]) if hasattr(st, "correlation") else float("nan")))
    for name, f in [("hold", hold_strategy), ("momentum-baseline", momentum_baseline),
                    ("min-trade ETH@286", lambda: min_trade()),
                    ("trend default", lambda: Trend().decide)]:
        r = run(f)
        print(f"{name:22s} score {r['score']:.6f} final {r['final']:.6f} dd {r['dd']*100:.3f}% trades {r['trades']}")
        print("   splits:", " ".join(f"{s['score']:.4f}({s['trades']}t)" for s in splits(f)))
