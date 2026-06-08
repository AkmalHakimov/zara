"""
Playwright headless browser for Zara agent.
One session per agent run — opened on first use, closed when done.
"""
from __future__ import annotations
import re
import urllib.parse
from typing import Optional


class BrowserSession:
    """Headless Chromium session. Create one per agent run, call close() when done."""

    def __init__(self):
        self._pw   = None
        self._browser = None
        self._page = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def _start(self):
        if self._pw is not None:
            return
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        )
        ctx = self._browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            java_script_enabled=True,
        )
        self._page = ctx.new_page()

    @property
    def page(self):
        self._start()
        return self._page

    def close(self):
        try:
            if self._browser:
                self._browser.close()
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._pw = self._browser = self._page = None

    # ── Actions ───────────────────────────────────────────────────────────────

    def navigate(self, url: str) -> str:
        """Navigate to URL, return cleaned page text."""
        if not url.startswith("http"):
            url = "https://" + url
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=25_000)
            # Wait for network to settle (JS apps need this)
            try:
                self.page.wait_for_load_state("networkidle", timeout=8_000)
            except Exception:
                self.page.wait_for_timeout(2_000)
        except Exception as e:
            return f"[browser] navigation error: {e}"
        return self._text()

    def search(self, query: str) -> str:
        """DuckDuckGo search, return results."""
        url = f"https://duckduckgo.com/?q={urllib.parse.quote_plus(query)}&ia=web"
        content = self.navigate(url)
        return f"[search results for '{query}']\nurl: {self.page.url}\n\n{content}"

    def click(self, text_or_selector: str) -> str:
        """Click element by visible text or CSS selector."""
        try:
            self.page.get_by_text(text_or_selector, exact=False).first.click(timeout=5_000)
        except Exception:
            try:
                self.page.click(text_or_selector, timeout=5_000)
            except Exception as e:
                return f"[browser] click failed: {e}"
        self.page.wait_for_timeout(800)
        return self._text()

    def fill(self, selector: str, value: str) -> str:
        """Fill an input / textarea."""
        try:
            self.page.fill(selector, value, timeout=5_000)
            return "[browser] filled"
        except Exception as e:
            return f"[browser] fill failed: {e}"

    def press(self, key: str = "Enter") -> str:
        """Press a key (default Enter to submit forms)."""
        self.page.keyboard.press(key)
        self.page.wait_for_timeout(1_200)
        return self._text()

    def screenshot(self) -> bytes:
        """Return PNG screenshot as bytes."""
        return self.page.screenshot(type="png", full_page=False)

    def url(self) -> str:
        return self.page.url

    # ── Content extraction ────────────────────────────────────────────────────

    def _text(self) -> str:
        try:
            text = self.page.evaluate("""() => {
                document.querySelectorAll(
                    'script,style,noscript,svg,nav,footer,header,aside,[aria-hidden="true"]'
                ).forEach(e => e.remove());
                return document.body ? document.body.innerText : '';
            }""")
        except Exception:
            try:
                text = self.page.inner_text("body")
            except Exception:
                return "[browser] could not extract text"

        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]{2,}", " ", text)
        return text.strip()[:5_000]
