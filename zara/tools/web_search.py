"""
Web search tool for Zara.

Priority:
  1. Serper (SERPER_API_KEY) — structured JSON results
  2. DuckDuckGo instant answer (no key, limited but free)

Returns formatted snippet list; LLM weaves it into the answer.
"""
from __future__ import annotations
import os
import re
from typing import Optional

import httpx

from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action
from zara.tools.permissions import is_enabled

_SERPER_KEY = os.getenv("SERPER_API_KEY", "")
_BRAVE_KEY  = os.getenv("BRAVE_API_KEY", "")

_ENABLED_DEFAULT = os.getenv("WEB_SEARCH_ENABLED", "true").lower() != "false"


# ── Backends ──────────────────────────────────────────────────────────────────

def _safe_url(url: str) -> bool:
    """Return False if the URL targets a private/loopback address."""
    try:
        from api.services.research import check_url_safe
        check_url_safe(url)
        return True
    except Exception:
        return False


def _search_serper(query: str, n: int = 5) -> list[dict]:
    """Serper Google Search API — $0.001 / query, excellent results."""
    r = httpx.post(
        "https://google.serper.dev/search",
        headers={"X-API-KEY": _SERPER_KEY, "Content-Type": "application/json"},
        json={"q": query, "num": n},
        timeout=8,
    )
    r.raise_for_status()
    data = r.json()
    results = []
    for item in data.get("organic", [])[:n]:
        results.append({
            "title":   item.get("title", ""),
            "snippet": item.get("snippet", ""),
            "url":     item.get("link", ""),
        })
    return results


def _search_brave(query: str, n: int = 5) -> list[dict]:
    """Brave Search API — free tier (2000 req/month)."""
    r = httpx.get(
        "https://api.search.brave.com/res/v1/web/search",
        headers={"Accept": "application/json", "X-Subscription-Token": _BRAVE_KEY},
        params={"q": query, "count": n},
        timeout=8,
    )
    r.raise_for_status()
    data = r.json()
    results = []
    for item in data.get("web", {}).get("results", [])[:n]:
        results.append({
            "title":   item.get("title", ""),
            "snippet": item.get("description", ""),
            "url":     item.get("url", ""),
        })
    return results


def _search_bing(query: str, n: int = 8) -> list[dict]:
    """Bing HTML search — free, no key, reliable fallback."""
    import urllib.parse
    try:
        r = httpx.get(
            "https://www.bing.com/search",
            params={"q": query, "count": n},
            headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=10,
            follow_redirects=True,
        )
        text = r.text
        results = []
        # Extract result blocks: <li class="b_algo">
        blocks = re.findall(r'<li class="b_algo">(.*?)</li>', text, re.S)
        for block in blocks[:n]:
            title_m = re.search(r'<h2[^>]*>.*?<a[^>]*>(.*?)</a>', block, re.S)
            url_m   = re.search(r'<h2[^>]*>.*?<a[^>]*href="([^"]+)"', block, re.S)
            snip_m  = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
            title   = re.sub(r"<[^>]+>", "", title_m.group(1)).strip() if title_m else ""
            url     = url_m.group(1).strip() if url_m else ""
            snippet = re.sub(r"<[^>]+>", "", snip_m.group(1)).strip() if snip_m else ""
            if title and url and not url.startswith("javascript"):
                results.append({"title": title, "snippet": snippet[:300], "url": url})
        return results
    except Exception:
        return []


def web_search(query: str, n: int = 8) -> list[dict]:
    """Try backends in priority order, return first successful result."""
    if _SERPER_KEY:
        try:
            r = _search_serper(query, n)
            if r:
                return r
        except Exception:
            pass
    if _BRAVE_KEY:
        try:
            r = _search_brave(query, n)
            if r:
                return r
        except Exception:
            pass
    return _search_bing(query, n)


def format_results(results: list[dict]) -> str:
    if not results:
        return "no results found."
    lines = []
    for i, r in enumerate(results, 1):
        lines.append(f"**{i}. {r['title']}**")
        if r["snippet"]:
            lines.append(r["snippet"])
        if r["url"]:
            lines.append(f"  {r['url']}")
    return "\n\n".join(lines)


# ── Tool class ────────────────────────────────────────────────────────────────

class WebSearchTool(BaseTool):
    name = "web_search"
    description = "Search the web (DuckDuckGo free / Serper / Brave with API key)"
    access_level = AccessLevel.READ
    setup_hint = (
        "Works out of the box with DuckDuckGo. "
        "For better results, add SERPER_API_KEY or BRAVE_API_KEY to .env"
    )

    def is_configured(self) -> bool:
        return True   # DDG is always available

    def run(self, query: str = "", **kwargs) -> ToolResult:
        if not is_enabled(self.name, default=_ENABLED_DEFAULT):
            return ToolResult(success=False, error="web_search tool is disabled")
        if not query:
            return ToolResult(success=False, formatted="what do you want me to search for?")

        try:
            results = web_search(query, n=5)
            formatted = format_results(results)
            log_action("web_search", "search", params={"query": query}, result=f"{len(results)} results")
            # Return as context_for_llm so Zara can synthesize a natural answer
            return ToolResult(
                success=True,
                context_for_llm=f"web search results for '{query}':\n\n{formatted}",
                data=results,
                tool_name="web_search",
            )
        except Exception as e:
            log_action("web_search", "search", params={"query": query}, error=str(e))
            return ToolResult(success=False, error=f"search failed: {e}")


register_tool(WebSearchTool())
