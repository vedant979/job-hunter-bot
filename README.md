# Job Hunter Bot

Automated job discovery, JD-fit scoring, and tailored resume/cover-letter notes across **Naukri**, **Indeed**, **LinkedIn**, and **Direct Company Career Boards** (Greenhouse, Lever, Ashby).

## Quick Start

1. **Customize your JD & skills** in `profile.yaml` and paste your resume or target JD into `resume.txt`.
2. *(Optional)* Copy `.env.example` to `.env` and add:
   - `RAPIDAPI_KEY` (for JSearch API) or `SERPAPI_KEY` (for Google Jobs) — recommended if Naukri/Indeed block direct scraping with anti-bot/Cloudflare challenges.
   - `GEMINI_API_KEY` — optional, for AI-personalized cover letters (works offline with built-in templates if omitted).
3. Run the bot:
   ```powershell
   python main.py
   ```

## CLI Options

- `python main.py --include-seen` — show all matching jobs, including ones seen in earlier runs.
- `python main.py --no-llm` — use fast offline cover letter templates only.
- `python main.py --top 30` — show top 30 matches in the terminal table.

## Outputs

- **Terminal CLI**: Ranked table of matched jobs + source status/warnings.
- **CSV**: `reports/jobs_YYYY-MM-DD_HHMMSS.csv`
- **Markdown**: `reports/jobs_YYYY-MM-DD_HHMMSS.md` (includes tailored resume notes and cover letter drafts for each match).
- **SQLite Deduplication**: `data/jobs.db` tracks seen jobs so you only see fresh listings on subsequent runs.
