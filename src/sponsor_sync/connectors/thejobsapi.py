"""Optional UK job search using The Jobs API."""

import json
import re
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from sponsor_sync.connectors.base import BaseConnector, JobQuery, RateLimiter
from sponsor_sync.models import JobPosting
from sponsor_sync.utilities import normalize_contract_type, normalize_title


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TheJobsApiConnector(BaseConnector):
    """Read up to max_pages pages per search, using the caller's allowance."""

    source_name = "thejobsapi"

    def __init__(self, api_key: str, *, max_pages: int = 1) -> None:
        if not api_key.strip() or max_pages < 1:
            raise ValueError("Provide an API key and a positive page limit")
        self._key = api_key.strip()
        self._max_pages = max_pages
        self._limiter = RateLimiter(1.0)
        self._client = build_opener(_NoRedirect())

    def fetch_jobs(self, query: JobQuery) -> list[JobPosting]:
        if not 1 <= query.page_size <= 1000:
            raise ValueError("page_size must be between 1 and 1000")
        params = {"country": "GB", "description": "text", "limit": str(query.page_size)}
        if query.keywords.strip():
            params["q"] = query.keywords.strip()
        if query.location.strip().casefold() not in {"", "uk", "gb", "united kingdom"}:
            params["city"] = query.location.strip()

        jobs: dict[str, JobPosting] = {}
        seen: set[str] = set()
        for _ in range(self._max_pages):
            request = Request(
                "https://api.thejobsapi.com/v1/jobs?" + urlencode(params),
                headers={"Authorization": f"Bearer {self._key}"},
            )
            self._limiter.wait()
            with self._client.open(request, timeout=20) as response:
                page = json.load(response)
            for row in page["jobs"]:
                if (
                    row.get("country") != "GB"
                    or not (row.get("description_text") or "").strip()
                ):
                    continue
                job = _map_job(row)
                jobs[job.job_id] = job
            cursor = page.get("next_cursor")
            if not cursor or cursor in seen:
                break
            seen.add(cursor)
            params["cursor"] = cursor
        return list(jobs.values())


def _map_job(row: dict) -> JobPosting:
    salary = row.get("salary") or {}
    annual = salary.get("currency") == "GBP" and salary.get("period") == "YEAR"
    low = (salary.get("min") or None) if annual else None
    high = (salary.get("max") or None) if annual else None
    kinds = row.get("employment_types") or []
    kind = normalize_contract_type(
        kinds[0].replace("_", " ") if len(kinds) == 1 else None
    )
    # Hours alone say nothing about contract duration.
    if set(kinds) <= {"FULL_TIME", "PART_TIME"} and re.search(
        r"^\s*contract type:[ \t]*permanent\s*$", row["description_text"], re.I | re.M
    ):
        kind = "permanent"
    places = [p["label"] for p in row.get("locations") or [] if p.get("label")]
    return JobPosting(
        job_id=f"thejobsapi:{row['id']}",
        source="thejobsapi",
        source_job_id=str(row["id"]),
        title=row["title"],
        normalized_title=normalize_title(row["title"]),
        company=row["organization"],
        location="; ".join(places) or "United Kingdom",
        employment_type=kind,
        is_permanent=kind == "permanent",
        salary_min_gbp=low,
        salary_max_gbp=high,
        salary_currency="GBP" if annual else None,
        salary_period="annual" if annual else None,
        passes_salary_threshold=max(low or 0, high or 0) > 45000,
        description=row["description_text"],
        url=row["url"],
        posted_at=row.get("posted_at"),
        scraped_at=datetime.now(timezone.utc),
    )
