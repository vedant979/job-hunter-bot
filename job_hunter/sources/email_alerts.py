"""IMAP email-alert adapter for Naukri, Indeed, and LinkedIn job alert emails."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import email
from email.header import decode_header
import imaplib
import os
import re
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from job_hunter.models import JobPosting, SourceResult

# URL patterns for job links commonly found in Naukri, Indeed, and LinkedIn alert emails
_PLATFORM_URL_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("naukri", re.compile(r"naukri\.com/(?:job-listings|jd/|.*jobid)", re.IGNORECASE)),
    ("indeed", re.compile(r"indeed\.[a-z.]+/(?:rc/clk|viewjob|pagead/clk)", re.IGNORECASE)),
    ("linkedin", re.compile(r"linkedin\.com/(?:comm/)?jobs/view/", re.IGNORECASE)),
]


def _decode_mime_header(value: str | None) -> str:
    """Decode MIME-encoded email headers into a clean string."""
    if not value:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(value):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(chunk)
    return "".join(parts).strip()


def _extract_email_body(msg: email.message.Message) -> tuple[str, str]:
    """Return (html_body, text_body) from an email Message."""
    html_parts: list[str] = []
    text_parts: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition", "")).lower()
            if "attachment" in disp:
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if ctype == "text/html":
                html_parts.append(decoded)
            elif ctype == "text/plain":
                text_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_parts.append(decoded)
            else:
                text_parts.append(decoded)

    return "\n".join(html_parts), "\n".join(text_parts)


def _detect_platform(url: str, sender: str, subject: str) -> str | None:
    """Identify whether a link/email belongs to Naukri, Indeed, or LinkedIn."""
    for platform, pattern in _PLATFORM_URL_RULES:
        if pattern.search(url):
            return platform
    combined = f"{sender} {subject}".lower()
    for platform in ("naukri", "indeed", "linkedin"):
        if platform in combined and url.startswith("http"):
            parsed = urlparse(url)
            if platform in parsed.netloc.lower():
                return platform
    return None


def parse_alert_email_html(
    html_body: str,
    sender: str = "",
    subject: str = "",
    received_at: str = "",
) -> list[JobPosting]:
    """Extract JobPosting entries from a Naukri, Indeed, or LinkedIn alert HTML body."""
    if not html_body:
        return []

    soup = BeautifulSoup(html_body, "html.parser")
    jobs: list[JobPosting] = []
    seen_urls: set[str] = set()

    for anchor in soup.select("a[href]"):
        href = str(anchor.get("href", "")).strip()
        if not href.startswith("http"):
            continue
        platform = _detect_platform(href, sender, subject)
        if not platform:
            continue

        clean_url = href.split("&utm_")[0]
        if clean_url in seen_urls:
            continue

        title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        if len(title) < 4 or title.lower() in {"apply", "apply now", "view job", "see more", "unsubscribe"}:
            continue

        # Capture surrounding container text as description/location context
        parent = anchor.find_parent(["tr", "div", "li", "td"])
        context = re.sub(r"\s+", " ", parent.get_text(" ", strip=True)) if parent else title

        seen_urls.add(clean_url)
        jobs.append(
            JobPosting(
                title=title[:120],
                company=f"{platform.title()} Alert",
                location="",
                url=clean_url,
                source=f"email:{platform}",
                description=context[:1000],
                posted_at=received_at,
                remote="remote" in context.lower(),
            )
        )

    return jobs


def fetch_email_alerts(lookback_days: int = 7, folder: str = "INBOX", limit: int = 50) -> SourceResult:
    """Fetch and parse Naukri, Indeed, and LinkedIn job alert emails via IMAP."""
    imap_email = os.getenv("IMAP_EMAIL", "").strip()
    imap_password = os.getenv("IMAP_APP_PASSWORD", "").strip()
    imap_host = os.getenv("IMAP_HOST", "imap.gmail.com").strip()
    imap_port = int(os.getenv("IMAP_PORT", "993"))

    if not imap_email or not imap_password:
        return SourceResult(
            source="email_alerts",
            warning="IMAP_EMAIL / IMAP_APP_PASSWORD not set in .env; skipped.",
        )

    jobs: list[JobPosting] = []
    since_date = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%d-%b-%Y")

    try:
        with imaplib.IMAP4_SSL(imap_host, imap_port) as mail:
            mail.login(imap_email, imap_password)
            mail.select(folder, readonly=True)

            # Search recent emails from Naukri, Indeed, or LinkedIn
            criteria = f'(SINCE "{since_date}" OR OR FROM "naukri" FROM "indeed" FROM "linkedin")'
            status, msg_nums = mail.search(None, criteria)
            if status != "OK" or not msg_nums or not msg_nums[0]:
                return SourceResult(source="email_alerts", jobs=[])

            ids = msg_nums[0].split()[-limit:]
            for msg_id in reversed(ids):
                res_status, data = mail.fetch(msg_id, "(RFC822)")
                if res_status != "OK" or not data or not isinstance(data[0], tuple):
                    continue
                msg = email.message_from_bytes(data[0][1])
                sender = _decode_mime_header(msg.get("From"))
                subject = _decode_mime_header(msg.get("Subject"))
                received_at = _decode_mime_header(msg.get("Date"))
                html_body, text_body = _extract_email_body(msg)
                body = html_body or text_body
                jobs.extend(parse_alert_email_html(body, sender, subject, received_at))
    except Exception as exc:  # noqa: BLE001
        return SourceResult(source="email_alerts", jobs=jobs, warning=f"IMAP error: {exc}")

    return SourceResult(source="email_alerts", jobs=jobs)
