---
name: job-crawler-local
description: Install and run a local recruitment-site crawler. Use when a user wants to crawl job pages on their own computer, configure CSS job fields, export JSON/CSV, or optionally sync nonempty results to DingTalk documents.
---

# Local Job Crawler

Run this skill on the user's own computer. Keep all files in the user's chosen
target directory and use only its `.venv`.

## First Use

Install to a user-selected directory (default: `~/job-crawler`):

```bash
python scripts/job_crawler.py install --target ~/job-crawler
```

Then register a recruitment URL:

```bash
python scripts/job_crawler.py register-url --target ~/job-crawler --url https://example.com/jobs
```

If the result is `needs_configuration`, inspect only public HTML and save
deterministic selectors with `configure-site`. If it reports CAPTCHA, login,
access denial, or another blocked status, report it and stop. Never bypass it.

## Daily Use

```bash
python scripts/job_crawler.py run-site --target ~/job-crawler --site example-com-jobs
```

Results are isolated under `data/sites/<site_id>/processed/` as JSON and CSV.
Recurring runs use saved selectors and rule cleaning only; they do not require AI.

## Optional DingTalk Documents

Local JSON/CSV works without DingTalk setup. To sync a nonempty result to a
DingTalk document, the user creates a local `.env` in the target directory with
their own DingTalk app credentials. Do not ask users to paste secrets in chat.
