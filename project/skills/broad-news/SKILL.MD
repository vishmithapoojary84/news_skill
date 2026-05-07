---
name: india-market-news-intelligence
description: High-coverage Indian stock market news engine. Queries every major NSE/BSE stock individually plus broad market signals to generate 400-600 unique articles per run. Removes noise and duplicates, applies session-aware staleness tagging, and outputs the full article feed for downstream catalyst and trade analysis. Use when the user needs complete market-wide news coverage across all Indian stocks, sectors, and indices.
---

# India Market News Intelligence Engine

## Overview

This is a **full-market scanning system** for Indian equities.

It captures ALL active market signals by querying every major stock individually — not by broad sector buckets.

The goal is:

> "Capture every meaningful market-moving signal across the Indian stock market right now."

---

## Why Per-Stock Queries (Not Sector Buckets)

Google News RSS returns a maximum of ~10 results per query. Broad queries like `"banking sector India news"` return the same top 10 headlines regardless of how many times you query it in different ways. Deduplication then collapses 36 broad queries into just 10–20 unique articles.

**The correct approach:**
- Query every stock individually: `"HDFC Bank stock news"`, `"Infosys stock news"` etc.
- 200 stocks × 10 results = 2,000 raw entries
- After dedup: 400–600 genuinely unique articles
- That is real full-market coverage

---

## Prerequisites

- **Tool:** `india_market_scanner.py`
- Each article returned MUST include:
  - Published date (human-readable age)
  - Source link
  - Staleness tag based on current IST market session

---

## Core Principle

This is NOT a "top headlines" system.

This is a:
> **FULL MARKET SCANNER**

- Query every stock individually
- Do NOT limit output count
- Do NOT compress or summarize across articles
- Return ALL valid signals for downstream processing

---

## Query Architecture

### Layer 1: Per-Stock Queries (~200 queries)

One query per stock for every major NSE/BSE listed stock:

```
"{Stock Name} stock news"
```

Covers:
- All Nifty 50 constituents
- All Nifty Next 50 constituents
- High-volume midcaps (Dixon, Kaynes, Tata Elxsi, Coforge etc.)
- Sectoral leaders in IT, banking, pharma, auto, energy, realty, defence
- New-age listings (Zomato, Paytm, Nykaa, Delhivery etc.)

### Layer 2: Broad Market Queries (~20 queries)

Catch signals that individual stock queries miss:

```
Index:   "Nifty 50 news today", "Bank Nifty news today", "Sensex news today"
Movers:  "top gainers losers NSE BSE today", "FII DII activity India today"
Policy:  "RBI monetary policy news", "SEBI regulation India news"
Macro:   "crude oil India impact", "US Fed India market", "dollar index India"
```

**Total queries per run: ~220**

---

## Time Window Logic

Global macro events (wars, Fed decisions, oil shocks, sanctions) transmit into Indian markets over 1–2 sessions — slower than stock-specific news. The scanner uses wider windows:

### Waterfall Tiers

| Priority | Window | Stop Condition |
|----------|--------|----------------|
| Tier 1 | Last **6 hours** | >= 30 articles |
| Tier 2 | Last **24 hours** | >= 30 articles |
| Tier 3 | Last **48 hours** | >= 30 articles |
| Tier 4 | Last **7 days** | Any articles |
| Fallback | All available | Return everything |

### Why These Windows

| Window | What it captures |
|--------|-----------------|
| 6h | Intraday breaks, morning earnings, pre-open signals |
| 24h | Full session + overnight carry from global markets |
| 48h | Geopolitical escalation full transmission into Indian flows |
| 7d | Structural regime shifts — sanctions, policy, rate cycles |

### Session-Aware Staleness Tags

Each article is tagged based on the current IST session:

| Session | FRESH | RECENT | DATED | ARCHIVED |
|---------|-------|--------|-------|----------|
| Market Open (09:15–15:30) | < 1h | 1–3h | 3–6h | > 6h |
| Pre-Open (08:00–09:15) | < 2h | 2–6h | 6–12h | > 12h |
| After Hours (15:30–08:00) | < 4h | 4–12h | 12–24h | > 24h |

---

## Workflow

### Step 1: Parallel Fetch

Fire all ~220 queries simultaneously using a thread pool (40 workers).
Expected time: 8–15 seconds for full run.
Expected raw pool: **1,500–2,500 entries**.

### Step 2: Sort

Sort all raw entries newest-first by `published_parsed`.

### Step 3: Deduplicate

Fingerprint = first 60 normalized alphanumeric characters of title.
Keep first (newest) occurrence per fingerprint.
Expected after dedup: **400–600 unique articles**.

### Step 4: Noise Filter

**Discard if:**
- Contains lifestyle/entertainment keywords (cricket, Bollywood, fashion, recipe etc.)
- Contains zero market-relevant terms (stock, share, nifty, RBI, earnings etc.)

**Keep everything else** including:
- Global macro news with Indian market impact (Fed, crude, China, war, DXY)
- Commodity news affecting Indian sectors
- Regulatory news from any country affecting Indian-listed companies

### Step 5: Waterfall Time Filter

Apply tiers from Step "Time Window Logic" above.
Stop at first tier with >= 30 articles.

### Step 6: Output All Articles

Return every article in the active tier bucket — no count cap.
Downstream catalyst analyzer handles prioritization and scoring.

---

## Output Format (Strict)

```
Session : [Session Label]
Time    : [HH:MM IST, DD Mon YYYY]
Tier    : last [Xh]
Queries : [N] parallel
Raw     : [N] → Unique: [N] → Clean: [N] → Final: [N]

  1. [Article Title]  [age]  [STALENESS TAG]
     [1–2 line summary: what happened + which stock/sector/index + direction if clear]
     [Absolute URL]

  2. [Article Title]  [age]  [STALENESS TAG]
     [Summary]
     [URL]

(Continue — no limit)
```

---

## Summary Rules

- 1–2 lines maximum
- Must explain market impact (not just restate headline)
- Must name: stock OR sector OR index
- If impact direction is clear: state it (e.g. "bearish for banking", "bullish for Nifty IT")
- No fluff, no repetition

---

## Fallback

If no articles found after all tiers:

```
1. Market Insight
   No significant market-moving news detected.
   Monitor broader trends and check again at next session open.
```

---

## Non-Negotiable Rules

- DO NOT limit result count
- DO NOT fabricate articles or links
- DO NOT include duplicates
- DO NOT include noise (lifestyle, entertainment, zero financial relevance)
- ALWAYS include published age and staleness tag per article
- ALWAYS include source URL

---

## System Intent

This skill is a **Data Provider Layer**.

It feeds:
- Catalyst Analyzer (`event-driven-catalyst-analyst`)
- Global Macro Transmission Analyzer (`global-macro-india-impact`)
- Trade Decision Engine

It does NOT:
- Rank stocks
- Give buy/sell signals
- Score catalysts

That is the job of downstream skills.

---

## Expected Performance

| Metric | Target |
|--------|--------|
| Queries fired | ~220 parallel |
| Fetch time | 8–15 seconds |
| Raw entries | 1,500–2,500 |
| After dedup | 400–600 |
| After noise filter | 300–500 |
| Final output (6h tier) | 50–200 articles |
| Final output (24h tier) | 200–400 articles |

---

## Final Principle

You are not fetching "top headlines".

You are capturing:

> **Every active market signal that could move any Indian stock, sector, or index right now.**
