"""
Strategy Lab Backtest Engine.
Rules:
- Daily bars, long only, one position at a time, no leverage.
- Signal computed at bar[i] close, executed at bar[i+1] open (zero look-ahead bias).
- Charges computed via /config/charges.json calculator.
- Compares against Buy-and-Hold and Monthly SIP benchmarks.
"""
from datetime import date
import math
from typing import Any

from .charges import calculate_charges


def _compute_sma(closes: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if period <= 0:
        return out
    running = 0.0
    for i, c in enumerate(closes):
        running += c
        if i >= period:
            running -= closes[i - period]
        if i >= period - 1:
            out[i] = running / period
    return out


def _compute_rsi(closes: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if period <= 0 or len(closes) <= period:
        return out
    gains = []
    losses = []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def _rsi_val(ag: float, al: float) -> float:
        if al == 0:
            return 100.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = _rsi_val(avg_gain, avg_loss)
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        g = max(diff, 0.0)
        l = max(-diff, 0.0)
        avg_gain = ((avg_gain * (period - 1)) + g) / period
        avg_loss = ((avg_loss * (period - 1)) + l) / period
        out[i] = _rsi_val(avg_gain, avg_loss)
    return out


def _max_drawdown_pct(equity_values: list[float]) -> float:
    if not equity_values:
        return 0.0
    peak = equity_values[0]
    max_dd = 0.0
    for v in equity_values:
        if v > peak:
            peak = v
        if peak > 0:
            dd = ((peak - v) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd
    return round(max_dd, 2)


def run_backtest(
    bars: list[dict[str, Any]],
    template: str,
    params: dict[str, Any],
    starting_capital: float = 100000.0,
    slippage_pct: float = 0.0,
    include_charges: bool = True,
) -> dict[str, Any]:
    if len(bars) < 5:
        raise ValueError("Need at least 5 daily bars in the selected date range.")
    if starting_capital <= 0:
        raise ValueError("Starting capital must be positive.")

    closes = [float(b["close"]) for b in bars]
    highs = [float(b["high"]) for b in bars]

    # Validate template & precompute indicators
    signals = [0] * len(bars)  # 1 = enter long, -1 = exit long, 0 = hold
    if template == "ma_crossover":
        fast = int(params.get("fast", 5))
        slow = int(params.get("slow", 20))
        if fast < 2 or slow < 3 or fast >= slow:
            raise ValueError("Moving Average Crossover requires 2 <= fast < slow.")
        sma_f = _compute_sma(closes, fast)
        sma_s = _compute_sma(closes, slow)
        for i in range(1, len(bars)):
            if sma_f[i] is not None and sma_s[i] is not None and sma_f[i - 1] is not None and sma_s[i - 1] is not None:
                if sma_f[i] > sma_s[i] and sma_f[i - 1] <= sma_s[i - 1]:
                    signals[i] = 1
                elif sma_f[i] < sma_s[i] and sma_f[i - 1] >= sma_s[i - 1]:
                    signals[i] = -1

    elif template == "rsi_reversion":
        period = int(params.get("period", 14))
        oversold = float(params.get("oversold", 30))
        overbought = float(params.get("overbought", 70))
        if period < 2 or not (0 < oversold < overbought < 100):
            raise ValueError("RSI requires period >= 2 and 0 < oversold < overbought < 100.")
        rsi = _compute_rsi(closes, period)
        for i in range(len(bars)):
            if rsi[i] is not None:
                if rsi[i] < oversold:
                    signals[i] = 1
                elif rsi[i] > overbought:
                    signals[i] = -1

    elif template == "n_day_breakout":
        lookback = int(params.get("lookback", 20))
        if lookback < 2:
            raise ValueError("N-day Breakout requires lookback >= 2.")
        for i in range(lookback, len(bars)):
            prev_high = max(highs[i - lookback : i])
            prev_low = min(float(bars[j]["low"]) for j in range(i - lookback, i))
            if closes[i] > prev_high:
                signals[i] = 1
            elif closes[i] < prev_low:
                signals[i] = -1
    else:
        raise ValueError(f"Unsupported strategy template '{template}'.")

    # Execute signals computed at bar[i] close on bar[i+1] open (NO look-ahead bias)
    cash = float(starting_capital)
    shares = 0
    entry_price = 0.0
    entry_date = ""
    total_charges_paid = 0.0
    days_in_market = 0
    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []

    pending_signal = 0  # signal from previous bar's close
    for i, bar in enumerate(bars):
        open_px = float(bar["open"])
        close_px = float(bar["close"])

        if pending_signal == 1 and shares == 0:
            fill_px = open_px * (1.0 + slippage_pct / 100.0)
            est_qty = int(cash // fill_px)
            while est_qty > 0:
                turnover = est_qty * fill_px
                ch = calculate_charges("BUY", turnover, include_charges=include_charges)["total_charges"]
                if turnover + ch <= cash:
                    cash -= turnover + ch
                    total_charges_paid += ch
                    shares = est_qty
                    entry_price = fill_px
                    entry_date = bar["date"]
                    break
                est_qty -= 1

        elif pending_signal == -1 and shares > 0:
            fill_px = open_px * (1.0 - slippage_pct / 100.0)
            turnover = shares * fill_px
            ch = calculate_charges("SELL", turnover, include_charges=include_charges)["total_charges"]
            cash += turnover - ch
            total_charges_paid += ch
            pnl = (fill_px - entry_price) * shares - ch
            trades.append(
                {
                    "entry_date": entry_date,
                    "exit_date": bar["date"],
                    "qty": shares,
                    "entry_price": round(entry_price, 2),
                    "exit_price": round(fill_px, 2),
                    "charges": round(ch, 2),
                    "pnl": round(pnl, 2),
                }
            )
            shares = 0
            entry_price = 0.0
            entry_date = ""

        if shares > 0:
            days_in_market += 1

        eq = round(cash + shares * close_px, 2)
        equity_curve.append({"date": bar["date"], "value": eq})
        pending_signal = signals[i]

    # Buy-and-Hold benchmark
    bh_start_px = float(bars[0]["open"])
    bh_shares = int(starting_capital // bh_start_px)
    bh_cash = starting_capital - (bh_shares * bh_start_px)
    buy_hold_curve = [
        {"date": b["date"], "value": round(bh_cash + bh_shares * float(b["close"]), 2)}
        for b in bars
    ]

    # Monthly SIP benchmark (divides starting_capital across distinct months in range)
    months = sorted({b["date"][:7] for b in bars})
    sip_tranche = starting_capital / max(1, len(months))
    sip_cash = float(starting_capital)
    sip_shares = 0
    seen_months: set[str] = set()
    sip_curve = []
    for b in bars:
        ym = b["date"][:7]
        if ym not in seen_months:
            seen_months.add(ym)
            qty = int(min(sip_cash, sip_tranche) // float(b["open"]))
            if qty > 0:
                sip_shares += qty
                sip_cash -= qty * float(b["open"])
        sip_curve.append({"date": b["date"], "value": round(sip_cash + sip_shares * float(b["close"]), 2)})

    final_eq = equity_curve[-1]["value"]
    total_ret_pct = round(((final_eq - starting_capital) / starting_capital) * 100.0, 2)
    d0 = date.fromisoformat(bars[0]["date"])
    d1 = date.fromisoformat(bars[-1]["date"])
    years = max((d1 - d0).days / 365.0, 1.0 / 365.0)
    cagr_pct = round((((final_eq / starting_capital) ** (1.0 / years)) - 1.0) * 100.0, 2) if final_eq > 0 else -100.0

    winning = sum(1 for t in trades if t["pnl"] > 0)
    win_rate = round((winning / len(trades)) * 100.0, 2) if trades else 0.0
    time_in_mkt = round((days_in_market / len(bars)) * 100.0, 2)

    warnings = [
        "This result uses past data and says nothing certain about the future."
    ]
    if len(trades) < 10:
        warnings.append("Fewer than 10 trades, too few to learn from.")

    return {
        "equity_curve": equity_curve,
        "buy_hold_curve": buy_hold_curve,
        "sip_curve": sip_curve,
        "trades": trades,
        "metrics": {
            "final_equity": final_eq,
            "total_return_pct": total_ret_pct,
            "cagr_pct": cagr_pct,
            "max_drawdown_pct": _max_drawdown_pct([p["value"] for p in equity_curve]),
            "win_rate_pct": win_rate,
            "num_trades": len(trades),
            "time_in_market_pct": time_in_mkt,
            "total_charges_paid": round(total_charges_paid, 2),
            "buy_hold_return_pct": round(((buy_hold_curve[-1]["value"] - starting_capital) / starting_capital) * 100.0, 2),
            "sip_return_pct": round(((sip_curve[-1]["value"] - starting_capital) / starting_capital) * 100.0, 2),
        },
        "warnings": warnings,
    }
