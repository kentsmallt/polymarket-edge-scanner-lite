#!/usr/bin/env python3
"""
make_chart.py - Render a snapshot chart from a polymarket_edge_lite.py JSON snapshot.

Usage:
    python3 polymarket_edge_lite.py --json docs/snapshot.json --md docs/snapshot.md
    python3 make_chart.py docs/snapshot.json docs/snapshot_chart.png

Requires matplotlib (pip install matplotlib). The scanner itself is stdlib-only.
"""
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

src = sys.argv[1] if len(sys.argv) > 1 else "docs/snapshot.json"
out = sys.argv[2] if len(sys.argv) > 2 else "docs/snapshot_chart.png"
snap = json.load(open(src, encoding="utf-8"))

BG, FG, GRID = "#0f1420", "#e6edf3", "#21262d"
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6.5))
fig.patch.set_facecolor(BG)
for ax in (ax1, ax2):
    ax.set_facecolor(BG)
    ax.tick_params(colors="#c9d1d9", labelsize=8)
    for sp in ax.spines.values():
        sp.set_color("#30363d")
    ax.grid(color=GRID, linewidth=0.6)

books = snap["books"][::-1]
labels = [b["question"][:42] for b in books]
vals = [b["imbalance"] or 0 for b in books]
ax1.barh(labels, vals, color=["#3fb950" if v > 0 else "#f85149" for v in vals])
ax1.axvline(0, color="#8b949e", lw=0.8)
ax1.set_xlim(-1, 1)
ax1.set_title("CLOB depth imbalance (+/-5c of mid)\ngreen = more bid depth, red = more ask depth", color=FG, fontsize=11)
ax1.set_xlabel("imbalance", color="#c9d1d9")

nr = [r for r in snap["negrisk"] if r["sum_gamma_asks"] is not None]
nr = sorted(nr, key=lambda r: r["sum_yes"])[:25]
labels = [r["event"][:42] for r in nr][::-1]
ys = list(range(len(nr)))
ax2.scatter([r["sum_yes"] for r in nr][::-1], ys, color="#58a6ff", label="sum of YES (mid) prices", zorder=3)
ax2.scatter([r["sum_gamma_asks"] for r in nr][::-1], ys, color="#f0883e", marker="D", label="sum of best asks", zorder=3)
for y, r in zip(ys, nr[::-1]):
    ax2.plot([r["sum_yes"], r["sum_gamma_asks"]], [y, y], color="#8b949e", lw=0.7, zorder=2)
ax2.axvline(1.0, color="#d29922", lw=1.0, ls="--", label="1.00 parity")
ax2.set_yticks(ys)
ax2.set_yticklabels(labels)
ax2.set_xscale("log")
ax2.set_title("NegRisk events: mid-price sum vs executable ask sum\n(25 lowest mid sums; log scale)", color=FG, fontsize=11)
ax2.legend(fontsize=8, facecolor="#161b22", labelcolor="#c9d1d9", loc="lower right")

fig.suptitle(f"Polymarket Edge Scanner Lite - live snapshot {snap['scanned_at_utc']}  |  "
             f"{snap['markets_pulled']} markets, {snap['events_pulled']} events", color=FG, fontsize=12)
fig.tight_layout()
fig.savefig(out, dpi=110, facecolor=BG)
print("saved", out)
