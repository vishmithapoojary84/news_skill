import sys
import feedparser
import urllib.parse
import re
import html
import requests
import time as time_lib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import pytz
import json
import os


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept":          "application/rss+xml, application/xml, text/xml, */*",
    "Accept-Language": "en-IN,en;q=0.9",
    "Referer":         "https://www.google.com/",
}

REQUEST_TIMEOUT  = 8
MAX_SUMMARY_LEN  = 350
MAX_WORKERS      = 50
WATERFALL_TIERS  = [24, 48, 72]
MIN_ARTICLES     = 100
IST              = pytz.timezone("Asia/Kolkata")
BASE_DIR         = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# MASTER STOCK LIST
# ---------------------------------------------------------------------------

STOCK_LIST_PATH = os.path.join(BASE_DIR, "master_stock_list.json")

def load_stocks() -> list:
    if not os.path.exists(STOCK_LIST_PATH):
        return ["Reliance", "HDFC Bank", "Infosys", "ICICI Bank", "TCS"]
    try:
        with open(STOCK_LIST_PATH, 'r') as f:
            data = json.load(f)
            return [item['name'] for item in data]
    except Exception as e:
        print(f"Error loading stocks: {e}")
        return ["Nifty 50"]

STOCKS = load_stocks()

_seen_stocks = set()
STOCKS = [
    s for s in STOCKS
    if not (_seen_stocks.add(s.lower()) or s.lower() in _seen_stocks - {s.lower()})
]


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"

    mins = int(seconds // 60)
    secs = int(seconds % 60)

    if secs == 0:
        return f"{mins}m"

    return f"{mins}m {secs}s"


def get_market_session() -> dict:
    now_ist = datetime.now(IST)
    hhmm    = now_ist.hour * 100 + now_ist.minute

    if 800 <= hhmm < 915:
        session, label, thresholds = (
            "pre_open",
            "Pre-Open | Gap analysis",
            (2, 6, 12)
        )

    elif 915 <= hhmm < 1530:
        session, label, thresholds = (
            "market",
            "MARKET OPEN | Intraday session",
            (1, 3, 6)
        )

    else:
        session, label, thresholds = (
            "after_hours",
            "After Hours | Corporate Desk",
            (4, 12, 24)
        )

    return {
        "session": session,
        "label": label,
        "time_ist": now_ist.strftime("%I:%M %p IST, %d %b %Y"),
        "thresholds": thresholds
    }


def staleness_tag(hours: float, thresholds: tuple) -> str:
    fresh_h, recent_h, dated_h = thresholds

    if hours < fresh_h:
        return "[FRESH]"

    if hours < recent_h:
        return "[RECENT]"

    if hours < dated_h:
        return "[DATED]"

    return "[ARCHIVED]"


def clean_text(raw: str) -> str:
    text = re.sub(r"<.*?>", "", raw)
    text = html.unescape(text)
    return " ".join(text.split()).strip()


def normalize(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]", "", s).lower()


def normalize_loose(s: str) -> str:
    s = s.lower()
    s = re.sub(r"(limited|ltd|inc|corporation|corp|plc|company)", "", s)
    s = re.sub(r"[^a-z0-9]", "", s)
    return s.strip()


def get_published_time(entry) -> datetime:
    pp = getattr(entry, "published_parsed", None)

    if pp:
        try:
            return datetime(*pp[:6])
        except:
            pass

    return datetime.min


def human_age(pub_dt: datetime) -> str:
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    if pub_dt == datetime.min:
        return "unknown"

    secs = (now - pub_dt).total_seconds()

    if secs < 3600:
        return f"{int(secs / 60)}m ago"

    if secs < 86400:
        return f"{int(secs / 3600)}h ago"

    return f"{int(secs / 86400)}d ago"


def extract_summary(entry, title: str) -> str:
    raw = getattr(entry, "summary", "") or ""
    cleaned = clean_text(raw)

    cleaned = re.sub(
        r"\s*[-–]\s*[A-Z][A-Za-z0-9 &.,']{2,35}$",
        "",
        cleaned
    ).strip()

    if normalize(cleaned).startswith(normalize(title)[:40]):
        tail = cleaned[len(title):].strip(" -:|/–")

        if len(tail) >= 30:
            return tail[:MAX_SUMMARY_LEN]

        cleaned = ""

    if len(cleaned) >= 30:
        return cleaned[:MAX_SUMMARY_LEN]

    title_clean = re.sub(
        r"\s*[-–|]\s*[A-Z][A-Za-z0-9 &.,']{2,35}$",
        "",
        title
    ).strip()

    return title_clean[:MAX_SUMMARY_LEN]


# ---------------------------------------------------------------------------
# Query Builder
# ---------------------------------------------------------------------------

def build_all_queries(stock_batch: list) -> list:
    queries = []

    for stock in stock_batch:
        queries.append((
            stock,
            f'"{stock}" (earnings OR results OR revenue OR profit OR loss OR guidance)'
        ))

        queries.append((
            stock,
            f'"{stock}" (order OR contract OR deal OR acquisition OR merger OR partnership OR expansion)'
        ))

        queries.append((
            stock,
            f'"{stock}" (share price OR stock OR NSE OR BSE OR target price OR upgrade OR downgrade)'
        ))

    return queries


# ---------------------------------------------------------------------------
# RSS FETCH
# ---------------------------------------------------------------------------

def fetch_rss_single(stock_name: str, query: str) -> list:
    encoded = urllib.parse.quote(query)

    url = (
        f"https://news.google.com/rss/search?"
        f"q={encoded}&hl=en-IN&gl=IN&ceid=IN:en"
    )

    try:
        t0 = time_lib.time()

        r = requests.get(
            url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        r.raise_for_status()

        feed = feedparser.parse(r.content)

        entries = []

        for e in feed.entries[:15]:
            e["target_stock"] = stock_name
            entries.append(e)

        if entries:
            print(
                f"  [rss] {len(entries):2d} | "
                f"{query[:62]} ({time_lib.time()-t0:.1f}s)"
            )

        return entries

    except:
        return []


def fetch_all(stock_queries: list, batch_size: int = 50, delay: float = 1.0) -> list:
    all_entries = []

    for i in range(0, len(stock_queries), batch_size):
        batch = stock_queries[i : i + batch_size]

        print(
            f"  Fetching batch "
            f"{i // batch_size + 1} ({len(batch)} queries)..."
        )

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            future_to_stock = {
                executor.submit(fetch_rss_single, s, q): s
                for s, q in batch
            }

            for future in as_completed(future_to_stock):
                all_entries.extend(future.result())

        if i + batch_size < len(stock_queries):
            print(f"  Waiting {delay}s before next batch...")
            time_lib.sleep(delay)

    return all_entries


def deduplicate(entries: list) -> list:
    seen = set()
    unique = []

    for e in entries:
        raw_title = clean_text(getattr(e, "title", "") or "")

        title = re.sub(
            r"\s*[-–]\s*[A-Z][A-Za-z0-9 &.,']{2,35}$",
            "",
            raw_title
        ).strip()

        stock = normalize_loose(e.get("target_stock", ""))

        fingerprint = normalize_loose(title)

        fp = f"{stock}_{fingerprint[:80]}"

        if fp not in seen:
            seen.add(fp)
            unique.append(e)

    return unique


_NOISE = [
    "cricket",
    "ipl match",
    "bollywood",
    "celebrity gossip",
    "recipe",
    "fashion week",
    "horoscope",
    "astrology forecast",
    "travel guide",
    "fitness tips",
    "beauty tips",
    "movie review",
    "film review",
    "web series review",
    "ott release",
    "wedding",
    "relationship advice",
    "diet plan",
    "health tips"
]

_MARKET = [
    "nifty",
    "sensex",
    "nse",
    "bse",
    "stock",
    "share",
    "equity",
    "rbi",
    "sebi",
    "ipo",
    "fii",
    "dii",
    "rupee",
    "inr",
    "earning",
    "result",
    "revenue",
    "profit",
    "loss",
    "quarter",
    "sector",
    "index",
    "fund",
    "futures",
    "options",
    "commodity",
    "crude",
    "gold",
    "silver",
    "dividend",
    "buyback",
    "bonus",
    "merger",
    "acquisition",
    "demerger",
    "listing",
    "analyst",
    "target price",
    "upgrade",
    "downgrade",
    "bulk deal",
    "block deal",
    "circuit",
    "derivative",
    "market cap",
    "valuation",
    "asm",
    "f&o",
    "mou",
    "contract",
    "order",
    "allot",
    "disclosure",
    "guidance",
    "agreement",
    "partnership",
    "tender",
    "bid",
    "capacity",
    "expansion",
    "plant",
    "unit",
    "sanction",
    "approval",
    "nod"
]


def process_entry(entry, thresholds: tuple) -> dict:
    raw_title = clean_text(getattr(entry, "title", "") or "")

    pub_dt = get_published_time(entry)

    age = human_age(pub_dt)

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    hours = (
        (now - pub_dt).total_seconds() / 3600
        if pub_dt != datetime.min else 9999
    )

    source_match = re.search(
        r"\s*[-–]\s*([A-Z][A-Za-z0-9 &.,']{2,35})$",
        raw_title
    )

    title = (
        raw_title[:source_match.start()].strip()
        if source_match else raw_title
    )

    source = (
        source_match.group(1).strip()
        if source_match else ""
    )

    summary = extract_summary(entry, raw_title)

    return {
        "title": title,
        "source": source,
        "summary": summary,
        "link": getattr(entry, "link", "") or "",
        "age": age,
        "age_h": hours,
        "stale": staleness_tag(hours, thresholds),
        "target_stock": entry.get("target_stock", "Unknown"),
        "published": (
            pub_dt.replace(tzinfo=timezone.utc)
            .astimezone(IST)
            .strftime("%d %b %Y, %I:%M %p IST")
            if pub_dt != datetime.min else "Unknown"
        )
    }


def is_noise(entry) -> bool:
    title = normalize(getattr(entry, "title", "") or "")
    summary = normalize(getattr(entry, "summary", "") or "")

    text = title + " " + summary

    if any(kw in text for kw in _NOISE):
        return True

    if not any(kw in text for kw in _MARKET):
        stock = normalize(entry.get("target_stock", ""))

        if stock and stock in text:
            return False

        return True

    return False


# ---------------------------------------------------------------------------
# CORE SCANNER
# ---------------------------------------------------------------------------

def scan_market() -> dict:
    session_info = get_market_session()

    queries = build_all_queries(STOCKS)

    print(f"\n{'='*65}")
    print(f"  {session_info['label']}")
    print(f"  {session_info['time_ist']}")
    print(f"  Stocks  : {len(STOCKS)} entities")
    print(f"  Total   : {len(queries)} per-stock RSS queries")
    print(f"{'='*65}\n")

    t_start = time_lib.time()

    raw_entries = fetch_all(
        queries,
        batch_size=100,
        delay=1.5
    )

    t_fetch = time_lib.time() - t_start

    print(f"\n  Fetch complete  : {format_duration(t_fetch)}")
    print(f"  Raw entries     : {len(raw_entries)}")

    sorted_entries = sorted(
        raw_entries,
        key=get_published_time,
        reverse=True
    )

    unique = deduplicate(sorted_entries)

    print(f"  After dedup     : {len(unique)}")

    processed_all = [
        process_entry(e, session_info["thresholds"])
        for e in unique
        if not is_noise(e)
    ]

    print(f"  After filter    : {len(processed_all)}\n")

    clean = [
        p for p in processed_all
        if p["age_h"] <= 72
    ]

    print(f"  Recent (<=72h)  : {len(clean)}\n")

    bucket = []

    active_tier = "72h (Max)"

    for hours in WATERFALL_TIERS:
        candidate = [
            p for p in clean
            if p["age_h"] <= hours
        ]

        if len(candidate) >= MIN_ARTICLES:
            bucket = candidate
            active_tier = f"{hours}h"

            print(
                f"  Tier hit : last "
                f"{hours}h — {len(bucket)} articles"
            )

            break

        print(
            f"  Tier {hours}h : "
            f"{len(candidate)} articles "
            f"(need {MIN_ARTICLES}), going deeper ..."
        )

    if not bucket:
        bucket = clean

    t_total = time_lib.time() - t_start

    return {
        "session_info": session_info,
        "execution_time": format_duration(t_total),
        "tier": active_tier,
        "stats": {
            "queries": len(queries),
            "raw": len(raw_entries),
            "unique": len(unique),
            "clean": len(processed_all),
            "final": len(bucket)
        },
        "articles": bucket
    }


# ---------------------------------------------------------------------------
# Output formatter
# ---------------------------------------------------------------------------

def format_output(result: dict) -> str:
    info = result["session_info"]
    stats = result["stats"]
    articles = result["articles"]

    lines = [
        f"\n{'─'*65}",
        f"  INDIA MARKET NEWS INTELLIGENCE",
        f"  Session : {info['label']}",
        f"  Time    : {info['time_ist']}",
        f"  Duration: {result['execution_time']}",
        f"  Tier    : {result['tier']}",
        f"  Queries : {stats['queries']} parallel",
        f"  Pipeline: {stats['raw']} raw → "
        f"{stats['unique']} unique → "
        f"{stats['clean']} clean → "
        f"{stats['final']} final",
        f"{'─'*65}\n",
    ]

    for i, art in enumerate(articles, 1):
        lines.append(f"{i:3d}. Title:   {art['title']}")
        lines.append(f"     Stock:   {art['target_stock']}")
        lines.append(f"     Summary: {art['summary']}")
        lines.append(
            f"     Info:    Source: {art['source']} | "
            f"Pub: {art['published']} "
            f"({art['age']}) | {art['stale']}"
        )
        lines.append(f"     URL:     {art['link']}")
        lines.append("")

    return "\n".join(lines).rstrip()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    result = scan_market()

    output = format_output(result)

    print(output)

    output_path = os.path.join(
        BASE_DIR,
        "target_stock_intelligence.txt"
    )

    with open(output_path, "w") as f:
        f.write(output)

    print(f"\n  Result saved to: {output_path}")
