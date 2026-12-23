# Polymarket Edge Scanner Lite

**A free, open-source, zero-dependency Python scanner for Polymarket that reads the public Gamma and CLOB APIs and flags wide bid/ask spreads, order-book depth imbalances, and NegRisk multi-outcome events whose prices do not add up to 1.00.**

Read-only. No API keys, no wallet, no order execution.

![Polymarket Edge Scanner Lite snapshot](docs/snapshot_chart.png)

## What it checks

1. **Spread dislocations** - pulls the most active markets from the Gamma API (`/markets`, ordered by 24h volume) and ranks them by `bestAsk - bestBid`. Markets whose mid is below 0.05 or above 0.95 are skipped, because a one-tick spread there is meaningless relative to price.
2. **Order-book imbalance** - for the most active markets, reads the CLOB order book (`/book?token_id=...`) and computes
   `imbalance = (bid_depth_usd - ask_depth_usd) / (bid_depth_usd + ask_depth_usd)`
   using only resting orders within +/- 5 cents of the mid. +1 means all nearby depth is on the bid, -1 means all on the ask. Book levels are sorted explicitly, because the API does not return them best-first.
3. **NegRisk parity** - for multi-outcome negative-risk events (`/events`), sums the YES prices of mutually exclusive outcomes. In theory exactly one outcome resolves YES, so the sum should be about 1.00.

### Why the scanner compares mid prices with asks

A NegRisk event can show a YES-price sum well below 1.00 and still not be buyable below 1.00, because the displayed price is a midpoint and you buy at the **ask**. The scanner therefore reports three numbers per event: sum of YES (mid) prices, sum of Gamma best asks, and, for the events it verifies, sum of live CLOB best asks. Events are ranked by how far the **ask** sum is from 1.00.

## Live snapshot

See [`docs/snapshot.md`](docs/snapshot.md) for the full tables and [`docs/sample_output.txt`](docs/sample_output.txt) for terminal output. Snapshot taken **2026-12-23 11:44 UTC** (300 markets + 300 events pulled by 24h volume).

Example from that snapshot (NegRisk parity):

| Event | Legs | Sum YES (mid) | Sum Gamma asks | Sum CLOB asks |
|---|---:|---:|---:|---:|
| Democratic Presidential Nominee 2028 | 61 | 0.9650 | 0.9990 | 0.9990 |
| EPL: 2027 Champion | 20 | 0.9770 | 0.9990 | 0.9990 |
| OpenAI IPO Closing Market Cap | 7 | 0.9555 | 0.9960 | 0.9960 |

The mid-price sums look 2-4.5% below 1.00, but the executable ask sums are 0.996-0.999, i.e. essentially no gap before fees and slippage. Football "Exact Score" events showed mid sums of about 2.0 to 8.9, driven by very wide books on unlikely scores; those are flagged by the spread scan rather than treated as opportunities.

## Quickstart

```bash
git clone https://github.com/kentsmallt/polymarket-edge-scanner-lite.git
cd polymarket-edge-scanner-lite

# Python 3.9+, standard library only
python3 polymarket_edge_lite.py
python3 polymarket_edge_lite.py --limit 300 --books 15 --verify-negrisk 5 --json docs/snapshot.json --md docs/snapshot.md

# chart (needs matplotlib)
pip install matplotlib
python3 make_chart.py docs/snapshot.json docs/snapshot_chart.png
```

Options: `--limit` (markets/events to pull), `--min-vol` (minimum 24h USD volume, default 5000), `--books` (markets to inspect on the CLOB), `--verify-negrisk` (events whose CLOB asks are checked leg by leg), `--top` (rows printed).

## Files

| File | Purpose |
|---|---|
| `polymarket_edge_lite.py` | Scanner (spreads, CLOB imbalance, NegRisk parity), JSON + Markdown export |
| `make_chart.py` | Renders the snapshot chart from the JSON |
| `docs/` | Latest snapshot (JSON, Markdown, chart, terminal output) |

## Lite vs full kit

| | This lite repo (free, MIT) | [Polymarket Edge Kit v1.0](https://nutty230.gumroad.com/l/polymarket-edge-kit) |
|---|---|---|
| Gamma spread scan | Yes | Yes |
| CLOB depth imbalance | Yes | Yes |
| NegRisk parity with CLOB ask verification | Yes | Yes, with CSV export and slippage buffer |
| Smart-money volume-spike / odds-shock monitor | - | Yes |
| Discord / Telegram webhook alerts | - | Yes |
| Fee- and slippage-adjusted fractional Kelly position sizer | - | Yes |
| AI agent skill file (Claude Code / OpenClaw / Cursor) | - | Pro |

Full kit: **[Polymarket Edge Kit v1.0](https://nutty230.gumroad.com/l/polymarket-edge-kit)** (Standard / Pro + AI Agent Skill).

## Related tools

- [PerpPulse](https://kentsmallt.github.io/perppulse/) - live 6-exchange perpetual funding arbitrage & basis scanner ([repo](https://github.com/kentsmallt/perppulse))
- [Adaptive MACD + ADX Multi-Timeframe Scanner (Lite)](https://github.com/kentsmallt/adaptive-macd-adx-mtf)

## Disclaimer

Research and educational use only. Not financial advice. Displayed prices are not guaranteed to be executable; always check depth, fees, resolution rules and local regulations. Prediction markets carry risk of total loss.

## License

MIT
