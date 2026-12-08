"""Shared HTTP helpers and utilities for job source adapters."""

from __future__ import annotations

import re
from bs4 import BeautifulSoup
import requests

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def build_session() -> requests.Session:
    """Create a requests session with standard headers."""
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    return session


def strip_html(html_text: str) -> str:
    """Convert HTML job descriptions into clean plain text."""
    if not html_text:
        return ""
    soup = BeautifulSoup(html_text, "html.parser")
    text = soup.get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def looks_like_antibot_block(status_code: int, body: str) -> bool:
    """Detect whether a response is an anti-bot, CAPTCHA, or login gate."""
    if status_code in (403, 429, 999):
        return True
    lowered = body[:4000].lower()
    markers = (
        "captcha",
        "cloudflare",
        "verify you are human",
        "are you a robot",
        "access denied",
        "authwall",
        "security check",
    )
    return any(marker in lowered for marker in markers)
