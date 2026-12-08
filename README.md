# BTC Ledger — selective momentum bot

[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/stji13042004-collab/btc-ledger-makefun/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/stji13042004-collab/btc-ledger-makefun/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entry for the make.fun bounty **BTC Ledger: Trade 14 Assets, Keep the Most
BTC** (`u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`): a bot
that starts with 1 BTC of paper money, trades ETH, SOL and RAY against BTC
on 15-minute candles over 288 steps, pays a 0.3% fee per trade, and is
scored on final BTC × (1 − worst drawdown).

`main.py` (Python 3.13, standard library only, deterministic, no network)
reads one JSON candle per line on stdin and answers one JSON decision per
line: `{"action":"hold"}`, `{"action":"buy","pct":N}` or
`{"action":"sell","pct":N}`.

The strategy trades rarely and small: at most one 30%-of-holdings position,
entered only on strong multi-horizon momentum under a volatility cap,
exited on a 2% stop-loss / trailing stop / momentum reversal, with a late
fallback trade that guarantees the one-filled-trade bar. See
[STRATEGY.md](STRATEGY.md) for the full rules and backtest numbers, and
`backtest.py` for the exact-integer local simulator used to choose them.

MIT licensed; see [LICENSE](LICENSE).
