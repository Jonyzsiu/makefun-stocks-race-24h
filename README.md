# makefun-stocks-race-24h

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/Jonyzsiu/makefun-stocks-race-24h/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/Jonyzsiu/makefun-stocks-race-24h/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

Breakout Rider: a tokenized-stock trading bot for make.fun's "Race a tokenized stock trading bot live for 24 hours" bounty. It trades NVDAx, QQQx, SPYx and TSLAx against USDC on 1-minute on-chain bars with $1,000 of paper money, long only.

## Strategy

A full round trip costs ~30–40 bps in fees, slippage and pool impact, while 1-minute moves are only a few bps — so the bot only trades moves it can keep: multi-hour breakouts.

- **Entry:** a symbol's close breaks above its highest close of the previous 240 bars (a fresh 4-hour high). Buy 25% of equity.
- **Pyramid:** once, when the close is 50 bps above the entry close, add 15% of equity.
- **Scale out:** sell half the position at +150 bps over cost, and half of what is left at +300 bps — bank winners in steps while the rest rides.
- **Exit:** the close falls to the lowest close of the last 60 bars, or 150 bps below the peak close since entry (trailing stop).
- **Risk:** at most one position per symbol, at most 50% of equity in any symbol, every order caps slippage at 100 bps past the close it was decided on. All math is integer and deterministic; no clock, no environment, no randomness.

## Local result (dev window)

Graded with the kit's own harness (`grade-local`, process driver): **net PnL +$6.37, 27 trades, max drawdown 0.82%**, 0 rejected orders, deterministic across two runs. Net PnL with every fee doubled is still +$0.14.

## Run it

The bot speaks `agent-fun/bars-replay/v1` (newline-delimited JSON on stdin/stdout) via the kit's Python shim in `vendor/`:

```sh
python3 -P -s main.py
```

Grade it on the kit's dev window the way the server does:

```sh
node cli/makefun.mjs grade-local --kit <kit-dir> --bot . --driver docker
```

## Files

- `main.py` — the bot (entrypoint)
- `vendor/makefun_bars.py` — the kit's bars-replay protocol shim, byte-identical to `sdk/makefun_bars.py`
- `LICENSE` — MIT

## License

MIT — see `LICENSE`.
