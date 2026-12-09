"""JD-fit scoring engine comparing job postings against candidate profile & resume."""

from __future__ import annotations

import re
from typing import Any
from job_hunter.models import JobPosting, ScoredJob


def _contains_term(text: str, term: str) -> bool:
    """Case-insensitive whole-word/phrase check."""
    escaped = re.escape(term.strip().lower())
    return bool(re.search(rf"(?<!\w){escaped}(?!\w)", text))


def _extract_resume_keywords(resume_text: str) -> set[str]:
    """Extract meaningful technical/domain tokens from resume text."""
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#.\-]{2,}", resume_text.lower())
    stopwords = {
        "the", "and", "for", "with", "that", "this", "from", "your", "have",
        "are", "was", "were", "will", "using", "used", "built", "experience",
        "work", "role", "team", "paste", "full", "resume", "target", "job",
        "description", "here", "example",
    }
    return {t for t in tokens if t not in stopwords}


def _exceeds_experience_limit(title: str, description: str, max_years: int) -> bool:
    """Return True if the job clearly targets senior/lead roles or > max_years experience."""
    title_lower = title.lower()
    senior_markers = ("senior", "sr.", "sr ", "lead", "principal", "staff", "architect", "manager")
    if any(m in title_lower for m in senior_markers):
        return True

    combined = f"{title} {description}".lower()
    for match in re.finditer(r"\b(\d{1,2})\s*(?:\+|to\s*\d{1,2}|-\s*\d{1,2})?\s*(?:years?|yrs?)\b", combined):
        min_req = int(match.group(1))
        if min_req > max_years + 1:
            return True
    return False


def score_job(
    job: JobPosting,
    profile: dict[str, Any],
    resume_text: str = "",
    max_exp_years: int | None = None,
) -> ScoredJob:
    """Score a job posting from 0 to 100 against the candidate's profile and JD."""
    haystack = f"{job.title} {job.company} {job.location} {job.description}".lower()
    title_lower = job.title.lower()
    loc_lower = job.location.lower()

    skills_cfg = profile.get("skills") or {}
    must_have = [str(s) for s in (skills_cfg.get("must_have") or [])]
    nice_to_have = [str(s) for s in (skills_cfg.get("nice_to_have") or [])]
    avoid = [str(s) for s in (skills_cfg.get("avoid_keywords") or [])]

    target_roles = [str(r) for r in (profile.get("target_roles") or [])]
    locations = [str(l) for l in (profile.get("locations") or [])]
    remote_only = bool(profile.get("remote_only", False))

    # Avoid-keyword check
    if any(_contains_term(haystack, kw) for kw in avoid):
        return ScoredJob(job=job, score=0)

    # Remote-only filter
    if remote_only and not (job.remote or "remote" in loc_lower):
        return ScoredJob(job=job, score=0)

    # Experience-level filter (e.g. 2-3 years)
    if max_exp_years is not None and _exceeds_experience_limit(job.title, job.description, max_exp_years):
        return ScoredJob(job=job, score=0)

    matched_must = [s for s in must_have if _contains_term(haystack, s)]
    missing_must = [s for s in must_have if s not in matched_must]
    matched_nice = [s for s in nice_to_have if _contains_term(haystack, s)]

    role_match = any(r.lower() in title_lower for r in target_roles) if target_roles else True
    location_match = (
        any(loc.lower() in loc_lower for loc in locations) or job.remote
        if locations
        else True
    )

    # Weighted score breakdown (max 100):
    # - Must-have skills: 45 pts
    # - Nice-to-have skills: 25 pts
    # - Target role title match: 15 pts
    # - Location match: 10 pts
    # - Resume keyword overlap: 5 pts
    must_pts = (len(matched_must) / len(must_have) * 45) if must_have else 30.0
    nice_pts = (len(matched_nice) / len(nice_to_have) * 25) if nice_to_have else 15.0
    role_pts = 15.0 if role_match else 0.0
    loc_pts = 10.0 if location_match else 0.0

    resume_kws = _extract_resume_keywords(resume_text)
    if resume_kws:
        overlap = sum(1 for kw in resume_kws if kw in haystack)
        resume_pts = min(5.0, (overlap / max(len(resume_kws), 1)) * 15.0)
    else:
        resume_pts = 0.0

    total = max(0, min(100, round(must_pts + nice_pts + role_pts + loc_pts + resume_pts)))

    return ScoredJob(
        job=job,
        score=total,
        matched_must_have=matched_must,
        matched_nice_to_have=matched_nice,
        missing_must_have=missing_must,
        role_match=role_match,
        location_match=location_match,
    )
