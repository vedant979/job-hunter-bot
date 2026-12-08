"""Fetchers for direct company career boards (Greenhouse, Lever, Ashby)."""

from __future__ import annotations

from typing import Iterable
from job_hunter.models import JobPosting, SourceResult
from job_hunter.sources.base import build_session, strip_html


def fetch_greenhouse_boards(slugs: Iterable[str], limit_per_board: int = 25) -> SourceResult:
    """Fetch open jobs from Greenhouse public board JSON endpoints."""
    session = build_session()
    jobs: list[JobPosting] = []
    errors: list[str] = []

    for slug in slugs:
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                errors.append(f"{slug}: HTTP {resp.status_code}")
                continue
            data = resp.json()
            for item in data.get("jobs", [])[:limit_per_board]:
                location = (item.get("location") or {}).get("name", "")
                desc = strip_html(item.get("content", ""))
                jobs.append(
                    JobPosting(
                        title=item.get("title", "").strip(),
                        company=slug.replace("-", " ").title(),
                        location=location,
                        url=item.get("absolute_url", ""),
                        source="greenhouse",
                        description=desc,
                        posted_at=item.get("updated_at", ""),
                        remote="remote" in location.lower(),
                    )
                )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{slug}: {exc}")

    warning = f"Partial errors: {'; '.join(errors)}" if errors else ""
    return SourceResult(source="greenhouse", jobs=jobs, warning=warning)


def fetch_lever_boards(slugs: Iterable[str], limit_per_board: int = 25) -> SourceResult:
    """Fetch open jobs from Lever public postings API."""
    session = build_session()
    jobs: list[JobPosting] = []
    errors: list[str] = []

    for slug in slugs:
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                errors.append(f"{slug}: HTTP {resp.status_code}")
                continue
            data = resp.json()
            if not isinstance(data, list):
                continue
            for item in data[:limit_per_board]:
                cats = item.get("categories") or {}
                location = cats.get("location", "") or item.get("workplaceType", "")
                desc_parts = [
                    strip_html(item.get("descriptionPlain", "") or item.get("description", "")),
                    strip_html(item.get("additionalPlain", "") or item.get("additional", "")),
                ]
                jobs.append(
                    JobPosting(
                        title=item.get("text", "").strip(),
                        company=slug.replace("-", " ").title(),
                        location=location,
                        url=item.get("hostedUrl", ""),
                        source="lever",
                        description=" ".join(p for p in desc_parts if p),
                        posted_at=str(item.get("createdAt", "")),
                        remote="remote" in f"{location} {item.get('workplaceType', '')}".lower(),
                    )
                )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{slug}: {exc}")

    warning = f"Partial errors: {'; '.join(errors)}" if errors else ""
    return SourceResult(source="lever", jobs=jobs, warning=warning)


def fetch_ashby_boards(slugs: Iterable[str], limit_per_board: int = 25) -> SourceResult:
    """Fetch open jobs from Ashby public job-board API."""
    session = build_session()
    jobs: list[JobPosting] = []
    errors: list[str] = []

    for slug in slugs:
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                errors.append(f"{slug}: HTTP {resp.status_code}")
                continue
            data = resp.json()
            for item in data.get("jobs", [])[:limit_per_board]:
                location = item.get("location", "")
                desc = strip_html(item.get("descriptionPlain", "") or item.get("descriptionHtml", ""))
                jobs.append(
                    JobPosting(
                        title=item.get("title", "").strip(),
                        company=slug.replace("-", " ").title(),
                        location=location,
                        url=item.get("jobUrl", ""),
                        source="ashby",
                        description=desc,
                        posted_at=item.get("publishedAt", ""),
                        remote=bool(item.get("isRemote")) or "remote" in location.lower(),
                    )
                )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{slug}: {exc}")

    warning = f"Partial errors: {'; '.join(errors)}" if errors else ""
    return SourceResult(source="ashby", jobs=jobs, warning=warning)
