from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "studies.json"
SOURCE_NAME = "userinterviews"
ID_PREFIX = "ui:"
BASE_URL = "https://www.userinterviews.com"
DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_PROJECT_PATH = re.compile(r"^/projects/([^/]+)")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass
class Study:
    id: str
    title: str
    description: str
    pay: str
    length: str
    format: str
    location: str
    url: str


def load_studies_config() -> dict:
    return json.loads(CONFIG_PATH.read_text())


def _text(card, selector: str) -> str:
    node = card.select_one(selector)
    return " ".join(node.get_text().split()) if node else ""


def parse_userinterviews(html: str) -> list[Study]:
    """Parse study cards from the rendered public listing page.

    The listing links each study as /projects/<code>/apply, so the study id is the
    project code (the path segment after /projects/), prefixed to avoid collisions
    with other future sources. The public page shows no location, so it stays empty.
    """
    soup = BeautifulSoup(html, "lxml")
    studies: list[Study] = []
    seen: set[str] = set()
    for card in soup.select("section.ProjectListing"):
        link = card.find("a", href=_PROJECT_PATH)
        title = _text(card, ".ProjectListing__title")
        if link is None or not title:
            continue
        code = _PROJECT_PATH.match(link["href"]).group(1)
        study_id = f"{ID_PREFIX}{code}"
        if study_id in seen:
            continue
        seen.add(study_id)
        formats = [" ".join(n.get_text().split()) for n in card.select(".ListingCategoryIcons__name")]
        studies.append(Study(
            id=study_id,
            title=title,
            description=_text(card, ".ProjectListing__description"),
            pay=_text(card, ".ProjectListing__compensation"),
            length=_text(card, ".ProjectListing__duration"),
            format=", ".join(f for f in formats if f and f.lower() != "quick apply"),
            location="",
            url=f"{BASE_URL}/projects/{code}/apply",
        ))
    return studies


def fetch_userinterviews_html(url: str, timeout_ms: int = 30000) -> str:
    """Render the public studies page in headless Chromium. No login, no other endpoints."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_context(user_agent=DESKTOP_USER_AGENT).new_page()
            page.goto(url, timeout=timeout_ms, wait_until="networkidle")
            return page.content()
        finally:
            browser.close()


def _has_term(text: str, term: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE) is not None


def _has_any(text: str, terms: list[str]) -> bool:
    return any(_has_term(text, t) for t in terms)


def _pays_something(pay: str) -> bool:
    match = _NUMBER.search(pay)
    return match is not None and float(match.group()) > 0


def filter_studies(studies: list[Study], cfg: dict) -> list[Study]:
    kept = []
    for s in studies:
        if not _has_any(f"{s.title} {s.description}", cfg["tools"]):
            continue
        if not _pays_something(s.pay):
            continue
        if _has_any(f"{s.pay} {s.title} {s.description}", cfg["raffle_terms"]):
            continue
        if _has_any(f"{s.location} {s.description}", cfg["restricted_terms"]):
            continue
        kept.append(s)
    return kept


_INSERT_STUDY = """
INSERT INTO paid_studies (id, title, source, pay, length, format, url)
VALUES (%(id)s, %(title)s, %(source)s, %(pay)s, %(length)s, %(format)s, %(url)s)
ON CONFLICT (id) DO NOTHING
"""

_SELECT_UNALERTED = "SELECT id FROM paid_studies WHERE id = ANY(%s) AND alerted_at IS NULL"


def upsert_new_studies(conn, studies: list[Study]) -> list[Study]:
    """Store studies and return those not yet alerted."""
    if not studies:
        return []
    with conn.cursor() as cur:
        for s in studies:
            cur.execute(_INSERT_STUDY, {
                "id": s.id, "title": s.title, "source": SOURCE_NAME, "pay": s.pay,
                "length": s.length, "format": s.format, "url": s.url,
            })
        cur.execute(_SELECT_UNALERTED, ([s.id for s in studies],))
        unalerted = {row[0] for row in cur.fetchall()}
    conn.commit()
    return [s for s in studies if s.id in unalerted]
