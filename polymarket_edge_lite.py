#!/usr/bin/env python3
"""
polymarket_edge_lite.py - Polymarket mispricing & spread scanner (lite, open source).

Zero third-party dependencies (Python 3.9+ standard library). Read-only public APIs, no keys.

Three scans:
  1. SPREADS   - live Gamma markets ranked by bid/ask spread (spread dislocations),
                 skipping markets pinned near 0 or 1 where spreads are meaningless.
  2. BOOKS     - CLOB order-book depth imbalance for the most active markets:
                 imbalance = (bid_depth_usd - ask_depth_usd) / (bid_depth_usd + ask_depth_usd)
                 within +/- band of the mid price.
  3. NEGRISK   - multi-outcome (negative-risk) events where the YES prices across
                 mutually exclusive outcomes do not sum to ~1.00. Optionally verifies
                 the executable best asks on the CLOB for the top events.

Examples:
    python3 polymarket_edge_lite.py
    python3 polymarket_edge_lite.py --limit 300 --books 15 --verify-negrisk 5
    python3 polymarket_edge_lite.py --json snapshot.json --md snapshot.md
"""
from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

GAMMA = "https://gamma-api.polymarket.com"
CLOB_BOOK = "https://clob.polymarket.com/book"


def http_get_json(url: str, timeout: float = 20.0) -> Any:
    req = urllib.request.Request(url, headers={
        "User-Agent": "curl/8.5.0", "Accept": "application/json, */*", "Accept-Encoding": "gzip, deflate"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 406:  # occasional WAF response to urllib; curl works
            out = subprocess.check_output(["curl", "-sS", "-m", str(int(timeout)), url])
            return json.loads(out.decode("utf-8", errors="replace"))
        raise


def jload(v: Any) -> List[Any]:
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        try:
            x = json.loads(v)
            return x if isinstance(x, list) else []
        except json.JSONDecodeError:
            return []
    return []


def fnum(v: Any) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _paged(path: str, limit: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    offset = 0
    while len(out) < limit:
        n = min(100, limit - len(out))
        q = urllib.parse.urlencode({"active": "true", "closed": "false", "limit": n, "offset": offset,
                                    "order": "volume24hr", "ascending": "false"})
        page = http_get_json(f"{GAMMA}/{path}?{q}")
        if not isinstance(page, list) or not page:
            break
        out.extend(page)
        offset += len(page)
        if len(page) < n:
            break
    return out


def fetch_book(token_id: str) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]]]:
    """Return (bids, asks): bids sorted high->low, asks sorted low->high."""
    b = http_get_json(f"{CLOB_BOOK}?token_id={urllib.parse.quote(token_id)}", timeout=10)

    def parse(side: str) -> List[Tuple[float, float]]:
        res = []
        for x in b.get(side) or []:
            p, s = fnum(x.get("price")), fnum(x.get("size"))
            if p is not None and s is not None and s > 0:
                res.append((p, s))
        return res
    return sorted(parse("bids"), key=lambda t: -t[0]), sorted(parse("asks"), key=lambda t: t[0])


def market_url(m: Dict[str, Any]) -> str:
    evs = m.get("events") or []
    if evs and evs[0].get("slug"):
        return f"https://polymarket.com/event/{evs[0]['slug']}"
    return f"https://polymarket.com/market/{m.get('slug', '')}"


def scan_spreads(markets: List[Dict[str, Any]], min_vol: float, lo: float = 0.05, hi: float = 0.95) -> List[Dict[str, Any]]:
    rows = []
    for m in markets:
        bid, ask = fnum(m.get("bestBid")), fnum(m.get("bestAsk"))
        vol = fnum(m.get("volume24hr")) or 0.0
        if bid is None or ask is None or vol < min_vol or not m.get("enableOrderBook", True):
            continue
        mid = (bid + ask) / 2.0
        if not (lo <= mid <= hi) or ask < bid:
            continue
        spread = ask - bid
        rows.append({
            "question": str(m.get("question", ""))[:70],
            "best_bid": bid, "best_ask": ask, "mid": round(mid, 4),
            "spread": round(spread, 4),
            "spread_pct_of_mid": round(100.0 * spread / mid, 2) if mid > 0 else None,
            "volume_24h": round(vol, 0),
            "liquidity": round(fnum(m.get("liquidityNum")) or 0.0, 0),
            "change_24h": fnum(m.get("oneDayPriceChange")),
            "yes_token": (jload(m.get("clobTokenIds")) or [""])[0],
            "url": market_url(m),
        })
    rows.sort(key=lambda r: (-r["spread"], -r["volume_24h"]))
    return rows


def scan_books(spread_rows: List[Dict[str, Any]], n: int, band: float = 0.05) -> List[Dict[str, Any]]:
    top = sorted(spread_rows, key=lambda r: -r["volume_24h"])[:n]
    out = []
    for r in top:
        if not r["yes_token"]:
            continue
        try:
            bids, asks = fetch_book(r["yes_token"])
        except Exception:
            continue
        if not bids or not asks:
            continue
        bb, ba = bids[0][0], asks[0][0]
        mid = (bb + ba) / 2.0
        bid_usd = sum(p * s for p, s in bids if p >= mid - band)
        ask_usd = sum(p * s for p, s in asks if p <= mid + band)
        tot = bid_usd + ask_usd
        out.append({
            "question": r["question"], "best_bid": bb, "best_ask": ba,
            "clob_spread": round(ba - bb, 4), "mid": round(mid, 4),
            "bid_depth_usd": round(bid_usd, 0), "ask_depth_usd": round(ask_usd, 0),
            "imbalance": round((bid_usd - ask_usd) / tot, 3) if tot > 0 else None,
            "volume_24h": r["volume_24h"], "url": r["url"],
        })
        time.sleep(0.05)
    out.sort(key=lambda x: -abs(x["imbalance"] or 0))
    return out


def scan_negrisk(events: List[Dict[str, Any]], min_vol: float, verify_top: int = 0) -> List[Dict[str, Any]]:
    rows = []
    for ev in events:
        if not ev.get("negRisk"):
            continue
        vol = fnum(ev.get("volume24hr")) or 0.0
        if vol < min_vol:
            continue
        legs = []
        ok = True
        for m in ev.get("markets") or []:
            if not (m.get("active") and not m.get("closed")):
                continue
            prices, toks = jload(m.get("outcomePrices")), jload(m.get("clobTokenIds"))
            p = fnum(prices[0]) if prices else None
            if p is None or not toks:
                ok = False
                break
            legs.append({"name": m.get("groupItemTitle") or m.get("question"), "yes": p,
                         "ask": fnum(m.get("bestAsk")), "token": str(toks[0])})
        if not ok or len(legs) < 3:
            continue
        s_yes = sum(l["yes"] for l in legs)
        rows.append({
            "event": str(ev.get("title", ""))[:70], "legs": len(legs),
            "sum_yes": round(s_yes, 4), "deviation": round(s_yes - 1.0, 4),
            "sum_gamma_asks": round(sum(l["ask"] for l in legs), 4) if all(l["ask"] is not None for l in legs) else None,
            "sum_clob_asks": None, "volume_24h": round(vol, 0),
            "url": f"https://polymarket.com/event/{ev.get('slug', '')}",
            "_legs": legs,
        })
    # Rank by distance of the sum of best ASKS from 1.00 (executable side), not by stale mid prices.
    def ask_gap(r: Dict[str, Any]) -> float:
        base = r["sum_gamma_asks"] if r["sum_gamma_asks"] is not None else r["sum_yes"]
        return abs(base - 1.0)
    rows.sort(key=ask_gap)
    # Verify CLOB asks for the events whose ask-sum is closest to / below 1, plus the ones furthest above.
    verify_idx = list(range(min(verify_top, len(rows))))
    if verify_top and len(rows) > verify_top:
        verify_idx += [len(rows) - 1 - k for k in range(min(2, len(rows) - verify_top))]
    for r in [rows[i] for i in verify_idx]:
        asks = []
        for l in r["_legs"]:
            try:
                _, a = fetch_book(l["token"])
                if a:
                    asks.append(a[0][0])
            except Exception:
                pass
            time.sleep(0.05)
        if len(asks) == len(r["_legs"]):
            r["sum_clob_asks"] = round(sum(asks), 4)
    for r in rows:
        r.pop("_legs", None)
    return rows


def fmt(v: Any, nd: int = 3) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def to_markdown(snap: Dict[str, Any], top: int = 10) -> str:
    L = [f"# Polymarket Edge Scanner Lite - live snapshot ({snap['scanned_at_utc']})", ""]
    L += ["## Widest bid/ask spreads (mid between 0.05 and 0.95)", "",
          "| Spread | Bid | Ask | Mid | Spread % of mid | 24h Vol | Market |", "|---:|---:|---:|---:|---:|---:|---|"]
    for r in snap["spreads"][:top]:
        L.append(f"| {r['spread']:.3f} | {r['best_bid']:.3f} | {r['best_ask']:.3f} | {r['mid']:.3f} | "
                 f"{fmt(r['spread_pct_of_mid'], 1)}% | ${r['volume_24h']:,.0f} | [{r['question']}]({r['url']}) |")
    L += ["", "## CLOB order-book depth imbalance (most active markets, +/-5c around mid)", "",
          "| Imbalance | CLOB bid | CLOB ask | Bid depth $ | Ask depth $ | 24h Vol | Market |",
          "|---:|---:|---:|---:|---:|---:|---|"]
    for r in snap["books"][:top]:
        L.append(f"| {fmt(r['imbalance'])} | {r['best_bid']:.3f} | {r['best_ask']:.3f} | ${r['bid_depth_usd']:,.0f} | "
                 f"${r['ask_depth_usd']:,.0f} | ${r['volume_24h']:,.0f} | [{r['question']}]({r['url']}) |")
    L += ["", "## NegRisk multi-outcome parity (sum of YES prices vs 1.00)", "",
          "| Legs | Sum YES | Deviation | Sum Gamma asks | Sum CLOB asks | 24h Vol | Event |",
          "|---:|---:|---:|---:|---:|---:|---|"]
    for r in snap["negrisk"][:top]:
        L.append(f"| {r['legs']} | {r['sum_yes']:.4f} | {r['deviation']:+.4f} | {fmt(r['sum_gamma_asks'], 4)} | "
                 f"{fmt(r['sum_clob_asks'], 4)} | ${r['volume_24h']:,.0f} | [{r['event']}]({r['url']}) |")
    L += ["", "_Read-only scan of public Polymarket APIs. Displayed prices are not guaranteed executable; "
          "check depth, fees and resolution rules. Research/educational use only._", ""]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Polymarket mispricing & spread scanner (lite)")
    p.add_argument("--limit", type=int, default=200, help="markets/events to pull by 24h volume")
    p.add_argument("--min-vol", type=float, default=5000, help="minimum 24h volume in USD")
    p.add_argument("--books", type=int, default=12, help="how many top-volume markets to inspect on the CLOB")
    p.add_argument("--verify-negrisk", type=int, default=3, help="verify CLOB best asks for top N NegRisk events")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--json", dest="json_out")
    p.add_argument("--md", dest="md_out")
    a = p.parse_args()
    try:
        markets = _paged("markets", a.limit)
        events = _paged("events", a.limit)
    except Exception as exc:
        print(f"[error] Polymarket API: {exc}", file=sys.stderr)
        return 1
    spreads = scan_spreads(markets, a.min_vol)
    books = scan_books(spreads, a.books)
    negrisk = scan_negrisk(events, a.min_vol, a.verify_negrisk)
    snap = {
        "scanned_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "markets_pulled": len(markets), "events_pulled": len(events),
        "spreads": spreads, "books": books, "negrisk": negrisk,
    }
    print(f"Polymarket Edge Scanner Lite | {snap['scanned_at_utc']} | markets={len(markets)} events={len(events)}")
    print(f"\n[1] Widest spreads (eligible markets: {len(spreads)})")
    print(f"{'spread':>6} {'bid':>6} {'ask':>6} {'spr%mid':>8} {'24h vol':>12}  market")
    for r in spreads[:a.top]:
        print(f"{r['spread']:>6.3f} {r['best_bid']:>6.3f} {r['best_ask']:>6.3f} {fmt(r['spread_pct_of_mid'],1):>8} "
              f"{r['volume_24h']:>12,.0f}  {r['question'][:60]}")
    print(f"\n[2] CLOB depth imbalance (+/-5c of mid; inspected {len(books)})")
    print(f"{'imbal':>6} {'bid':>6} {'ask':>6} {'bid$':>10} {'ask$':>10}  market")
    for r in books[:a.top]:
        print(f"{fmt(r['imbalance']):>6} {r['best_bid']:>6.3f} {r['best_ask']:>6.3f} {r['bid_depth_usd']:>10,.0f} "
              f"{r['ask_depth_usd']:>10,.0f}  {r['question'][:60]}")
    print(f"\n[3] NegRisk parity (events: {len(negrisk)})")
    print(f"{'legs':>4} {'sumYES':>7} {'dev':>8} {'gAsks':>7} {'clobAsks':>8} {'24h vol':>12}  event")
    for r in negrisk[:a.top]:
        print(f"{r['legs']:>4} {r['sum_yes']:>7.4f} {r['deviation']:>+8.4f} {fmt(r['sum_gamma_asks'],4):>7} "
              f"{fmt(r['sum_clob_asks'],4):>8} {r['volume_24h']:>12,.0f}  {r['event'][:55]}")
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as f:
            json.dump(snap, f, indent=2)
    if a.md_out:
        with open(a.md_out, "w", encoding="utf-8") as f:
            f.write(to_markdown(snap, a.top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
