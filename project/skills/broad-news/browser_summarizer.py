"""
browser_summarizer.py
=====================
Batch article summarization using agent-browser.
Opens each article URL, takes a full accessibility-tree snapshot,
extracts StaticText nodes, and selects the best 2-3 financial-signal-bearing
sentences as the summary.

Uses unique session names per worker to prevent cross-contamination in parallel runs.
Falls back to the RSS snippet when the page is paywalled or blocked.
"""

import subprocess
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed


# ──────────────────────────────────────────────────────────────────────────────
# Utility: run a single agent-browser command (stderr → stdout)
# ──────────────────────────────────────────────────────────────────────────────

def _ab(cmd: str, session_name: str = None, timeout: int = 25) -> str:
    """Run `npx agent-browser <cmd> 2>&1` and return merged output."""
    session_arg = f" --session-name {session_name}" if session_name else ""
    try:
        r = subprocess.run(
            f"npx agent-browser{session_arg} {cmd} 2>&1",
            shell=True, capture_output=True, text=True, timeout=timeout,
        )
        return (r.stdout or "").strip()
    except subprocess.TimeoutExpired:
        return ""
    except Exception:
        return ""


# ──────────────────────────────────────────────────────────────────────────────
# Financial signal patterns
# ──────────────────────────────────────────────────────────────────────────────

_FIN_PATTERNS = [
    r"₹[\d,\.]+\s*(crore|lakh|billion|cr)",
    r"(revenue|profit|PAT|EBITDA|NII|EPS|dividend|order|contract|acquisition|merger|MoU|stake|demerger)",
    r"Q[1-4][\s]?FY\d{2,4}",
    r"(board meeting|AGM|EGM|rights issue|bonus|buyback|split)",
    r"(\d+(?:\.\d+)?)\s?%\s*(growth|rise|fall|decline|yoy|qoq|year.on.year)",
    r"(target price|upgrade|downgrade|buy|sell|hold)\s*(?::|to)?\s*₹[\d,\\.]+",
    r"(crore|lakh|billion)\s*(order|deal|contract|revenue|profit|fund)",
    r"(increase|decrease|jump|drop|surge|decline)\s+\d+",
]
_FIN_RE = [re.compile(p, re.IGNORECASE) for p in _FIN_PATTERNS]

_BLOCKED_MARKERS = (
    "access denied", "page not found", "404", "subscribe to continue",
    "paywall", "sign in to read", "403 forbidden", "login to continue",
    "just a moment", "enable javascript",
)

_STATIC_TEXT_RE = re.compile(r'StaticText\s+"([^"]{20,})"')


# ──────────────────────────────────────────────────────────────────────────────
# Parsing helpers
# ──────────────────────────────────────────────────────────────────────────────

def _is_blocked(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in _BLOCKED_MARKERS)


def _score_sentence(s: str) -> int:
    return sum(1 for r in _FIN_RE if r.search(s))


def _parse_static_text(snap: str, max_chars: int = 500) -> str:
    """
    Extract all StaticText strings from the accessibility-tree snapshot,
    score each sentence by financial signal density, return the best 2-3.
    """
    texts = _STATIC_TEXT_RE.findall(snap)
    if not texts:
        return ""

    body = " ".join(t.strip() for t in texts if t.strip())
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if len(s.strip()) >= 25]

    scored = [(s, _score_sentence(s)) for s in sentences]
    scored = [(s, sc) for s, sc in scored if sc > 0]
    scored.sort(key=lambda x: -x[1])

    result, total = [], 0
    for s, _ in scored:
        if total + len(s) > max_chars:
            break
        result.append(s)
        total += len(s) + 1
        if len(result) >= 3:
            break

    if result:
        return " ".join(result)

    # No scored sentences — return first 500 chars of body text as context
    return body[:max_chars] if len(body) > 50 else ""


# ──────────────────────────────────────────────────────────────────────────────
# Core extractor
# ──────────────────────────────────────────────────────────────────────────────

def extract_summary_from_url(url: str, rss_snippet: str = "", target_stock: str = "Unknown", session_name: str = None) -> str:
    """
    Opens the URL in agent-browser, takes a FULL snapshot, parses StaticText.
    Falls back to RSS snippet if page is blocked or text does not mention target_stock.
    """
    # Step 1: Open URL
    _ab(f'open "{url}"', session_name=session_name, timeout=25)
    time.sleep(4)  # let JS/redirects settle

    # Step 2: Full accessibility-tree snapshot (includes StaticText nodes)
    snap = _ab("snapshot", session_name=session_name, timeout=20)

    if not snap or _is_blocked(snap):
        # Try meta description via JS evaluate
        meta = _ab(
            "evaluate \"document.querySelector('meta[name=description]')?.content"
            " || document.querySelector('meta[property=\\\"og:description\\\"]')?.content || ''\"",
            session_name=session_name,
            timeout=12,
        )
        if meta and len(meta) > 50 and not _is_blocked(meta):
            return meta[:500]
        return rss_snippet if (rss_snippet and len(rss_snippet) > 30) else ""

    # Step 3: Extract financial signals from StaticText nodes
    extracted = _parse_static_text(snap)
    
    # Step 4: Validation - ensure extracted text is relevant to the target stock
    if extracted and target_stock != "Unknown":
        # Check if the stock name or major parts of it appear in the snapshot
        primary_token = re.sub(r"(Limited|Ltd|Corp|Inc|Bank|India|Intl|Systems)", "", target_stock, flags=re.I).strip().split()[0]
        if primary_token.lower() not in snap.lower() and primary_token.lower() not in extracted.lower():
            # Possible contamination or wrong page loaded
            return rss_snippet if (rss_snippet and len(rss_snippet) > 30) else ""

    if extracted and len(extracted) > len(rss_snippet):
        return extracted

    return rss_snippet if (rss_snippet and len(rss_snippet) > 30) else ""


# ──────────────────────────────────────────────────────────────────────────────
# Batch entry point
# ──────────────────────────────────────────────────────────────────────────────

def batch_summarize(articles: list, max_workers: int = 2) -> list:
    """
    For each article dict (requires 'link'; optionally 'summary' as RSS snippet),
    update 'summary' with a browser-extracted version.
    Returns the same list in original order.
    """
    total = len(articles)
    print(f"  [pool] Starting {max_workers} extraction workers (isolated sessions) for {total} articles...")

    # Define dedicated sessions for workers
    session_names = [f"worker_session_{i}" for i in range(max_workers)]

    def _worker(idx_article):
        idx, art = idx_article
        url = art.get("link", "")
        rss = art.get("summary", "")
        stock = art.get("target_stock", "Unknown")
        
        session_name = session_names[idx % max_workers]
        
        # Stagger starts to avoid parallel open/snapshot collisions if browser state is slightly shared
        if max_workers > 1 and idx <= max_workers:
            time.sleep((idx - 1) * 3)
            
        print(f"  [{idx}/{total}] Extracting (Session: {session_name}): {url[:45]}...")
        deep = extract_summary_from_url(url, rss_snippet=rss, target_stock=stock, session_name=session_name)
        art["summary"] = deep if deep else rss
        return art

    link_order = {art["link"]: i for i, art in enumerate(articles)}
    indexed = list(enumerate(articles, start=1))
    results = []

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(_worker, ia): ia[0] for ia in indexed}
        for fut in as_completed(futs):
            try:
                results.append(fut.result())
            except Exception:
                idx = futs[fut]
                art = articles[idx - 1]
                results.append(art)
    
    # Cleanup sessions
    for session in session_names:
        _ab("close", session_name=session, timeout=10)

    results.sort(key=lambda a: link_order.get(a.get("link", ""), 0))
    return results


# ──────────────────────────────────────────────────────────────────────────────
# Standalone test
# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    test = [
        {
            "link": "https://economictimes.indiatimes.com/",
            "summary": "Test RSS snippet for Economic Times homepage.",
            "target_stock": "Test",
            "title": "Economic Times Test",
        },
    ]
    res = batch_summarize(test, max_workers=1)
    print(f"\nExtracted Summary:\n  {res[0]['summary']}")
