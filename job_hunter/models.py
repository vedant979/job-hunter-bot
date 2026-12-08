"""Data models for job postings, source results, and scored matches."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib


@dataclass
class JobPosting:
    """Normalized representation of a job posting from any platform."""

    title: str
    company: str
    location: str
    url: str
    source: str
    description: str = ""
    posted_at: str = ""
    remote: bool = False
    salary: str = ""
    job_id: str = ""

    def __post_init__(self) -> None:
        if not self.job_id:
            raw = f"{self.source}|{self.company}|{self.title}|{self.url}".lower()
            self.job_id = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


@dataclass
class SourceResult:
    """Result returned by a job source adapter."""

    source: str
    jobs: list[JobPosting] = field(default_factory=list)
    warning: str = ""


@dataclass
class ScoredJob:
    """A job posting enriched with JD-fit score and tailoring notes."""

    job: JobPosting
    score: int
    matched_must_have: list[str] = field(default_factory=list)
    matched_nice_to_have: list[str] = field(default_factory=list)
    missing_must_have: list[str] = field(default_factory=list)
    role_match: bool = False
    location_match: bool = False
    resume_notes: list[str] = field(default_factory=list)
    cover_letter_draft: str = ""
