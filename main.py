"""Long only trend and volatility paper bot for the make.fun solana-bars-1h template.

The bot follows trends, refuses thin or wild bars, sizes each position from its own
ATR stop, and sits in cash when no symbol clears the filter.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

BPS = 10_000
SLIPPAGE_BPS = 80

EMA_FAST = 10
EMA_SLOW = 34
BREAKOUT_BARS = 24
ATR_SPAN = 14
EFFICIENCY_SPAN = 24
ACTIVITY_SPAN = 24

ATR_FLOOR = 0.0045
ATR_CEILING = 0.0300
EFFICIENCY_MIN = 0.15
ACTIVITY_MULT = 1.00

RISK_BPS = 35
STOP_ATR = 1.0
TRAIL_ATR = 1.3
TAKE_ATR = 1.8
MAX_HOLD_BARS = 10
MAX_POSITIONS = 5
MAX_IMPACT_BPS = 45


def _ema(previous, closes, span):
    """An EMA seeded on its first span of closes, then moved 2/(span+1) of the way."""
    if len(closes) < span:
        return None
    if len(closes) == span:
        return sum(closes) / span
    return previous + (2.0 / (span + 1)) * (closes[-1] - previous)


class Series:
    """One symbol's closes, highs, lows, activity and indicators, folded bar by bar."""

    __slots__ = ("closes", "highs", "lows", "activity", "ranges", "fast", "slow", "atr", "gap")

    def __init__(self):
        self.closes = []
        self.highs = []
        self.lows = []
        self.activity = []
        self.ranges = []
        self.fast = None
        self.slow = None
        self.atr = None
        self.gap = None

    def push(self, bar):
        close = float(int(bar["c"]))
        high = float(int(bar["h"]))
        low = float(int(bar["l"]))
        previous = self.closes[-1] if self.closes else close
        self.closes.append(close)
        self.highs.append(high)
        self.lows.append(low)
        volume = bar.get("v")
        if volume in (None, ""):
            self.activity.append((high - low) / close)
        else:
            self.activity.append(float(int(volume)))
        true_range = max(high - low, abs(high - previous), abs(previous - low))
        self.ranges.append(true_range)
        self.fast = _ema(self.fast, self.closes, EMA_FAST)
        self.slow = _ema(self.slow, self.closes, EMA_SLOW)
        self.gap = None if self.fast is None or self.slow is None else self.fast - self.slow
        if len(self.ranges) < ATR_SPAN:
            self.atr = None
        elif len(self.ranges) == ATR_SPAN:
            self.atr = sum(self.ranges) / ATR_SPAN
        else:
            self.atr = (self.atr * (ATR_SPAN - 1) + true_range) / ATR_SPAN

    def ready(self):
        return (
            self.gap is not None
            and self.atr is not None
            and len(self.closes) > max(BREAKOUT_BARS, EFFICIENCY_SPAN, ACTIVITY_SPAN)
        )

    def efficiency(self):
        """Net move over the path it travelled: 1.0 is a straight line, 0 a round trip."""
        window = self.closes[-EFFICIENCY_SPAN - 1:]
        travel = sum(abs(window[i + 1] - window[i]) for i in range(len(window) - 1))
        if travel <= 0.0:
            return 0.0
        return (window[-1] - window[0]) / travel

    def breakout_high(self):
        return max(self.highs[-BREAKOUT_BARS - 1:-1])

    def activity_ratio(self):
        window = self.activity[-ACTIVITY_SPAN - 1:-1]
        mean = sum(window) / len(window)
        if mean <= 0.0:
            return 1.0
        return self.activity[-1] / mean

    def atr_pct(self):
        return self.atr / self.closes[-1]


series = {}
book = {}


def entry_signal(s, symbol=None):
    """Whether the latest bar of a symbol is a trend entry worth taking."""
    if not s.ready():
        return None
    close = s.closes[-1]
    if s.gap <= 0.0 or close <= s.slow:
        return None
    if not ATR_FLOOR <= s.atr_pct() <= ATR_CEILING:
        return None
    if s.efficiency() < EFFICIENCY_MIN:
        return None
    if close <= s.fast and close <= s.breakout_high():
        return None
    if s.activity_ratio() < ACTIVITY_MULT:
        return None
    if close < s.closes[-2]:
        return None
    return s.efficiency()


def stop_and_take(close, atr):
    return close - STOP_ATR * atr, close + TAKE_ATR * atr


def size_buy(state, symbol, atr):
    """Quote units to spend, from the risk budget and every cap the harness sets."""
    close = state.close(symbol)
    if close is None or atr is None or close <= 0:
        return 0
    stop_fraction = (STOP_ATR * atr) / close
    if stop_fraction <= 0.0:
        return 0
    risk_units = state.equity * RISK_BPS // BPS
    notional = int(risk_units / stop_fraction)
    notional = min(notional, state.weight_room(symbol))
    notional = min(notional, state.equity // 8)
    return notional if notional > 0 else 0


def on_batch(state, batch):
    fresh = set()
    for bar in batch["bars"]:
        symbol = bar["symbol"]
        if symbol not in series:
            series[symbol] = Series()
        series[symbol].push(bar)
        fresh.add(symbol)

    if state.warming_up:
        return []

    orders = []
    dropped = []
    for symbol in sorted(book):
        rec = book[symbol]
        held = state.positions.get(symbol)
        if held is None:
            dropped.append(symbol)
            continue
        s = series.get(symbol)
        if s is None or s.atr is None:
            continue
        rec["bars"] += 1
        close = s.closes[-1]
        if close > rec["high"]:
            rec["high"] = close
        trail = rec["high"] - TRAIL_ATR * s.atr
        if trail > rec["stop"]:
            rec["stop"] = trail
        if close <= rec["stop"] or close >= rec["take"] or s.gap < 0.0 or rec["bars"] >= MAX_HOLD_BARS:
            orders.append({"side": "sell", "symbol": symbol, "qty": held.qty, "max_slippage_bps": SLIPPAGE_BPS})
    for symbol in dropped:
        del book[symbol]

    room = MAX_POSITIONS - len(state.positions)
    cash = state.cash
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    candidates = []
    for entry in state.hello["symbols"]:
        symbol = entry["symbol"]
        if room <= 0:
            break
        if symbol in state.positions or symbol not in fresh or symbol in book:
            continue
        s = series.get(symbol)
        if s is None:
            continue
        strength = entry_signal(s)
        if strength is None:
            continue
        candidates.append((strength, symbol))
    candidates.sort(key=lambda pair: (-pair[0], pair[1]))

    for strength, symbol in candidates:
        if room <= 0 or len(orders) >= state.hello["caps"]["max_orders_per_bar"]:
            break
        s = series[symbol]
        notional = size_buy(state, symbol, s.atr)
        if notional > cash:
            notional = cash
        if notional < min_notional:
            continue
        impact = state.impact_bps(symbol, notional)
        if impact is not None and impact > MAX_IMPACT_BPS:
            continue
        orders.append({"side": "buy", "symbol": symbol, "notional_quote_units": notional, "max_slippage_bps": SLIPPAGE_BPS})
        close = s.closes[-1]
        stop, take = stop_and_take(close, s.atr)
        book[symbol] = {"stop": stop, "take": take, "high": close, "bars": 0}
        cash -= notional
        room -= 1

    return orders


def main():
    makefun_bars.run(on_batch)


if __name__ == "__main__":
    main()
