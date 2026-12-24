import json
from io import BytesIO
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from sponsor_sync.connectors import JobQuery, TheJobsApiConnector

ROW = {
    "id": 7,
    "country": "GB",
    "title": "Data Analyst",
    "organization": "Example",
    "locations": [{"label": "London"}, {"label": "Bristol"}],
    "employment_types": ["FULL_TIME"],
    "url": "https://example.org/jobs/7",
    "description_text": "Build dashboards.\nContract type: Permanent",
    "salary": {"min": 0, "max": 51000, "currency": "GBP", "period": "YEAR"},
}


def page(*rows, cursor=None):
    return BytesIO(json.dumps({"jobs": rows, "next_cursor": cursor}).encode())


def connector(*pages, max_pages=1):
    client = TheJobsApiConnector("test-only", max_pages=max_pages)
    client._client = Mock()
    client._client.open.side_effect = pages
    client._limiter = Mock()
    return client


def test_pagination_and_mapping():
    client = connector(
        page(ROW, cursor="a+b"), page(ROW, dict(ROW, id=8), cursor="a+b"), max_pages=3
    )
    jobs = client.fetch_jobs(JobQuery("data & insights", "London", 2))
    assert [j.job_id for j in jobs] == ["thejobsapi:7", "thejobsapi:8"]
    job = jobs[0]
    assert job.source_job_id == "7" and job.company == "Example"
    assert job.location == "London; Bristol" and job.is_permanent
    assert job.salary_min_gbp is None and job.salary_max_gbp == 51000
    assert job.passes_salary_threshold and job.salary_period == "annual"
    assert str(job.url) == ROW["url"] and job.posted_at is None
    assert client._limiter.wait.call_count == 2
    for i, call in enumerate(client._client.open.call_args_list):
        req = call.args[0]
        assert req.get_header("Authorization") == "Bearer test-only"
        assert req.full_url.startswith("https://api.thejobsapi.com/v1/jobs?")
        expected = {
            "q": ["data & insights"],
            "city": ["London"],
            "country": ["GB"],
            "description": ["text"],
            "limit": ["2"],
        }
        if i:
            expected["cursor"] = ["a+b"]
        assert parse_qs(urlsplit(req.full_url).query) == expected


@pytest.mark.parametrize(("currency", "period"), [("USD", "YEAR"), ("GBP", "MONTH")])
def test_uk_only_and_no_inferred_permanence_or_annual_salary(currency, period):
    row = dict(
        ROW,
        description_text="Full time",
        salary={"currency": currency, "period": period, "max": 60000},
    )
    client = connector(
        page(
            row,
            dict(ROW, id=9, country="US"),
            dict(ROW, id=10, description_text=None),
            cursor="more",
        )
    )
    (job,) = client.fetch_jobs(JobQuery("Data", "UK"))
    assert not job.is_permanent and job.employment_type == "full_time"
    assert job.salary_max_gbp is None and not job.passes_salary_threshold
    assert "city=" not in client._client.open.call_args.args[0].full_url
    client._client.open.assert_called_once()


def test_rate_limit_stops_search():
    client = connector(
        HTTPError("https://example.org", 429, "Slow down", {}, None), max_pages=3
    )
    with pytest.raises(HTTPError):
        client.fetch_jobs(JobQuery("Data", "London"))
    client._client.open.assert_called_once()


def test_empty_page_can_have_more_and_mixed_contracts_are_not_permanent():
    row = dict(ROW, employment_types=["FULL_TIME", "TEMPORARY"])
    client = connector(page(cursor="next"), page(row), max_pages=2)
    (job,) = client.fetch_jobs(JobQuery("analyst", ""))
    assert not job.is_permanent
