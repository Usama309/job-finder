import pytest

from src.location import classify_location, load_location_config
from src.sources.linkedin import LinkedInSource
from tests.helpers import make_job


@pytest.mark.parametrize("loc,snippet,expected", [
    ("Worldwide", "", "worldwide"),
    ("Anywhere in the World", "", "worldwide"),
    ("Pakistan", "", "pakistan"),
    ("Karachi, Sindh, Pakistan", "", "pakistan"),
    ("APAC", "", "pakistan"),
    ("Remote", "", "unspecified"),
    ("", "", "unspecified"),
    ("United States", "", None),
    ("Remote, UK", "", None),
    ("Remote — US", "", None),          # Adzuna style, em dash
    ("Remote (US)", "", None),          # JSearch style
    ("London — United Kingdom", "", None),
    ("Europe", "", None),
    ("LATAM", "", None),
    ("Worldwide", "Applicants must be authorized to work in the US", None),
    ("Remote", "USA only. W2 contract.", None),
    ("", "US only", None),
    ("Remote", "Open to candidates in the status only list", "unspecified"),
    ("Remote", "Paid via w2x forms", "unspecified"),
    ("Hybrid - Lahore", "", None),
    (None, "", "unspecified"),
    ("Remote - Worldwide", "", "worldwide"),
    ("Remote, Pakistan", "", "pakistan"),
    ("EMEA", "", None),
    ("Global (excluding US)", "", "worldwide"),
    ("Worldwide except Pakistan", "", None),
    ("Anywhere in the US", "", None),
    ("Anywhere, USA", "", None),
    ("Anywhere in Europe", "", None),
    ("Southeast Asia", "", None),
    ("Remote - India (Asia)", "", None),
    ("Asia", "", "pakistan"),
    ("Remote (Hybrid)", "", None),
    ("Hybrid Remote, Karachi", "", None),
    ("Remote", "US citizens only", None),
])
def test_classify_location(loc, snippet, expected):
    job = make_job(location=loc, description_snippet=snippet)
    assert classify_location(job, load_location_config()) == expected


def test_restriction_phrase_in_title_drops_job():
    job = make_job(title="HubSpot Admin (US citizens only)", location="Worldwide")
    assert classify_location(job, load_location_config()) is None


def test_linkedin_fetch_runs_worldwide_and_pakistan_searches(mocker, load_fixture):
    src = LinkedInSource()
    get = mocker.patch.object(src.http, "get", return_value=mocker.Mock(status_code=200, text=load_fixture("linkedin_response.html")))
    mocker.patch.object(src.http, "jitter")
    src.fetch(keyword="HubSpot", time_window_hours=6)
    locations = {c.kwargs["params"]["location"] for c in get.call_args_list}
    assert locations == {"Worldwide", "Pakistan"}
