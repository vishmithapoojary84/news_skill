"""
intelligence_engine.py
======================

High-performance post-processing orchestrator for deep browser extraction.

OPTIMIZATIONS:
- Separate enriched output file (does NOT overwrite RSS intelligence)
- Faster processing
- Better RAM handling
- Better metadata
- Reduced swap pressure
- Concurrent tab processing
- Domain skipping
- Deep-browser only mode
- Reusable browser pool compatible
"""

import os
import re
import time as time_lib
from urllib.parse import urlparse
from datetime import datetime

import pytz


# -------------------------------------------------------------------
# PATHS
# -------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

RAW_OUTPUT_FILE = os.path.join(
    BASE_DIR,
    "target_stock_intelligence.txt"
)

ENRICHED_OUTPUT_FILE = os.path.join(
    BASE_DIR,
    "deep_intelligence.txt"
)


# -------------------------------------------------------------------
# PERFORMANCE CONFIG
# -------------------------------------------------------------------

WORKERS = 5
BATCH_SIZE = 50

PAGE_TIMEOUT_MS = 7000

COOLDOWN_BETWEEN_BATCH = 2

MAX_ARTICLES = 120

IST = pytz.timezone("Asia/Kolkata")


# -------------------------------------------------------------------
# DOMAIN FILTERING
# -------------------------------------------------------------------

SKIP_DOMAINS = [
    "marketscreener.com",
    "tipranks.com",
    "investing.com",
    "fool.com",
    "benzinga.com",
]

GARBAGE_KEYWORDS = [
    "CloudFront",
    "security service",
    "malicious bots",
    "verify you are not a bot",
    "access denied",
    "enable cookies",
    "enable javascript",
    "captcha",
    "factset",
    "cusip",
]


# -------------------------------------------------------------------
# HELPERS
# -------------------------------------------------------------------

def get_ram_usage():
    try:
        mem_info = os.popen("free -h").readlines()[1].split()

        return {
            "used": mem_info[2],
            "available": mem_info[6],
            "free": mem_info[3]
        }

    except:
        return {
            "used": "N/A",
            "available": "N/A",
            "free": "N/A"
        }


def clean_summary(summary: str) -> str:

    summary = re.sub(
        r"^\[(DEEP_BROWSER|RSS_FALLBACK|SIGNAL_ONLY)\]\s*",
        "",
        summary
    )

    summary = re.sub(r"\s+", " ", summary)

    return summary.strip()


def is_garbage(summary: str) -> bool:

    if not summary:
        return True

    lower = summary.lower()

    for kw in GARBAGE_KEYWORDS:
        if kw.lower() in lower:
            return True

    return False


def should_skip_domain(url: str) -> bool:

    try:
        domain = urlparse(url).netloc.lower()

        for bad in SKIP_DOMAINS:
            if bad in domain:
                return True

        return False

    except:
        return False


# -------------------------------------------------------------------
# PARSER
# -------------------------------------------------------------------

def parse_output_file(path: str) -> list:

    articles = []

    current = {}

    with open(path, "r") as f:

        for line in f:

            line = line.rstrip("\n")

            title_m = re.match(
                r"^\s*\d+\.\s*Title:\s*(.+)$",
                line
            )

            if title_m:

                if current:
                    articles.append(current)

                current = {
                    "title": title_m.group(1).strip()
                }

                continue

            stock_m = re.match(
                r"^\s+Stock:\s*(.+)$",
                line
            )

            if stock_m and current:

                current["target_stock"] = stock_m.group(1).strip()

                continue

            summary_m = re.match(
                r"^\s+Summary:\s*(.+)$",
                line
            )

            if summary_m and current:

                current["summary"] = summary_m.group(1).strip()

                continue

            info_m = re.match(
                r"^\s+Info:\s*(.+)$",
                line
            )

            if info_m and current:

                current["info"] = info_m.group(1).strip()

                continue

            url_m = re.match(
                r"^\s+URL:\s*(.+)$",
                line
            )

            if url_m and current:

                current["link"] = url_m.group(1).strip()

                continue

    if current:
        articles.append(current)

    return articles


# -------------------------------------------------------------------
# SIGNAL SCORING
# -------------------------------------------------------------------

HIGH_SIGNAL_KEYWORDS = [
    "acquisition",
    "merger",
    "stake",
    "deal",
    "contract",
    "approval",
    "buyback",
    "guidance",
    "downgrade",
    "upgrade",
    "partnership",
    "order",
    "expansion",
    "investment",
    "ipo",
    "dividend",
    "bonus",
]


def score_article(article: dict) -> int:

    text = (
        article.get("title", "") +
        " " +
        article.get("summary", "")
    ).lower()

    score = 0

    for kw in HIGH_SIGNAL_KEYWORDS:

        if kw in text:
            score += 5

    if "₹" in text:
        score += 3

    if "crore" in text:
        score += 2

    return score


# -------------------------------------------------------------------
# OUTPUT WRITER
# -------------------------------------------------------------------

def write_enriched_output(
    articles: list,
    metadata: dict,
    path: str
):

    lines = [

        f"\n{'─'*70}",

        "  DEEP MARKET INTELLIGENCE ENGINE",

        f"  Time         : {metadata['time']}",
        f"  Duration     : {metadata['duration']}",
        f"  Workers      : {metadata['workers']} tabs",
        f"  Browser Mode : Single Persistent Browser",
        f"  RAM          : {metadata['ram_used']} used | {metadata['ram_available']} available",
        f"  Articles     : {metadata['deep_count']} deep analyzed",
        f"  Output File  : deep_intelligence.txt",

        f"{'─'*70}\n",
    ]

    for i, art in enumerate(articles, 1):

        summary = clean_summary(
            art.get("summary", "")
        )

        lines.append(
            f"  {i:3d}. Title:   {art['title']}"
        )

        lines.append(
            f"     Stock:   {art.get('target_stock', 'Unknown')}"
        )

        lines.append(
            f"     Summary: [DEEP_BROWSER] {summary}"
        )

        lines.append(
            f"     Info:    {art.get('info', '')}"
        )

        lines.append(
            f"     URL:     {art.get('link', '')}"
        )

        lines.append("")

    with open(path, "w") as f:

        f.write("\n".join(lines).rstrip())

    print(
        f"\n✓ Deep intelligence saved: {path}"
    )


# -------------------------------------------------------------------
# MAIN
# -------------------------------------------------------------------

def run():

    from browser_summarizer import batch_summarize

    now_ist = datetime.now(IST).strftime(
        "%I:%M %p IST, %d %b %Y"
    )

    print(f"\n{'='*70}")

    print(
        "  DEEP INTELLIGENCE ENGINE"
    )

    print(
        f"  Time: {now_ist}"
    )

    print(f"{'='*70}\n")

    if not os.path.exists(RAW_OUTPUT_FILE):

        print(
            f"✗ Missing file: {RAW_OUTPUT_FILE}"
        )

        return

    articles = parse_output_file(
        RAW_OUTPUT_FILE
    )

    print(
        f"  Parsed {len(articles)} RSS articles"
    )

    if not articles:
        return

    # -----------------------------------------------------------
    # FILTER DOMAINS
    # -----------------------------------------------------------

    filtered = []

    for art in articles:

        url = art.get("link", "")

        if should_skip_domain(url):
            continue

        filtered.append(art)

    print(
        f"  After domain filter: {len(filtered)}"
    )

    # -----------------------------------------------------------
    # SCORE ARTICLES
    # -----------------------------------------------------------

    filtered.sort(
        key=score_article,
        reverse=True
    )

    filtered = filtered[:MAX_ARTICLES]

    print(
        f"  Deep-analysis target: {len(filtered)}"
    )

    # -----------------------------------------------------------
    # PROCESS
    # -----------------------------------------------------------

    t_start = time_lib.time()

    enriched_total = []

    total_batches = (
        len(filtered) + BATCH_SIZE - 1
    ) // BATCH_SIZE

    for i in range(
        0,
        len(filtered),
        BATCH_SIZE
    ):

        batch_num = i // BATCH_SIZE + 1

        batch = filtered[i:i+BATCH_SIZE]

        print(
            f"\n  Batch {batch_num}/{total_batches}"
        )

        print(
            f"  Articles: {len(batch)}"
        )

        t_batch = time_lib.time()

        enriched_batch = batch_summarize(
            batch,
            max_workers=WORKERS,
            timeout_ms=PAGE_TIMEOUT_MS,
            reuse_browser=True,
            headless=True,
            block_images=True,
            block_fonts=True,
        )

        batch_time = time_lib.time() - t_batch

        print(
            f"  Batch completed in {batch_time/60:.1f} min"
        )

        # -------------------------------------------------------
        # VALIDATE
        # -------------------------------------------------------

        cleaned_batch = []

        for art in enriched_batch:

            summary = art.get("summary", "")

            if is_garbage(summary):
                continue

            if len(summary) < 80:
                continue

            art["intelligence_type"] = "DEEP_BROWSER"

            cleaned_batch.append(art)

        enriched_total.extend(cleaned_batch)

        ram = get_ram_usage()

        metadata = {

            "time": datetime.now(IST).strftime(
                "%I:%M %p IST, %d %b %Y"
            ),

            "duration": (
                f"{(time_lib.time()-t_start)/60:.1f} min"
            ),

            "workers": WORKERS,

            "ram_used": ram["used"],

            "ram_available": ram["available"],

            "deep_count": len(enriched_total),
        }

        write_enriched_output(
            enriched_total,
            metadata,
            ENRICHED_OUTPUT_FILE
        )

        if i + BATCH_SIZE < len(filtered):

            print(
                f"  Cooling down {COOLDOWN_BETWEEN_BATCH}s..."
            )

            time_lib.sleep(
                COOLDOWN_BETWEEN_BATCH
            )

    total_time = (
        time_lib.time() - t_start
    ) / 60

    print(f"\n{'='*70}")

    print(
        "  COMPLETE"
    )

    print(
        f"  Final articles : {len(enriched_total)}"
    )

    print(
        f"  Total duration : {total_time:.1f} minutes"
    )

    print(
        f"  Workers used   : {WORKERS}"
    )

    print(
        "  Browser model  : 1 browser / 5 tabs"
    )

    print(f"{'='*70}\n")


# -------------------------------------------------------------------
# ENTRY
# -------------------------------------------------------------------

if __name__ == "__main__":

    run()
