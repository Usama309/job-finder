"""ScrapingAnt API client — fetches Cloudflare-protected pages from GitHub
Actions (cloud), so Glassdoor scraping never touches the user's PC.

Free plan: 10,000 credits/month. A browser-rendered request costs 10 credits,
so the monthly budget is ~1,000 page fetches. The daily workflow is sized to
stay well under that — see config/countries.json `scrapingant` block.
"""
from __future__ import annotations

import os
import time

import requests

ENDPOINT = "https://api.scrapingant.com/v2/general"


class ScrapingAntError(RuntimeError):
    pass


class ScrapingAntClient:
    """Thin wrapper. Free tier has concurrency=1, so calls are serialized by
    the caller (sources iterate sequentially anyway)."""

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.environ.get("SCRAPINGANT_API_KEY", "")

    def fetch(self, url: str, *, browser: bool = True, retries: int = 2) -> str:
        """Return rendered HTML for `url`. Raises ScrapingAntError on failure."""
        if not self.api_key:
            raise ScrapingAntError("SCRAPINGANT_API_KEY not set")
        params = {
            "url": url,
            "x-api-key": self.api_key,
            "browser": "true" if browser else "false",
        }
        last_err = ""
        for attempt in range(retries + 1):
            try:
                r = requests.get(ENDPOINT, params=params, timeout=180)
            except requests.RequestException as e:
                last_err = str(e)
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 200:
                return r.text
            # 423 = target detected our browser; 409 = concurrency; retry
            if r.status_code in (423, 409, 500, 502, 503):
                last_err = f"HTTP {r.status_code}: {r.text[:120]}"
                time.sleep(3 * (attempt + 1))
                continue
            # 422 = domain not allowed on free plan, etc. — don't retry
            raise ScrapingAntError(f"HTTP {r.status_code}: {r.text[:160]}")
        raise ScrapingAntError(f"exhausted retries: {last_err}")
