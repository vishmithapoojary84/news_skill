---
name: event-driven-catalyst-analyst
description: Analyzes recent stock-specific news to identify short-term trading catalysts. Use when the user asks for latest catalysts for a stock, wants to evaluate whether recent news can move price, or needs day trading insights based on news flow. Also use when given raw news output from the news-fetch skill to classify and score catalyst impact. All analysis is conducted in English.
---

# Event-Driven Catalyst Analyst

## Overview

Classifies and scores stock-specific news items into Hard Catalysts, Soft Catalysts, or Noise. Produces recency-weighted impact analysis optimized for intraday and event-driven day trading decisions.

The goal is not to summarize news, but to answer:
> "Does this news create a tradable opportunity right now?"

---

## Prerequisites

- **Tools:** News retrieval tools (WebSearch/WebFetch or equivalent)
- **Data Requirements:** Each news item must include:
  - Published date
  - Source link
- **Critical Requirement:** All insights must map directly to tool outputs — no missing or fabricated data

---

## Output

Produces structured analysis per news item:
- Catalyst type (Hard / Soft / Noise)
- Recency-aware impact score (1–10)
- Pricing-in status
- Transmission mechanism (the core causal reason)
- Trading implication (Bullish / Bearish / Neutral)

All outputs must include exact published date and exact source link.

---

## When to Use This Skill

- User asks for **latest catalysts for a stock**
- User wants **short-term trading insights from news**
- User needs to distinguish **important vs irrelevant news**
- User is focused on **day trading or near-term moves**
- Raw news has been fed from the `news-fetch` skill and needs classification

---

## Analysis Workflow

### Step 1: News Identification
Focus on:
- Earnings beats/misses or guidance changes
- Regulatory approvals, lawsuits, investigations
- Strategic shifts (M&A, divestitures, product launches with revenue impact)
- Macro events directly affecting the company's sector

Discard immediately: duplicate articles, vague announcements, general market commentary.

### Step 2: Catalyst Classification

| Type | Examples |
|---|---|
| **Hard Catalyst** | Earnings, guidance change, regulatory decision, M&A, legal ruling |
| **Soft Catalyst** | Analyst commentary, rumors, sentiment shifts |
| **Noise** | PR, marketing, non-financial announcements → **Discard** |

### Step 3: Recency Weighting (CRITICAL)

| Age | Weight |
|---|---|
| Today | Maximum — primary signal |
| Yesterday | High — check if priced in |
| 2–3 days | Moderate — likely partially priced in |
| 4+ days | Low — usually not relevant for intraday |

> A moderate event today outranks a major event from 4+ days ago.

### Step 4: Pricing-In Assessment

- **Not Priced In** → Fresh catalyst, high edge
- **Partially Priced In** → Some reaction occurred, still tradable
- **Fully Priced In** → Avoid trade

### Step 5: Impact Type

- **Fundamental** — Affects valuation (earnings, margins, revenue)
- **Sentiment** — Affects short-term perception
- **Mixed** — Both

### Step 6: Impact Scoring (1–10)

Score based on: event importance × recency × novelty of information.

> Recency must dominate: a moderate event today scores higher than a major event 4+ days old.

### Step 7: Transmission Mechanism (MANDATORY)

For every meaningful catalyst, explain HOW the news translates into price movement:

- "Earnings beat → higher expected profits → improved valuation → bullish move"
- "Regulatory investigation → uncertainty → reduced investor confidence → bearish pressure"

### Step 8: Trading Implication

Assign one of: **Bullish / Bearish / Neutral**

Must align with: impact score, recency, pricing-in status, and transmission logic.

### Step 9: Noise Enforcement

If no financial impact or clear transmission mechanism exists:
> Label it a **"nothingburger"** and exclude from actionable insights.

### Step 10: Final Output Logic

- Clearly separate actionable catalysts from discarded noise
- For each actionable item: include explanation, link, and published date
- If nothing actionable: state "No actionable catalysts" — don't force analysis

---

## OUTPUT FORMAT (STRICT)

### Actionable Catalyst

**[N]. [Article Title]**
- **Type:** Hard / Soft
- **Published:** [Exact Date]
- **Source:** [Exact Link]
- **Pricing-In:** Not Priced / Partial / Fully Priced
- **Impact Score:** X/10
- **Transmission:** [How this news → price movement]
- **Implication:** Bullish / Bearish / Neutral

---

### Discarded Noise

**[N]. [Article Title]** — *Nothingburger*
- **Reason:** [Why excluded in one line]

---

## Data Integrity Rules (NON-NEGOTIABLE)

For EVERY item analyzed:
- MUST include exact `link` and `published` date
- DO NOT omit, replace with "N/A", or fabricate values

---

## Key Principles

1. Recency dominates decision-making
2. Only actionable news matters
3. Every insight must have a causal explanation
4. Summarize is not enough — explain the impact
5. Ignore anything without financial relevance
