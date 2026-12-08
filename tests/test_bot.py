"""Unit tests for Job Hunter Bot."""

from __future__ import annotations

from pathlib import Path
from job_hunter.exporter import export_csv, export_markdown
from job_hunter.matcher import score_job
from job_hunter.models import JobPosting
from job_hunter.resume_builder import generate_application_packets
from job_hunter.sources.base import looks_like_antibot_block
from job_hunter.sources.email_alerts import fetch_email_alerts, parse_alert_email_html
from job_hunter.storage import JobStore
from job_hunter.tailor import enrich_with_tailoring


SAMPLE_PROFILE = {
    "candidate": {"name": "Alex", "years_experience": 4, "summary": "Backend specialist."},
    "target_roles": ["Backend Engineer", "Python Developer"],
    "locations": ["Remote", "Bengaluru"],
    "remote_only": False,
    "skills": {
        "must_have": ["Python", "SQL"],
        "nice_to_have": ["FastAPI", "Docker"],
        "avoid_keywords": ["Unpaid"],
    },
}


def test_score_job_high_match() -> None:
    job = JobPosting(
        title="Senior Python Developer",
        company="Acme",
        location="Bengaluru",
        url="https://example.com/1",
        source="greenhouse",
        description="Looking for Python, SQL, FastAPI, and Docker experience.",
    )
    scored = score_job(job, SAMPLE_PROFILE, resume_text="Built FastAPI and Python services.")
    assert scored.score >= 85
    assert scored.matched_must_have == ["Python", "SQL"]
    assert scored.matched_nice_to_have == ["FastAPI", "Docker"]
    assert scored.missing_must_have == []


def test_score_job_avoid_keyword_zeros_score() -> None:
    job = JobPosting(
        title="Python Developer",
        company="Acme",
        location="Remote",
        url="https://example.com/2",
        source="indeed",
        description="Unpaid internship using Python and SQL.",
        remote=True,
    )
    scored = score_job(job, SAMPLE_PROFILE)
    assert scored.score == 0


def test_tailoring_and_exports(tmp_path: Path) -> None:
    job = JobPosting(
        title="Backend Engineer",
        company="BetaCorp",
        location="Remote",
        url="https://example.com/3",
        source="lever",
        description="Python and REST API role.",
        remote=True,
    )
    scored = score_job(job, SAMPLE_PROFILE)
    enrich_with_tailoring(scored, SAMPLE_PROFILE, use_llm=False)
    assert scored.resume_notes
    assert "BetaCorp" in scored.cover_letter_draft

    csv_path = export_csv([scored], tmp_path, tag="test")
    md_path = export_markdown([scored], ["[indeed] blocked"], tmp_path, tag="test")
    assert csv_path.exists()
    assert md_path.exists()
    assert "BetaCorp" in md_path.read_text(encoding="utf-8")


def test_job_store_deduplication(tmp_path: Path) -> None:
    db_path = tmp_path / "jobs.db"
    store = JobStore(db_path)
    job = JobPosting(
        title="Python Developer",
        company="Acme",
        location="Remote",
        url="https://example.com/4",
        source="ashby",
    )
    scored = score_job(job, SAMPLE_PROFILE)
    assert not store.is_seen(job.job_id)
    store.mark_seen([scored])
    assert store.is_seen(job.job_id)


def test_antibot_detection() -> None:
    assert looks_like_antibot_block(403, "Forbidden")
    assert looks_like_antibot_block(200, "<html>Please complete CAPTCHA to continue</html>")
    assert not looks_like_antibot_block(200, "<html>Senior Python Engineer</html>")


def test_parse_email_alerts_html() -> None:
    sample_html = """
    <html><body>
      <div>
        <a href="https://www.naukri.com/job-listings-dotnet-full-stack-12345?utm_source=alert">
          .NET Full Stack Developer - Hyderabad
        </a>
        <span>ASP.NET Core, C#, Angular, SQL</span>
      </div>
      <div>
        <a href="https://in.indeed.com/viewjob?jk=abc987">
          ASP.NET Core Angular Engineer (Remote)
        </a>
      </div>
      <div>
        <a href="https://www.naukri.com/job-listings-unsubscribe-999">Unsubscribe</a>
      </div>
    </body></html>
    """
    jobs = parse_alert_email_html(sample_html, sender="alerts@naukri.com", subject="Job Alert")
    assert len(jobs) == 2
    assert jobs[0].source == "email:naukri"
    assert "ASP.NET Core" in jobs[0].description
    assert jobs[1].source == "email:indeed"
    assert jobs[1].remote is True


def test_fetch_email_alerts_skips_when_unconfigured(monkeypatch) -> None:
    monkeypatch.delenv("IMAP_EMAIL", raising=False)
    monkeypatch.delenv("IMAP_APP_PASSWORD", raising=False)
    res = fetch_email_alerts()
    assert res.jobs == []
    assert "not set" in res.warning


def test_generate_application_packets(tmp_path: Path) -> None:
    sample_resume = (
        "Alex Doe\n"
        "Backend Engineer\n"
        "alex@example.com\n\n"
        "SKILLS\n"
        "Languages: Python, SQL\n\n"
        "EXPERIENCE\n"
        "Backend Engineer — Acme (2023 - Present)\n"
        "- Built FastAPI services with Python and SQL.\n"
        "- Managed Docker deployments.\n\n"
        "EDUCATION\n"
        "B.Tech CSE\n"
    )
    job = JobPosting(
        title="Python Developer",
        company="Acme",
        location="Remote",
        url="https://example.com/apply",
        source="serpapi:google",
        description="Looking for Python, SQL, FastAPI, Docker.",
        remote=True,
    )
    scored = score_job(job, SAMPLE_PROFILE, sample_resume)
    enrich_with_tailoring(scored, SAMPLE_PROFILE, sample_resume, use_llm=False)

    dirs = generate_application_packets(
        [scored], SAMPLE_PROFILE, sample_resume, tmp_path, max_packets=5, min_score=50
    )
    assert len(dirs) == 1
    packet = dirs[0]
    assert (packet / "Alex_Resume.docx").exists()
    assert (packet / "Cover_Letter.txt").exists()
    assert (packet / "Job_Packet.md").exists()


