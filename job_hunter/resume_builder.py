"""Per-job ATS-optimized .docx resume and application packet generator."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from job_hunter.models import ScoredJob


def _safe_slug(text: str, max_len: int = 36) -> str:
    """Sanitize a string for use in folder/file names."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return cleaned[:max_len] or "job"


def _extract_jd_terms(text: str) -> set[str]:
    """Extract lowercase technical/keyword tokens from a job description."""
    tokens = re.findall(r"[A-Za-z0-9.+#-]{2,}", text.lower())
    stopwords = {
        "the", "and", "for", "with", "that", "this", "from", "your", "have",
        "are", "was", "were", "will", "you", "our", "not", "but", "all",
        "can", "job", "role", "team", "work", "experience", "years", "strong",
        "good", "skills", "required", "preferred", "looking", "candidate",
    }
    return {t for t in tokens if t not in stopwords}


def _parse_resume_sections(resume_text: str) -> dict[str, Any]:
    """Parse resume.txt into contact, skills, experience blocks, and education."""
    lines = [line.strip() for line in resume_text.splitlines() if line.strip()]
    contact_line = lines[2] if len(lines) > 2 else ""

    skills: list[str] = []
    experiences: list[dict[str, Any]] = []
    education: list[str] = []
    section = ""
    current_exp: dict[str, Any] | None = None

    for line in lines:
        upper = line.upper()
        if upper in {"SKILLS", "TECHNICAL SKILLS"}:
            section = "skills"
            continue
        if upper in {"EXPERIENCE", "PROFESSIONAL EXPERIENCE"}:
            section = "experience"
            continue
        if upper in {"EDUCATION"}:
            section = "education"
            continue

        if section == "skills":
            if ":" in line:
                _, vals = line.split(":", 1)
                skills.extend(s.strip() for s in vals.split(",") if s.strip())
            else:
                skills.extend(s.strip() for s in line.split(",") if s.strip())
        elif section == "experience":
            if line.startswith("- "):
                if current_exp is not None:
                    current_exp["bullets"].append(line[2:].strip())
            else:
                current_exp = {"header": line, "bullets": []}
                experiences.append(current_exp)
        elif section == "education":
            education.append(line)

    return {
        "contact": contact_line,
        "skills": skills,
        "experiences": experiences,
        "education": education,
    }


def _rank_by_jd_relevance(items: list[str], jd_terms: set[str]) -> list[str]:
    """Sort verified items so JD-relevant ones appear first, preserving original order on ties."""
    def score_item(item: str) -> int:
        item_lower = item.lower()
        return sum(1 for term in jd_terms if term in item_lower)

    return sorted(items, key=score_item, reverse=True)


def _add_section_heading(doc: Document, title: str) -> None:
    """Add a clean, ATS-friendly section heading."""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(title.upper())
    run.bold = True
    run.font.size = Pt(11)
    run.font.color.rgb = RGBColor(0x1F, 0x3A, 0x60)


def build_tailored_docx(
    scored: ScoredJob,
    profile: dict[str, Any],
    resume_text: str,
    output_path: Path,
) -> int:
    """Generate a single-column ATS-friendly .docx resume tailored to the JD.

    Returns an estimated ATS keyword alignment percentage based strictly on
    verified skills and experience from profile/resume.txt.
    """
    candidate = profile.get("candidate") or {}
    name = str(candidate.get("name", "Candidate"))
    email = str(candidate.get("email", ""))
    summary = str(candidate.get("summary", "")).strip()

    parsed = _parse_resume_sections(resume_text)
    jd_text = f"{scored.job.title} {scored.job.description}"
    jd_terms = _extract_jd_terms(jd_text)

    # Combine verified skills without duplicates, prioritizing JD-matched ones
    all_verified_skills = list(
        dict.fromkeys(
            parsed["skills"]
            + [str(s) for s in ((profile.get("skills") or {}).get("must_have") or [])]
            + [str(s) for s in ((profile.get("skills") or {}).get("nice_to_have") or [])]
        )
    )
    ranked_skills = _rank_by_jd_relevance(all_verified_skills, jd_terms)

    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.55)
        sec.bottom_margin = Inches(0.55)
        sec.left_margin = Inches(0.65)
        sec.right_margin = Inches(0.65)

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)

    # Header
    h_name = doc.add_paragraph()
    h_name.paragraph_format.space_after = Pt(2)
    r_name = h_name.add_run(name.upper())
    r_name.bold = True
    r_name.font.size = Pt(16)

    contact_text = parsed["contact"] or email
    if contact_text:
        p_contact = doc.add_paragraph(contact_text)
        p_contact.paragraph_format.space_after = Pt(4)

    # Tailored Professional Summary (factual, aligned to target role + matched skills)
    _add_section_heading(doc, "Professional Summary")
    matched = scored.matched_must_have + scored.matched_nice_to_have
    focus = ", ".join(matched[:6]) if matched else ".NET, ASP.NET Core, C#, Angular, and SQL"
    tailored_summary = (
        f"Targeting {scored.job.title} roles. {summary} "
        f"Core strengths aligned to this role: {focus}."
    ).strip()
    doc.add_paragraph(tailored_summary)

    # Technical Skills (reordered so JD-matched skills lead)
    if ranked_skills:
        _add_section_heading(doc, "Technical Skills")
        doc.add_paragraph(", ".join(ranked_skills))

    # Professional Experience (bullets ordered by JD relevance)
    if parsed["experiences"]:
        _add_section_heading(doc, "Professional Experience")
        for exp in parsed["experiences"]:
            p_hdr = doc.add_paragraph()
            p_hdr.paragraph_format.space_before = Pt(4)
            p_hdr.paragraph_format.space_after = Pt(2)
            r_hdr = p_hdr.add_run(exp["header"])
            r_hdr.bold = True

            for bullet in _rank_by_jd_relevance(exp["bullets"], jd_terms):
                p_b = doc.add_paragraph(bullet, style="List Bullet")
                p_b.paragraph_format.space_after = Pt(1.5)

    # Education
    if parsed["education"]:
        _add_section_heading(doc, "Education")
        for edu_line in parsed["education"]:
            doc.add_paragraph(edu_line)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))

    # Estimate ATS skill coverage against all JD-relevant skills in profile
    must_cnt = len(scored.matched_must_have) + len(scored.missing_must_have)
    if must_cnt > 0:
        must_ratio = len(scored.matched_must_have) / must_cnt
        nice_bonus = min(0.15, len(scored.matched_nice_to_have) * 0.03)
        return min(98, round((must_ratio * 0.85 + nice_bonus) * 100))
    return scored.score


def generate_application_packets(
    scored_jobs: list[ScoredJob],
    profile: dict[str, Any],
    resume_text: str,
    applications_dir: Path,
    max_packets: int = 10,
    min_score: int = 60,
) -> list[Path]:
    """Create per-job folders with tailored .docx resume, cover letter, and details."""
    candidate_name = _safe_slug(str((profile.get("candidate") or {}).get("name", "Candidate")))
    created_dirs: list[Path] = []

    eligible = [s for s in scored_jobs if s.score >= min_score][:max_packets]
    for s in eligible:
        folder_name = (
            f"{s.score:02d}_{_safe_slug(s.job.company, 22)}_{_safe_slug(s.job.title, 28)}"
        )
        packet_dir = applications_dir / folder_name
        packet_dir.mkdir(parents=True, exist_ok=True)

        docx_path = packet_dir / f"{candidate_name}_Resume.docx"
        ats_score = build_tailored_docx(s, profile, resume_text, docx_path)

        (packet_dir / "Cover_Letter.txt").write_text(
            s.cover_letter_draft, encoding="utf-8"
        )
        details = [
            f"# {s.job.title} — {s.job.company}",
            f"- **JD Match Score:** {s.score}/100",
            f"- **Estimated ATS Skill Alignment:** {ats_score}%",
            f"- **Location:** {s.job.location or 'N/A'} | **Remote:** {'Yes' if s.job.remote else 'No'}",
            f"- **Source:** {s.job.source}",
            f"- **Apply Link:** {s.job.url}",
            f"- **Matched Skills:** {', '.join(s.matched_must_have + s.matched_nice_to_have) or 'None'}",
            f"- **Missing Must-Have:** {', '.join(s.missing_must_have) or 'None'}",
            "",
            "## Resume Tailoring Notes",
            *[f"- {n}" for n in s.resume_notes],
        ]
        (packet_dir / "Job_Packet.md").write_text("\n".join(details), encoding="utf-8")
        created_dirs.append(packet_dir)

    return created_dirs
