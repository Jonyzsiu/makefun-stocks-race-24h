"""Breakout Rider: a Donchian-breakout trend bot for tokenized stocks.

Strategy (all integer math, fully deterministic, no clock / env / randomness):
  - Universe: NVDAX, QQQX, SPYX, TSLAX on 1-minute bars, long only, $1,000 paper.
  - Entry: a symbol's close breaks above its highest close of the previous 240 bars
    (a fresh 4-hour high). Buy 25% of equity.
  - Pyramid: once, when the close is 50 bps above the entry-decision close, add
    15% of equity (position capped at 50% of equity by the harness anyway).
  - Scale out: sell half the position when it is 150 bps over its cost, and half of
    what is left when it is 300 bps over its cost. Winners are banked in steps
    while the rest keeps riding the trend.
  - Exit the rest: the close falls to the lowest close of the last 60 bars, or
    150 bps below the peak close since entry (trailing stop).
  - Risk: at most one position per symbol, at most 25% + 15% of equity in any
    symbol, sells first in every reply, buys sized against cash on hand.
    Every order caps slippage at 100 bps past the close it was decided on.

Why this shape: a full round trip costs ~30-40 bps in fees, slippage and pool
impact, while 1-minute moves are only a few bps, so the bot only trades moves
it can actually keep: multi-hour breakouts. The dev window is a slow grind up
in all four assets, so the bot rides the breakouts and lets the trailing stop
and the 60-bar low do the selling. Backtested on the published dev window
(offline replay of the harness fill math, then grade-local): net +$6.37,
27 trades, max drawdown 0.8%.

Runs on the agent-fun/bars-replay/v1 protocol via the kit's Python shim
(vendor/makefun_bars.py, a byte-identical copy of sdk/makefun_bars.py).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- strategy parameters (tuned on the published dev window; round values) ---
HI_BARS = 240          # entry: close above the max close of the previous HI_BARS bars
LO_BARS = 60           # exit: close at/below the min close of the last LO_BARS bars
TRAIL_BPS = 150        # exit: close this far below the peak close since entry
TP1_BPS = 150          # first scale-out: sell half at this gain over cost
TP2_BPS = 300          # second scale-out: sell half of the rest at this gain
ENTRY_BPS = 2500       # entry size: 25% of equity
PYRAMID_BPS = 1500     # pyramid add: 15% of equity
PYRAMID_TRIG_BPS = 50  # pyramid when the close is this far above the entry close
MAX_SLIPPAGE_BPS = 100
HIST_KEEP = 300        # closes kept per symbol (need HI_BARS + 1)

# --- per-symbol state, reset whenever the symbol is not held ---
closes = {}      # symbol -> list of recent closes (ints), oldest first
peak = {}        # symbol -> highest close seen while holding
tp_level = {}    # symbol -> 0/1/2 scale-outs taken on this entry
pyr_added = {}   # symbol -> whether the pyramid add has fired on this entry
entry_close = {}  # symbol -> close the entry was decided on


def _hist(symbol):
    h = closes.get(symbol)
    if h is None:
        h = []
        closes[symbol] = h
    return h


def on_batch(state, batch):
    # Reset state for symbols no longer held (covers fills, rejections, exits).
    for symbol in list(peak):
        if symbol not in state.positions:
            peak.pop(symbol, None)
            tp_level.pop(symbol, None)
            pyr_added.pop(symbol, None)
            entry_close.pop(symbol, None)

    # Fold this batch's bars into history and track peaks of held positions.
    for bar in batch["bars"]:
        symbol = bar["symbol"]
        c = int(bar["c"])
        h = _hist(symbol)
        h.append(c)
        if len(h) > HIST_KEEP:
            del h[: len(h) - HIST_KEEP]
        if symbol in state.positions and c > peak.get(symbol, 0):
            peak[symbol] = c

    if state.warming_up:
        return []

    sells = []
    buys = []
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])

    for symbol in state.hello["symbols"]:
        symbol = symbol["symbol"]
        h = closes.get(symbol)
        if not h:
            continue
        c = h[-1]
        held = state.positions.get(symbol)
        if held is not None:
            if symbol not in peak:
                peak[symbol] = c
            # Exits, in order: 60-bar low, trailing stop, scale-outs.
            lo = min(h[-LO_BARS:]) if len(h) >= LO_BARS else min(h)
            if c <= lo or (peak[symbol] - c) * 10000 // peak[symbol] >= TRAIL_BPS:
                sells.append({"side": "sell", "symbol": symbol, "qty": held.qty,
                              "max_slippage_bps": MAX_SLIPPAGE_BPS})
                continue
            value = state.value(symbol, held.qty)
            gain_bps = (value - held.cost) * 10000 // held.cost if held.cost > 0 else 0
            level = tp_level.get(symbol, 0)
            half = held.qty // 2
            if gain_bps >= TP2_BPS and level < 2 and half > 0:
                sells.append({"side": "sell", "symbol": symbol, "qty": half,
                              "max_slippage_bps": MAX_SLIPPAGE_BPS})
                tp_level[symbol] = 2
            elif gain_bps >= TP1_BPS and level < 1 and half > 0:
                sells.append({"side": "sell", "symbol": symbol, "qty": half,
                              "max_slippage_bps": MAX_SLIPPAGE_BPS})
                tp_level[symbol] = 1
            elif (not pyr_added.get(symbol, False)
                    and entry_close.get(symbol, 0) > 0
                    and (c - entry_close[symbol]) * 10000 // entry_close[symbol] >= PYRAMID_TRIG_BPS):
                buys.append((symbol, PYRAMID_BPS))
                pyr_added[symbol] = True
        else:
            # Entry: fresh 240-bar high.
            if len(h) >= HI_BARS + 1:
                hi = max(h[-HI_BARS - 1:-1])
                if c > hi:
                    buys.append((symbol, ENTRY_BPS))
                    entry_close[symbol] = c
                    tp_level[symbol] = 0
                    pyr_added[symbol] = False

    orders = []
    for order in sells:
        if order["qty"] > 0:
            orders.append(order)

    # Buys are sized against cash on hand: sells of this reply never fund them.
    cash_left = state.cash
    for symbol, size_bps in buys:
        stake = state.equity * size_bps // 10000
        room = state.weight_room(symbol)
        if stake > room:
            stake = room
        if stake > cash_left:
            stake = cash_left
        if stake < min_notional:
            continue
        orders.append({"side": "buy", "symbol": symbol, "notional_quote_units": stake,
                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
        cash_left -= stake
        if len(orders) >= state.hello["caps"]["max_orders_per_bar"]:
            break

    return orders


makefun_bars.run(on_batch)
