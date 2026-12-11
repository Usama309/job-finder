import os
import logging
import re
import unicodedata
from urllib.parse import quote, quote_plus, unquote, urlsplit

import requests


log = logging.getLogger(__name__)

# Em/en dashes and other common non-latin-1 punctuation -> ASCII equivalents.
_PUNCT_MAP = {
    "—": "-", "–": "-", "‒": "-", "―": "-",
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "…": "...", " ": " ",
}


SECRET_ENV_VARS = (
    "SUPABASE_DB_URL", "NTFY_TOKEN", "HUB_TOPIC",
    "ADZUNA_APP_KEY", "RAPIDAPI_KEY", "SCRAPINGANT_API_KEY",
    "NTFY_TOPIC", "SHEET_ID",
)
_URL_USERINFO_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)\S*@")
_MIN_SECRET_LEN = 4


def _secret_candidates() -> set[str]:
    """Every string form of a set secret that must never reach a notification."""
    found: set[str] = set()
    for name in SECRET_ENV_VARS:
        value = os.environ.get(name, "")
        if not value:
            continue
        found.update((value, quote(value, safe=""), quote_plus(value)))
        if name == "SUPABASE_DB_URL":
            password = urlsplit(value).password
            if password:
                found.update((password, unquote(password)))
    return {c for c in found if len(c) >= _MIN_SECRET_LEN}


def redact(text: str) -> str:
    """Mask known secret values (raw and percent-encoded), then URL credentials."""
    for candidate in sorted(_secret_candidates(), key=len, reverse=True):
        text = text.replace(candidate, "***")
    return _URL_USERINFO_RE.sub(r"\1***@", text)


def _ascii_header(s: str) -> str:
    """Make a string safe for an HTTP header value.

    HTTP headers are latin-1 only; `requests` raises if a header carries a
    character outside that range (em dash, emoji, etc.). ntfy's Title is a
    header, so sanitize: map known punctuation, drop everything else
    non-latin-1. The message BODY is sent as UTF-8 bytes and is unaffected.
    """
    for bad, good in _PUNCT_MAP.items():
        s = s.replace(bad, good)
    # Strip accents to ASCII where possible, then drop any remaining non-latin-1
    s = unicodedata.normalize("NFKD", s)
    return s.encode("latin-1", "ignore").decode("latin-1")


class NtfyClient:
    def __init__(self, topic: str | None = None, token: str | None = None):
        self.topic = topic if topic is not None else os.environ.get("NTFY_TOPIC", "")
        self.token = token if token is not None else os.environ.get("NTFY_TOKEN", "")
        self.base = "https://ntfy.sh"

    def send(self, *, title: str, body: str, priority: int = 3) -> bool:
        """Push a notification. Returns True only on a 2xx response; never raises."""
        if not self.topic:
            log.warning("NTFY_TOPIC not set, skipping push")
            return False
        url = f"{self.base}/{self.topic}"
        headers = {"Title": _ascii_header(title), "Priority": str(priority)}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            resp = requests.post(url, data=body.encode("utf-8"), headers=headers, timeout=10)
        except Exception as e:
            log.warning(f"ntfy push failed: {redact(str(e))}")
            return False
        return resp.ok
