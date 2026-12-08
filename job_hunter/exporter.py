"""Export matched jobs and tailored notes to CSV and Markdown reports."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from job_hunter.models import ScoredJob


def export_csv(scored_jobs: list[ScoredJob], output_dir: Path, tag: str | None = None) -> Path:
    """Write matched jobs to a timestamped CSV file."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = tag or datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = output_dir / f"jobs_{stamp}.csv"

    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Score",
            "Title",
            "Company",
            "Location",
            "Remote",
            "Source",
            "Matched Must-Have",
            "Matched Nice-to-Have",
            "Missing Must-Have",
            "URL",
            "Posted At",
        ])
        for s in scored_jobs:
            writer.writerow([
                s.score,
                s.job.title,
                s.job.company,
                s.job.location,
                "Yes" if s.job.remote else "No",
                s.job.source,
                ", ".join(s.matched_must_have),
                ", ".join(s.matched_nice_to_have),
                ", ".join(s.missing_must_have),
                s.job.url,
                s.job.posted_at,
            ])
    return path


def export_markdown(
    scored_jobs: list[ScoredJob],
    warnings: list[str],
    output_dir: Path,
    tag: str | None = None,
) -> Path:
    """Write matched jobs with tailored resume notes and cover letters to Markdown."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = tag or datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = output_dir / f"jobs_{stamp}.md"

    lines: list[str] = [
        f"# Job Hunter Report ({stamp})",
        "",
        f"Total matched jobs: **{len(scored_jobs)}**",
        "",
    ]

    if warnings:
        lines.append("## Source Warnings")
        for w in warnings:
            lines.append(f"- {w}")
        lines.append("")

    if not scored_jobs:
        lines.append("No new matching jobs found above your `min_score` threshold.")
    else:
        lines.append("## Top Matches & Tailoring Notes")
        lines.append("")
        for idx, s in enumerate(scored_jobs, start=1):
            lines.extend([
                f"### {idx}. {s.job.title} — {s.job.company} (Score: {s.score}/100)",
                f"- **Source:** {s.job.source} | **Location:** {s.job.location or 'N/A'} | **Remote:** {'Yes' if s.job.remote else 'No'}",
                f"- **Apply Link:** {s.job.url}",
                f"- **Matched Must-Have:** {', '.join(s.matched_must_have) or 'None'}",
                f"- **Matched Nice-to-Have:** {', '.join(s.matched_nice_to_have) or 'None'}",
                f"- **Missing Must-Have:** {', '.join(s.missing_must_have) or 'None'}",
                "",
                "**Resume Tailoring Notes:**",
            ])
            for note in s.resume_notes:
                lines.append(f"- {note}")
            lines.extend([
                "",
                "**Tailored Cover Letter Draft:**",
                "```text",
                s.cover_letter_draft,
                "```",
                "",
                "---",
                "",
            ])

    path.write_text("\n".join(lines), encoding="utf-8")
    return path
