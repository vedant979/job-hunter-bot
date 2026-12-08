"""Tailored resume notes and cover letter draft generator."""

from __future__ import annotations

import os
from typing import Any
import requests
from job_hunter.models import ScoredJob


def _build_local_tailoring(scored: ScoredJob, profile: dict[str, Any]) -> tuple[list[str], str]:
    """Generate deterministic resume tailoring notes and cover letter draft."""
    candidate = profile.get("candidate") or {}
    name = candidate.get("name", "Candidate")
    years = candidate.get("years_experience", "")
    summary = str(candidate.get("summary", "")).strip()
    job = scored.job

    notes: list[str] = []
    if scored.matched_must_have:
        notes.append(
            f"Highlight core skills prominently in your top summary/bullets: {', '.join(scored.matched_must_have)}."
        )
    if scored.matched_nice_to_have:
        notes.append(
            f"Include project metrics demonstrating: {', '.join(scored.matched_nice_to_have)}."
        )
    if scored.missing_must_have:
        notes.append(
            f"Gap check: JD mentions {', '.join(scored.missing_must_have)} — add relevant experience or adjacent projects if applicable."
        )
    if not scored.role_match:
        notes.append(
            f"Title alignment: tailor your headline toward '{job.title}' if your background fits."
        )

    matched_all = scored.matched_must_have + scored.matched_nice_to_have
    skills_phrase = ", ".join(matched_all[:5]) if matched_all else "software engineering and problem-solving"
    exp_phrase = f"with {years}+ years of experience" if years else ""

    cover_letter = (
        f"Dear {job.company} Hiring Team,\n\n"
        f"I am excited to apply for the {job.title} position at {job.company}. "
        f"As an engineer {exp_phrase}, I bring hands-on experience in {skills_phrase}. "
        f"{summary}\n\n"
        f"My background aligns closely with your requirements for {job.title}, and I would welcome "
        f"the opportunity to contribute to {job.company}'s engineering team.\n\n"
        f"Best regards,\n{name}"
    ).strip()

    return notes, cover_letter


def _try_gemini_cover_letter(
    scored: ScoredJob, profile: dict[str, Any], resume_text: str
) -> str | None:
    """Optionally generate a tailored cover letter via Gemini API if GEMINI_API_KEY is set."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    candidate = profile.get("candidate") or {}
    prompt = (
        f"Write a concise, 150-word tailored cover letter for {candidate.get('name', 'the candidate')} "
        f"applying to {scored.job.title} at {scored.job.company}.\n"
        f"Matched skills: {', '.join(scored.matched_must_have + scored.matched_nice_to_have)}.\n"
        f"Candidate summary: {candidate.get('summary', '')}\n"
        f"Resume snippet: {resume_text[:1200]}\n"
        f"Job description snippet: {scored.job.description[:1500]}"
    )
    try:
        resp = requests.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
            params={"key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=20,
        )
        if resp.status_code == 200:
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:  # noqa: BLE001
        return None
    return None


def enrich_with_tailoring(
    scored: ScoredJob,
    profile: dict[str, Any],
    resume_text: str = "",
    use_llm: bool = True,
) -> ScoredJob:
    """Populate resume_notes and cover_letter_draft on a ScoredJob."""
    notes, draft = _build_local_tailoring(scored, profile)
    if use_llm:
        llm_draft = _try_gemini_cover_letter(scored, profile, resume_text)
        if llm_draft:
            draft = llm_draft
    scored.resume_notes = notes
    scored.cover_letter_draft = draft
    return scored
