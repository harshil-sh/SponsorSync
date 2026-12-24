# SponsorSync

SponsorSync is a Python project for ingesting candidate CV data and finding high-fit UK permanent roles.

## Security policy (secrets)

- **Never commit secrets** (API keys, tokens, passwords, private keys, credential files).
- Store local secrets in `.env` (or other local-only secret stores) and keep them out of version control.
- Use non-sensitive placeholders in `.env.example` for required configuration values.
- If a secret is committed by mistake, rotate it immediately and remove it from git history.

## Development

Install dev dependencies:

```bash
pip install -e .[dev]
```

Run checks:

```bash
ruff check .
pytest
```

## Optional UK search with The Jobs API

To use The [Jobs API](https://thejobsapi.com/), set `THEJOBSAPI_KEY` in your
environment with a key that has UK access. [Account searches](https://thejobsapi.com/docs/jobs)
use your allowance. The connector reads one page by default. Set `max_pages`
explicitly to follow more cursors. Use a city or leave the location empty
to search across the UK.

```python
import os
from sponsor_sync.connectors import JobQuery, TheJobsApiConnector

source = TheJobsApiConnector(os.environ["THEJOBSAPI_KEY"])
jobs = source.fetch_jobs(JobQuery("data analyst", "London", page_size=10))
```

Only yearly GBP figures count toward the salary threshold. The connector
looks for an explicit “Contract type: Permanent” line and does not infer
permanence from full-time hours or visa sponsorship from a UK location.

To inspect the response shape without a key, [try the free US sample](https://api.thejobsapi.com/v1/demo/jobs?limit=3).
Those listings stay outside UK searches. Run `pytest tests/test_thejobsapi.py`
to exercise the UK connector offline.
