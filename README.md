# Job Crawler Local Skill

A portable, local-first skill package for collecting public job postings from configured recruitment sites.

The skill installs its runtime into a directory you choose. It does not modify the Python environment of other projects.

## Install

Copy or install the `job-crawler-local/` directory into the skills directory used by Codex, Claude, or another compatible agent. Then ask the agent to follow `SKILL.md`.

For a direct local installation:

```bash
python3 job-crawler-local/scripts/install.py --target ~/job-crawler-workspace
```

The installer creates `~/job-crawler-workspace/.venv` and installs only the bundled crawler dependencies there.

## Use

```bash
python3 job-crawler-local/scripts/job_crawler.py register-url \
  --target ~/job-crawler-workspace \
  --url "https://example.com/jobs"

python3 job-crawler-local/scripts/job_crawler.py configure-site \
  --target ~/job-crawler-workspace \
  --site-id example \
  --listing-selector ".job-card" \
  --title-selector ".job-title"

python3 job-crawler-local/scripts/job_crawler.py run-site \
  --target ~/job-crawler-workspace \
  --site-id example
```

The crawler writes JSON and CSV output under `data/sites/<site_id>/`. It uses a fixed 17-field schema and applies deterministic, rule-based cleaning by default, so routine crawling does not require an LLM API key.

Optional DingTalk document sync is available through the bundled `scripts/sync-dingtalk-doc.py` after configuring the required DingTalk credentials in the target workspace `.env` file. Never commit that file.

## Included Files

- `job-crawler-local/SKILL.md`: agent instructions and workflow.
- `job-crawler-local/scripts/install.py`: isolated target-local installer.
- `job-crawler-local/scripts/job_crawler.py`: command wrapper.
- `job-crawler-local/assets/job-crawler/`: crawler runtime, configuration, and utility scripts.

## Security and Scope

Only collect data that is publicly accessible and that you are authorized to access. Respect site terms, robots policies, rate limits, and applicable laws. The crawler reports blocked or anti-bot-protected sites instead of attempting to bypass protections.

## License

MIT. See [LICENSE](LICENSE).
