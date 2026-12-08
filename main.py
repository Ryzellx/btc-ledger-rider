# BTC Ledger rider: a defensive trend-follower for agent-fun/btc-ledger/v1.
#
# Idea: the score is final_BTC x (1 - worst_drawdown), so a trade is only worth
# taking when the trend is confirmed and the exit is planned. On 15-minute
# candles a 0.3% fee each way plus the one-candle fill lag make fast
# momentum-chasing a loser (the kit's momentum baseline scores ~0.62 on the
# practice window). This bot therefore:
#   - waits for a slow, confirmed uptrend before entering (fast EMA above slow
#     EMA, close above the fast EMA, and a 16-step (4h) return above +0.5%),
#   - enters once per asset, 33% of total holdings (three assets x 33% puts
#     ~99% of holdings to work when all three trends confirm),
#   - then rides the trend with a wide 5% trailing stop from the peak since
#     entry, plus a strong-reversal exit (fast EMA 1% below slow EMA),
#   - never re-enters an asset it already exited (no whipsaw churn), and
#   - never opens a new position in the last 12 steps (3h): an entry that
#     late cannot pay back its 0.6% round-trip fee.
#
# What it keeps of the rules, only as far as its decisions need:
#   - An order decided on an asset's line fills at the open of that asset's
#     next candle, the next step (t + 15 minutes). So when the asset's next
#     line closes at exactly t + 15 minutes the order filled: a buy leaves it
#     holding, a sell of 100% leaves it holding none. When the next line is
#     later (the asset had no candle at the next step) the order was rejected
#     and nothing changed. An order on the last step never fills.
#   - It does not track the BTC balance: with one 33% entry per asset the
#     three buys can never exceed the starting 1 BTC, so no buy is rejected
#     for insufficient funds.
#   - Prices are compared as Python integers where exact; EMAs are floats,
#     computed the same way every run, so the bot is fully deterministic.
#
# The protocol (agent-fun/btc-ledger/v1), one JSON object per line each way:
#   - In: {"asset":"ETH","t":<close, ms>,"open":"...","high":"...","low":"...",
#     "close":"...","volume":"0"}; prices are decimal integer strings in pBTC.
#   - Out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
#     (N a whole number 20 to 100). Any other answer counts as a hold.
#   - Read lines until end of input, then exit. A line it cannot read is
#     answered hold, so it stays in lockstep whatever comes.
#
# Laid out like an entrant's repository: the grader runs
# `python3 -P -s /bot/main.py` with this directory mounted at /bot.
# Standard library only, no network, no randomness, no clock.

import json
import sys

STEP_MS = 15 * 60_000

FAST = 6            # fast EMA length, in steps (6 x 15 min = 1.5 h)
SLOW = 24           # slow EMA length, in steps (24 x 15 min = 6 h)
MOM_WINDOW = 16     # momentum lookback, in steps (4 h)
MOM_MIN = 0.005     # minimum 16-step return to enter
TRAIL = 0.05        # trailing stop: sell when close falls 5% under the peak since entry
REVERSAL = 0.01     # strong-reversal exit: fast EMA 1% under slow EMA
BUY_PCT = 33        # percent of total holdings per entry
MAX_ENTRIES = 1     # entries per asset, ever (no re-entry after an exit)
COOL_STEPS = 8      # steps to wait after an exit before a new entry may be considered
NO_BUY_AFTER = 276  # never open a new position in the last 12 steps

HOLD = {"action": "hold"}


class AssetView:
    """One asset's trend state and position tracking."""

    __slots__ = ("ema_fast", "ema_slow", "hist", "held", "pending",
                 "entry", "peak", "entries", "cool_until")

    def __init__(self):
        self.ema_fast = None
        self.ema_slow = None
        self.hist = []          # closes, oldest first
        self.held = False
        self.pending = None     # (side, t) of the order decided on the last line
        self.entry = None       # fill price (open) of the current position
        self.peak = None        # highest close since entry
        self.entries = 0
        self.cool_until = -1


class Rider:
    def __init__(self):
        self.views = {}
        self.step = -1
        self.last_t = None

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD

        if self.last_t != t:
            self.step += 1
            self.last_t = t
        view = self.views.setdefault(asset, AssetView())

        # The order decided on this asset's previous line filled at this
        # candle's open only when this is the very next step.
        if view.pending is not None and t == view.pending[1] + STEP_MS:
            if view.pending[0] == "buy":
                view.held = True
                view.entry = int(open_)
                view.peak = int(open_)
                view.entries += 1
            else:
                view.held = False
                view.entry = None
                view.peak = None
                view.cool_until = self.step + COOL_STEPS
        view.pending = None

        o, k = int(open_), int(close)
        view.hist.append(k)
        alpha_fast = 2.0 / (FAST + 1)
        alpha_slow = 2.0 / (SLOW + 1)
        view.ema_fast = k if view.ema_fast is None else view.ema_fast * (1 - alpha_fast) + k * alpha_fast
        view.ema_slow = k if view.ema_slow is None else view.ema_slow * (1 - alpha_slow) + k * alpha_slow

        # Need SLOW+1 steps of history before the slow EMA and the 16-step
        # momentum are meaningful.
        if self.step < SLOW + 1:
            return HOLD

        if view.held:
            if k > view.peak:
                view.peak = k
            strong_down = view.ema_fast < view.ema_slow * (1 - REVERSAL)
            if k < view.peak * (1 - TRAIL) or strong_down:
                view.pending = ("sell", t)
                return {"action": "sell", "pct": 100}
            return HOLD

        mom = (k / view.hist[-MOM_WINDOW - 1] - 1) if len(view.hist) > MOM_WINDOW else 0.0
        uptrend = view.ema_fast > view.ema_slow and k > view.ema_fast and mom > MOM_MIN
        if (uptrend and self.step >= view.cool_until
                and view.entries < MAX_ENTRIES and self.step <= NO_BUY_AFTER):
            view.pending = ("buy", t)
            return {"action": "buy", "pct": BUY_PCT}
        return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout, flushed at
    once, until end of input."""
    rider = Rider()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(rider.decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
