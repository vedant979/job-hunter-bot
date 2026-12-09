"""Adapters for Naukri, Indeed, LinkedIn, and optional aggregator APIs."""

from __future__ import annotations

import os
from urllib.parse import quote_plus
from bs4 import BeautifulSoup
from job_hunter.models import JobPosting, SourceResult
from job_hunter.sources.base import build_session, looks_like_antibot_block, strip_html


def fetch_linkedin_public(queries: list[str], location: str = "", limit: int = 25) -> SourceResult:
    """Fetch public LinkedIn guest job listings; reports cleanly if rate-limited."""
    session = build_session()
    jobs: list[JobPosting] = []
    warnings: list[str] = []

    for query in queries:
        url = (
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
            f"?keywords={quote_plus(query)}&location={quote_plus(location)}&start=0"
        )
        try:
            resp = session.get(url, timeout=15)
            if looks_like_antibot_block(resp.status_code, resp.text):
                warnings.append(f"LinkedIn blocked/rate-limited request (HTTP {resp.status_code}).")
                break
            soup = BeautifulSoup(resp.text, "html.parser")
            cards = soup.select("li")
            for card in cards[:limit]:
                title_el = card.select_one("h3.base-search-card__title")
                company_el = card.select_one("h4.base-search-card__subtitle")
                loc_el = card.select_one("span.job-search-card__location")
                link_el = card.select_one("a.base-card__full-link")
                time_el = card.select_one("time")
                if not title_el or not link_el:
                    continue
                loc_text = loc_el.get_text(strip=True) if loc_el else ""
                jobs.append(
                    JobPosting(
                        title=title_el.get_text(strip=True),
                        company=company_el.get_text(strip=True) if company_el else "Unknown",
                        location=loc_text,
                        url=link_el.get("href", "").split("?")[0],
                        source="linkedin",
                        description=f"{title_el.get_text(strip=True)} at {company_el.get_text(strip=True) if company_el else ''}".strip(),
                        posted_at=time_el.get("datetime", "") if time_el else "",
                        remote="remote" in loc_text.lower(),
                    )
                )
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"LinkedIn error: {exc}")

    return SourceResult(source="linkedin", jobs=jobs, warning=" ".join(warnings))


def fetch_naukri_public(queries: list[str], location: str = "", limit: int = 25) -> SourceResult:
    """Fetch Naukri public job listings; reports cleanly if anti-bot protection triggers."""
    session = build_session()
    session.headers.update({"appid": "109", "systemid": "109"})
    jobs: list[JobPosting] = []
    warnings: list[str] = []

    for query in queries:
        url = (
            "https://www.naukri.com/jobapi/v3/search"
            f"?noOfResults={min(limit, 20)}&urlType=search_by_keyword&searchType=adv"
            f"&keyword={quote_plus(query)}&location={quote_plus(location)}"
        )
        try:
            resp = session.get(url, timeout=15)
            if looks_like_antibot_block(resp.status_code, resp.text):
                warnings.append(
                    f"Naukri returned anti-bot/access block (HTTP {resp.status_code}). "
                    "Use JSearch/SerpApi in .env or open Naukri in your browser."
                )
                break
            data = resp.json()
            for item in data.get("jobDetails", [])[:limit]:
                placeholders = item.get("placeholders") or []
                loc_val = next(
                    (p.get("label", "") for p in placeholders if p.get("type") == "location"),
                    location,
                )
                sal_val = next(
                    (p.get("label", "") for p in placeholders if p.get("type") == "salary"),
                    "",
                )
                jd_url = item.get("jdURL", "")
                if jd_url and not jd_url.startswith("http"):
                    jd_url = f"https://www.naukri.com{jd_url}"
                jobs.append(
                    JobPosting(
                        title=item.get("title", "").strip(),
                        company=item.get("companyName", "Unknown").strip(),
                        location=loc_val,
                        url=jd_url,
                        source="naukri",
                        description=strip_html(item.get("jobDescription", "")),
                        posted_at=item.get("footerPlaceholderLabel", ""),
                        remote="remote" in loc_val.lower(),
                        salary=sal_val,
                    )
                )
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Naukri error: {exc}")

    return SourceResult(source="naukri", jobs=jobs, warning=" ".join(warnings))


def fetch_indeed_public(queries: list[str], location: str = "", limit: int = 25) -> SourceResult:
    """Fetch Indeed public search page; reports cleanly if Cloudflare/CAPTCHA blocks it."""
    session = build_session()
    jobs: list[JobPosting] = []
    warnings: list[str] = []

    for query in queries:
        url = f"https://www.indeed.com/jobs?q={quote_plus(query)}&l={quote_plus(location)}"
        try:
            resp = session.get(url, timeout=15)
            if looks_like_antibot_block(resp.status_code, resp.text):
                warnings.append(
                    f"Indeed returned anti-bot/Cloudflare challenge (HTTP {resp.status_code}). "
                    "Enable JSearch or SerpApi in profile.yaml + .env for reliable Indeed results."
                )
                break
            soup = BeautifulSoup(resp.text, "html.parser")
            for card in soup.select("div.job_seen_beacon")[:limit]:
                title_el = card.select_one("h2.jobTitle span")
                comp_el = card.select_one("span[data-testid='company-name']")
                loc_el = card.select_one("div[data-testid='text-location']")
                link_el = card.select_one("h2.jobTitle a")
                if not title_el or not link_el:
                    continue
                href = link_el.get("href", "")
                full_url = href if href.startswith("http") else f"https://www.indeed.com{href}"
                loc_text = loc_el.get_text(strip=True) if loc_el else location
                jobs.append(
                    JobPosting(
                        title=title_el.get_text(strip=True),
                        company=comp_el.get_text(strip=True) if comp_el else "Unknown",
                        location=loc_text,
                        url=full_url,
                        source="indeed",
                        description=card.get_text(" ", strip=True),
                        remote="remote" in loc_text.lower(),
                    )
                )
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Indeed error: {exc}")

    return SourceResult(source="indeed", jobs=jobs, warning=" ".join(warnings))


def fetch_jsearch_api(
    queries: list[str],
    locations: list[str] | str = "",
    limit: int = 25,
    date_posted: str = "all",
    job_requirements: str = "",
) -> SourceResult:
    """Fetch aggregated jobs (Indeed, LinkedIn, Glassdoor, Naukri) via RapidAPI JSearch."""
    api_key = os.getenv("RAPIDAPI_KEY", "").strip()
    if not api_key:
        return SourceResult(source="jsearch", warning="RAPIDAPI_KEY not set in .env; skipped.")

    loc_list = [locations] if isinstance(locations, str) else (locations or [""])
    session = build_session()
    headers = {
        "X-RapidAPI-Key": api_key,
        "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
    }
    jobs: list[JobPosting] = []
    warnings: list[str] = []

    for location in loc_list:
        for query in queries:
            is_remote = "remote" in location.lower()
            clean_loc = location.replace("Remote", "").strip()
            q = f"{query} in {clean_loc}".strip() if clean_loc else query
            params: dict[str, str] = {"query": q, "page": "1", "num_pages": "1"}
            if date_posted and date_posted != "all":
                params["date_posted"] = date_posted
            if job_requirements:
                params["job_requirements"] = job_requirements
            if is_remote:
                params["work_from_home"] = "true"
            if any(c in location.lower() for c in ("india", "hyderabad", "bengaluru", "bangalore", "pune", "mumbai", "delhi", "chennai", "gurugram", "noida")):
                params["country"] = "in"
            try:
                resp = session.get(
                    "https://jsearch.p.rapidapi.com/search-v2",
                    headers=headers,
                    params=params,
                    timeout=30,
                )
                if resp.status_code != 200:
                    warnings.append(f"JSearch HTTP {resp.status_code}")
                    continue
                raw_data = resp.json().get("data", [])
                items = raw_data.get("jobs", []) if isinstance(raw_data, dict) else raw_data
                for item in items[:limit]:
                    loc_parts = [item.get("job_city", ""), item.get("job_country", "")]
                    loc_text = ", ".join(p for p in loc_parts if p)
                    jobs.append(
                        JobPosting(
                            title=item.get("job_title", "").strip(),
                            company=item.get("employer_name", "Unknown").strip(),
                            location=loc_text,
                            url=item.get("job_apply_link", ""),
                            source=f"jsearch:{item.get('job_publisher', 'web').lower()}",
                            description=item.get("job_description", ""),
                            posted_at=item.get("job_posted_at_datetime_utc", ""),
                            remote=bool(item.get("job_is_remote")) or is_remote,
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"JSearch error ({location}): {exc}")

    return SourceResult(source="jsearch", jobs=jobs, warning=" ".join(warnings))


def fetch_serpapi_jobs(
    queries: list[str],
    locations: list[str] | str = "",
    limit: int = 25,
    date_posted: str = "all",
) -> SourceResult:
    """Fetch Google Jobs (LinkedIn, Indeed, Naukri) via SerpApi."""
    api_key = os.getenv("SERPAPI_KEY", "").strip()
    if not api_key:
        return SourceResult(source="serpapi", warning="SERPAPI_KEY not set in .env; skipped.")

    loc_list = [locations] if isinstance(locations, str) else (locations or [""])
    session = build_session()
    jobs: list[JobPosting] = []
    warnings: list[str] = []

    for location in loc_list:
        for query in queries:
            is_remote = "remote" in location.lower()
            q = f"{query} remote" if is_remote and "remote" not in query.lower() else query
            api_loc = "India" if is_remote else location
            try:
                serp_params: dict[str, str] = {
                    "engine": "google_jobs",
                    "q": q,
                    "location": api_loc,
                    "api_key": api_key,
                }
                if date_posted and date_posted != "all":
                    serp_params["chips"] = f"date_posted:{date_posted}"
                resp = session.get(
                    "https://serpapi.com/search.json",
                    params=serp_params,
                    timeout=25,
                )
                if resp.status_code != 200:
                    warnings.append(f"SerpApi HTTP {resp.status_code}")
                    continue
                for item in resp.json().get("jobs_results", [])[:limit]:
                    apply_opts = item.get("apply_options") or []
                    apply_url = apply_opts[0].get("link", "") if apply_opts else ""
                    loc_text = item.get("location", "")
                    jobs.append(
                        JobPosting(
                            title=item.get("title", "").strip(),
                            company=item.get("company_name", "Unknown").strip(),
                            location=loc_text,
                            url=apply_url,
                            source=f"serpapi:{item.get('via', 'google').lower()}",
                            description=item.get("description", ""),
                            remote="remote" in loc_text.lower() or "work from home" in item.get("description", "").lower(),
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"SerpApi error ({location}): {exc}")

    return SourceResult(source="serpapi", jobs=jobs, warning=" ".join(warnings))
