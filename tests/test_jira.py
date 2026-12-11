import httpx
import pytest

from jira import JiraAPIClient


@pytest.mark.parametrize("request_delay", [0.0, 0.5])
def test_request_delay_applies_across_endpoints_and_search_pages(
    monkeypatch: pytest.MonkeyPatch, request_delay: float
) -> None:
    """Apply the configured pause between Jira requests, including search pages."""
    now = 10.0
    requests = []
    waits = []

    def sleep(seconds: float) -> None:
        """Advance the clock by the requested pause."""
        nonlocal now
        waits.append(seconds)
        now += seconds

    def request(
        client: httpx.Client, method: str, url: str, *, json: dict | None
    ) -> httpx.Response:
        """Return a Jira response after simulating network time."""
        nonlocal now
        requests.append((method, url))
        now += 0.125
        return httpx.Response(
            200,
            json=[] if json is None else {"total": 2, "startAt": json["startAt"]},
            request=httpx.Request(method, client.base_url.join(url)),
        )

    monkeypatch.setattr("jira.client.monotonic", lambda: now)
    monkeypatch.setattr("jira.client.sleep", sleep)
    monkeypatch.setattr(httpx.Client, "request", request)
    jira = JiraAPIClient("https://jira.example.com", "test-token", request_delay=request_delay)

    assert jira.fields() == []
    assert [page["startAt"] for page in jira.search_all("project = TEST", max_results=1)] == [0, 1]
    assert requests == [
        ("GET", "/rest/api/2/field"),
        ("POST", "/rest/api/2/search"),
        ("POST", "/rest/api/2/search"),
    ]
    assert waits == ([0.5, 0.5] if request_delay else [])
