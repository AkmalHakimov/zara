"""
Safe web research service with citations.

Safety controls:
- All target URLs are checked against a private-network blocklist before
  any HTTP request is made.
- Request timeout is enforced (default 10s).
- Response body is capped at MAX_RESPONSE_BYTES.
- Only http/https schemes are allowed.
- Citations (title, URL, timestamp) are included in every result.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import time
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse

import httpx


MAX_RESPONSE_BYTES = 512 * 1024   # 512 KB
REQUEST_TIMEOUT    = 10.0         # seconds
MAX_RESULTS        = 8


class PrivateNetworkError(ValueError):
    """Raised when a URL resolves to a private or blocked network address."""


# ── Private-network blocklist ─────────────────────────────────────────────────

_PRIVATE_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),      # loopback
    ipaddress.ip_network("10.0.0.0/8"),       # RFC-1918
    ipaddress.ip_network("172.16.0.0/12"),    # RFC-1918
    ipaddress.ip_network("192.168.0.0/16"),   # RFC-1918
    ipaddress.ip_network("169.254.0.0/16"),   # link-local
    ipaddress.ip_network("::1/128"),          # IPv6 loopback
    ipaddress.ip_network("fc00::/7"),         # IPv6 unique local
    ipaddress.ip_network("fe80::/10"),        # IPv6 link-local
]

_BLOCKED_HOSTNAMES = frozenset([
    "localhost", "localhos", "broadcasthost", "ip6-localhost",
    "ip6-loopback", "metadata.google.internal", "169.254.169.254",
])


def _resolve_and_check(hostname: str) -> None:
    """
    Resolve hostname to IPs and raise if any IP is in a private/blocked range.

    Raises ValueError to allow callers to return 4xx without exposing
    internal network topology.
    """
    hostname = hostname.lower().rstrip(".")
    if hostname in _BLOCKED_HOSTNAMES:
        raise PrivateNetworkError(f"Blocked hostname: {hostname}")

    try:
        infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return  # unresolvable host — let the HTTP client handle it

    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        for net in _PRIVATE_NETWORKS:
            if ip in net:
                raise PrivateNetworkError(
                    f"Target host {hostname} resolves to private address {addr}"
                )


def check_url_safe(url: str) -> None:
    """Validate URL scheme and resolve hostname; raise ValueError if unsafe."""
    try:
        parsed = urlparse(url)
    except Exception as e:
        raise ValueError(f"Invalid URL: {e}") from e

    if parsed.scheme not in ("http", "https"):
        raise PrivateNetworkError(f"Unsupported URL scheme: {parsed.scheme!r}")

    hostname = parsed.hostname
    if not hostname:
        raise ValueError("URL has no hostname")

    _resolve_and_check(hostname)


# ── Result types ──────────────────────────────────────────────────────────────

@dataclass
class ResearchSource:
    title: str
    url: str
    excerpt: str
    retrieved_at: str = field(default_factory=lambda: _iso_now())

    def to_dict(self) -> dict:
        return {
            "title":        self.title,
            "url":          self.url,
            "excerpt":      self.excerpt,
            "retrieved_at": self.retrieved_at,
        }


@dataclass
class ResearchResult:
    query: str
    answer: str
    sources: list[ResearchSource]
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "query":   self.query,
            "answer":  self.answer,
            "sources": [s.to_dict() for s in self.sources],
            "error":   self.error,
        }


def _iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ── Research engine ───────────────────────────────────────────────────────────

def _strip_html(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _fetch_url(url: str) -> str:
    """Fetch URL with safety checks and size limits."""
    current = url
    with httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=False) as client:
        for _ in range(5):
            check_url_safe(current)
            resp = client.get(current, headers={"User-Agent": "Zara-Research/1.0"})
            if resp.is_redirect:
                location = resp.headers.get("location")
                if not location:
                    break
                current = str(resp.url.join(location))
                continue
            raw = resp.content[:MAX_RESPONSE_BYTES]
            return raw.decode("utf-8", errors="replace")
    raise ValueError("Too many redirects")


def _search_ddg(query: str) -> list[dict]:
    """DuckDuckGo instant answer (no API key needed, returns limited results)."""
    try:
        check_url_safe("https://api.duckduckgo.com/")
        r = httpx.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_redirect": 1, "no_html": 1},
            timeout=REQUEST_TIMEOUT,
        )
        data = r.json()
        results = []
        abstract = data.get("AbstractText", "")
        abstract_url = data.get("AbstractURL", "")
        if abstract and abstract_url:
            results.append({
                "title": data.get("Heading", query),
                "snippet": abstract[:400],
                "url": abstract_url,
            })
        for item in data.get("RelatedTopics", [])[:MAX_RESULTS]:
            if isinstance(item, dict) and item.get("Text") and item.get("FirstURL"):
                results.append({
                    "title": item["Text"][:80],
                    "snippet": item["Text"][:300],
                    "url": item["FirstURL"],
                })
        return results[:MAX_RESULTS]
    except Exception:
        return []


def research(query: str) -> ResearchResult:
    """
    Conduct safe web research for a query.

    Searches with DuckDuckGo (no API key required).  Formats a cited answer.
    Never fetches URLs that resolve to private/loopback addresses.
    """
    sources_raw = _search_ddg(query)

    sources: list[ResearchSource] = []
    for item in sources_raw[:5]:
        url = item.get("url", "")
        try:
            check_url_safe(url)
        except ValueError:
            continue
        sources.append(ResearchSource(
            title=item.get("title", url)[:120],
            url=url,
            excerpt=item.get("snippet", "")[:400],
        ))

    if sources:
        lines = [f"Research results for: {query}\n"]
        for i, s in enumerate(sources, 1):
            lines.append(f"{i}. **{s.title}**")
            if s.excerpt:
                lines.append(f"   {s.excerpt}")
            lines.append(f"   Source: {s.url}")
        answer = "\n".join(lines)
    else:
        answer = f"No results found for: {query}"

    return ResearchResult(query=query, answer=answer, sources=sources)
