#!/usr/bin/env python3
"""chart_atr_stop.py — visual check: where the 2.5×ATR14 stop sits on chart.

Plots daily candles + EMA10/20/50 + the trailing ATR stop line + red X marks
on days the stop WOULD have been hit (next-day low < stop). Also draws the
live RS-VCP signal (entry / SL / T1 / T2) from swing_exp_results.json.

Usage: python3 chart_atr_stop.py            → top 4 signals
       python3 chart_atr_stop.py SYMBOL...  → specific symbols
Output: results/charts/rsvcp_atr_stop_preview.png
"""

import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import yfinance as yf

BG, GRID = "#131722", "#1e222d"
UP, DOWN = "#26a69a", "#ef5350"
C_EMA10, C_EMA20, C_EMA50 = "#2962ff", "#ff9800", "#ab47bc"
C_STOP, C_ENTRY, C_TGT = "#f23645", "#00c853", "#9e9e9e"
ATR_MULT = 2.5

RES = os.path.join(os.path.dirname(__file__), "swing_exp_results.json")


def load_live_signals():
    with open(RES, encoding="utf-8") as f:
        d = json.load(f)
    return {s["symbol"]: s for s in d["signals"]}


def fetch(sym, months=8):
    df = yf.download(f"{sym}.NS", period=f"{months}mo", interval="1d",
                     auto_adjust=False, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.dropna(subset=["Close"])


def draw(ax, df, sym, sig, window=126):
    d = df.tail(window).copy()
    x = np.arange(len(d))
    for i, (_, r) in enumerate(d.iterrows()):
        up = r["Close"] >= r["Open"]
        col = UP if up else DOWN
        ax.plot([i, i], [r["Low"], r["High"]], color=col, lw=0.8, zorder=2)
        ax.add_patch(plt.Rectangle((i - 0.3, min(r["Open"], r["Close"])), 0.6,
                                   max(abs(r["Close"] - r["Open"]), 1e-9),
                                   facecolor=col, edgecolor=col, zorder=3))
    c = d["Close"]
    tr = np.maximum(d["High"] - d["Low"],
                    np.maximum((d["High"] - d["Close"].shift(1)).abs(),
                               (d["Low"] - d["Close"].shift(1)).abs()))
    atr = tr.rolling(14).mean()
    stop = c - ATR_MULT * atr
    hit = (d["Low"].shift(-1) < stop).fillna(False)
    hit_pct = float(hit.tail(120).mean() * 100)

    ax.plot(x, c.ewm(span=10, adjust=False).mean(), color=C_EMA10, lw=1.0, label="EMA10")
    ax.plot(x, c.ewm(span=20, adjust=False).mean(), color=C_EMA20, lw=1.0, label="EMA20")
    ax.plot(x, c.ewm(span=50, adjust=False).mean(), color=C_EMA50, lw=1.0, label="EMA50")
    ax.plot(x, stop, color=C_STOP, lw=1.2, ls="--", label=f"SL {ATR_MULT}×ATR14 (trailing)")
    ax.scatter(x[hit], d["Low"].values[hit] * 0.985, marker="x", color=C_STOP,
               s=28, zorder=5, label=f"SL hit next day ({hit_pct:.0f}% of days)")

    # live signal from the scan
    px, sl = sig["price"], sig["sl"]
    R = px - sl
    t1, t2 = px + 2 * R, px + 3 * R
    last = len(d) - 1
    ax.axhline(sl, color=C_STOP, lw=1.4, ls="-", alpha=0.9)
    ax.axhline(px, color=C_ENTRY, lw=1.2, ls="-", alpha=0.9)
    ax.axhline(t1, color=C_TGT, lw=0.9, ls=":")
    ax.axhline(t2, color=C_TGT, lw=0.9, ls=":")
    ax.text(last + 1, sl, f"SL {sl:g}", color=C_STOP, fontsize=7, va="center", ha="left")
    ax.text(last + 1, px, f"ENTRY {px:g}", color=C_ENTRY, fontsize=7, va="center", ha="left")
    ax.text(last + 1, t1, f"T1 {t1:g}", color=C_TGT, fontsize=7, va="center", ha="left")
    ax.text(last + 1, t2, f"T2 {t2:g}", color=C_TGT, fontsize=7, va="center", ha="left")

    ax.set_facecolor(BG)
    ax.grid(color=GRID, lw=0.5)
    for s_ in ("top", "right"):
        ax.spines[s_].set_visible(False)
    for s_ in ("left", "bottom"):
        ax.spines[s_].set_color(GRID)
    ticks = np.linspace(0, last, 5).astype(int)
    ax.set_xticks(ticks)
    ax.set_xticklabels([d.index[i].strftime("%d %b") for i in ticks], fontsize=7, color="#b2b5be")
    ax.tick_params(axis="y", labelsize=7, colors="#b2b5be")
    rs = sig.get("rs", 0)
    ax.set_title(f"{sym}  •  RS +{rs:g}%  •  ATR stop hit {hit_pct:.0f}% of days (6mo)",
                 fontsize=9, color="#e0e3eb", loc="left")
    ax.set_xlim(-1, last + 14)
    ax.margins(y=0.05)


def main():
    sigs = load_live_signals()
    syms = [s.upper() for s in sys.argv[1:]] or list(sigs.keys())[:4]
    fig, axes = plt.subplots(2, 2, figsize=(16, 10), facecolor=BG)
    for ax, sym in zip(axes.flat, syms):
        try:
            df = fetch(sym)
        except Exception as exc:
            print(f"⚠️ {sym}: {exc}")
            continue
        sig = sigs.get(sym)
        if sig is None:
            print(f"⚠️ {sym}: not in today's signals, skipping")
            continue
        draw(ax, df, sym, sig)
        print(f"✅ {sym}: price {sig['price']} SL {sig['sl']} "
              f"({(sig['price']/sig['sl']-1)*100:.1f}% below)")
    fig.tight_layout()
    out = os.path.join(os.path.dirname(__file__), "results", "charts",
                       "rsvcp_atr_stop_preview.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    fig.savefig(out, dpi=110, facecolor=BG)
    print(f"\n📁 {out}")


if __name__ == "__main__":
    main()
