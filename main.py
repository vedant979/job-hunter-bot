"""CLI entrypoint for Job Hunter Bot."""

from __future__ import annotations

import argparse
from pathlib import Path
import webbrowser
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table
import yaml

from job_hunter.exporter import export_csv, export_markdown
from job_hunter.matcher import score_job
from job_hunter.models import JobPosting, ScoredJob, SourceResult
from job_hunter.resume_builder import generate_application_packets
from job_hunter.sources.company_boards import (
    fetch_ashby_boards,
    fetch_greenhouse_boards,
    fetch_lever_boards,
)
from job_hunter.sources.email_alerts import fetch_email_alerts
from job_hunter.sources.job_boards import (
    fetch_indeed_public,
    fetch_jsearch_api,
    fetch_linkedin_public,
    fetch_naukri_public,
    fetch_serpapi_jobs,
)
from job_hunter.storage import JobStore
from job_hunter.tailor import enrich_with_tailoring

BASE_DIR = Path(__file__).resolve().parent
console = Console()


def load_config(profile_path: Path, resume_path: Path) -> tuple[dict, str]:
    """Load profile.yaml and resume.txt."""
    profile = yaml.safe_load(profile_path.read_text(encoding="utf-8")) or {}
    resume_text = resume_path.read_text(encoding="utf-8") if resume_path.exists() else ""
    return profile, resume_text


def collect_jobs(
    profile: dict,
    date_posted: str = "all",
    remote_only: bool = False,
    max_exp: int | None = None,
) -> tuple[list[JobPosting], list[str]]:
    """Run all enabled job source adapters and deduplicate by URL/job_id."""
    search_cfg = profile.get("search") or {}
    sources_cfg = search_cfg.get("sources") or {}
    boards_cfg = search_cfg.get("company_boards") or {}
    queries = [str(q) for q in (search_cfg.get("queries") or ["Software Engineer"])]
    limit = int(search_cfg.get("max_results_per_source", 25))
    locations = [str(l) for l in (profile.get("locations") or [""])]
    primary_loc = locations[0] if locations else ""
    if remote_only:
        search_locations = ["Remote India", "Remote"]
    else:
        search_locations = [str(l) for l in (search_cfg.get("search_locations") or [primary_loc])]

    results: list[SourceResult] = []
    if sources_cfg.get("greenhouse", True) and boards_cfg.get("greenhouse"):
        results.append(fetch_greenhouse_boards(boards_cfg["greenhouse"], limit))
    if sources_cfg.get("lever", True) and boards_cfg.get("lever"):
        results.append(fetch_lever_boards(boards_cfg["lever"], limit))
    if sources_cfg.get("ashby", True) and boards_cfg.get("ashby"):
        results.append(fetch_ashby_boards(boards_cfg["ashby"], limit))
    if sources_cfg.get("naukri", False):
        results.append(fetch_naukri_public(queries, primary_loc, limit))
    if sources_cfg.get("indeed", False):
        results.append(fetch_indeed_public(queries, primary_loc, limit))
    if sources_cfg.get("linkedin", False):
        results.append(fetch_linkedin_public(queries, primary_loc, limit))
    if sources_cfg.get("jsearch_api", False):
        j_reqs = "under_3_years_experience" if max_exp is not None and max_exp <= 3 else ""
        results.append(
            fetch_jsearch_api(
                queries,
                search_locations,
                limit,
                date_posted=date_posted,
                job_requirements=j_reqs,
            )
        )
    if sources_cfg.get("serpapi", False):
        results.append(fetch_serpapi_jobs(queries, search_locations, limit, date_posted=date_posted))
    if sources_cfg.get("email_alerts", False):
        email_cfg = search_cfg.get("email_alerts") or {}
        results.append(
            fetch_email_alerts(
                lookback_days=int(email_cfg.get("lookback_days", 7)),
                folder=str(email_cfg.get("folder", "INBOX")),
                limit=limit,
            )
        )

    seen_ids: set[str] = set()
    unique_jobs: list[JobPosting] = []
    warnings: list[str] = []

    for res in results:
        if res.warning:
            warnings.append(f"[{res.source}] {res.warning}")
        for job in res.jobs:
            if job.job_id not in seen_ids:
                seen_ids.add(job.job_id)
                unique_jobs.append(job)

    return unique_jobs, warnings


def print_summary_table(scored_jobs: list[ScoredJob], top_n: int = 20) -> None:
    """Render a Rich table of top matched jobs in the terminal."""
    table = Table(title=f"Top {min(len(scored_jobs), top_n)} Matched Jobs")
    table.add_column("Score", justify="right", style="cyan", no_wrap=True)
    table.add_column("Title", style="bold")
    table.add_column("Company", style="green")
    table.add_column("Location")
    table.add_column("Source", style="magenta")
    table.add_column("Matched Skills")

    for s in scored_jobs[:top_n]:
        skills = ", ".join((s.matched_must_have + s.matched_nice_to_have)[:4])
        table.add_row(
            str(s.score),
            s.job.title[:42],
            s.job.company[:24],
            (s.job.location or "N/A")[:22],
            s.job.source,
            skills,
        )
    console.print(table)


def main() -> None:
    """Run the job-hunting pipeline."""
    parser = argparse.ArgumentParser(description="Job Hunter Bot")
    parser.add_argument("--profile", type=Path, default=BASE_DIR / "profile.yaml")
    parser.add_argument("--resume", type=Path, default=BASE_DIR / "resume.txt")
    parser.add_argument("--include-seen", action="store_true", help="Include previously seen jobs")
    parser.add_argument("--no-llm", action="store_true", help="Skip Gemini API even if key is set")
    parser.add_argument("--top", type=int, default=20, help="Max jobs to display in CLI table")
    parser.add_argument(
        "--open-top",
        type=int,
        default=0,
        help="Open top N matched apply URLs in your default browser for quick review",
    )
    parser.add_argument(
        "--packets",
        type=int,
        default=10,
        help="Generate tailored .docx resume + cover letter packets for top N jobs (0 to disable)",
    )
    parser.add_argument(
        "--packet-min-score",
        type=int,
        default=60,
        help="Minimum JD score required to generate an application packet",
    )
    parser.add_argument(
        "--recent",
        choices=["all", "today", "3days", "week", "month"],
        default="all",
        help="Filter API sources to recently posted jobs",
    )
    parser.add_argument(
        "--remote-only",
        action="store_true",
        help="Search and keep only remote / work-from-home jobs",
    )
    parser.add_argument(
        "--max-exp",
        type=int,
        default=None,
        help="Exclude senior/lead roles and jobs requiring more than N+1 years of experience",
    )
    args = parser.parse_args()

    load_dotenv(BASE_DIR / ".env")
    profile, resume_text = load_config(args.profile, args.resume)
    if args.remote_only:
        profile["remote_only"] = True
    min_score = int(profile.get("min_score", 25))

    console.print("[bold blue]Fetching jobs from configured sources...[/bold blue]")
    jobs, warnings = collect_jobs(
        profile,
        date_posted=args.recent,
        remote_only=args.remote_only,
        max_exp=args.max_exp,
    )
    console.print(f"Fetched [bold]{len(jobs)}[/bold] unique job postings.")

    for w in warnings:
        console.print(f"[yellow]Warning:[/yellow] {w}")

    store = JobStore(BASE_DIR / "data" / "jobs.db")
    scored: list[ScoredJob] = []
    for job in jobs:
        if not args.include_seen and store.is_seen(job.job_id):
            continue
        s = score_job(job, profile, resume_text, max_exp_years=args.max_exp)
        if s.score >= min_score:
            enrich_with_tailoring(s, profile, resume_text, use_llm=not args.no_llm)
            scored.append(s)

    scored.sort(key=lambda item: item.score, reverse=True)
    if scored:
        store.mark_seen(scored)

    print_summary_table(scored, top_n=args.top)

    reports_dir = BASE_DIR / "reports"
    csv_path = export_csv(scored, reports_dir)
    md_path = export_markdown(scored, warnings, reports_dir)
    console.print(f"\n[green]CSV report saved:[/green] {csv_path}")
    console.print(f"[green]Markdown report + tailoring saved:[/green] {md_path}")

    if args.packets > 0 and scored:
        packet_dirs = generate_application_packets(
            scored,
            profile,
            resume_text,
            BASE_DIR / "applications",
            max_packets=args.packets,
            min_score=args.packet_min_score,
        )
        if packet_dirs:
            console.print(
                f"[green]Generated {len(packet_dirs)} tailored ATS resume packets in:[/green] "
                f"{BASE_DIR / 'applications'}"
            )

    if args.open_top > 0 and scored:
        opened = 0
        for s in scored[: args.open_top]:
            if s.job.url:
                webbrowser.open_new_tab(s.job.url)
                opened += 1
        console.print(f"[cyan]Opened {opened} top job apply links in your browser.[/cyan]")


if __name__ == "__main__":
    main()
