from abc import ABC, abstractmethod
from collections.abc import Iterator
from time import monotonic, sleep
from typing import Any

import httpx

from app.resources import Issue

from .config import JiraAPIConfig


class ABCJiraAPIClient(ABC):
    """Define the Jira API client interface."""

    @abstractmethod
    def me(self) -> dict[str, Any]:
        """Fetch information about the authenticated Jira user."""

    @abstractmethod
    def issue(self, key: str) -> Issue:
        """Fetch a Jira issue by its issue key."""

    @abstractmethod
    def search(
        self,
        jql: str,
        fields: list[str] | None = None,
        start_at: int = 0,
        max_results: int = 50,
    ) -> dict[str, Any]:
        """Search Jira issues using JQL."""

    @abstractmethod
    def search_all(
        self,
        jql: str,
        fields: list[str] | None = None,
        max_results: int = 100,
    ) -> Iterator[dict[str, Any]]:
        """Yield all Jira search pages using JQL."""

    @abstractmethod
    def issue_url(self, key: str) -> str:
        """Build a browser URL for a Jira issue key."""

    @abstractmethod
    def fields(self) -> list[Any]:
        """Fetch Jira field metadata."""


class JiraAPIClient(ABCJiraAPIClient):
    """HTTP client for Jira REST API endpoints used by the exporter."""

    def __init__(self, base_url: str, api_token: str, *, request_delay: float = 0.0) -> None:
        """Initialize class instance."""
        self.base_url = base_url.rstrip("/")
        self.api_token = api_token
        self._request_delay = request_delay
        self._next_request_at = 0.0

    @classmethod
    def from_config(cls, config: JiraAPIConfig, *, request_delay: float = 0.0) -> "JiraAPIClient":
        """Create a JiraAPIClient from a JiraAPIConfig."""
        if not config.base_url:
            raise RuntimeError("JIRA_BASE_URL not set")

        if not config.api_token:
            raise RuntimeError("JIRA_API_TOKEN not set")

        return cls(config.base_url, config.api_token, request_delay=request_delay)

    def me(self) -> dict[str, Any]:
        """Fetch information about the authenticated Jira user."""
        return self._get("/rest/api/2/myself")

    def issue(self, key: str) -> Issue:
        """Fetch a Jira issue by its issue key."""
        payload = self._get(f"/rest/api/2/issue/{key}")
        return Issue(raw=payload, url=self.issue_url(key))

    def search(
        self,
        jql: str,
        fields: list[str] | None = None,
        start_at: int = 0,
        max_results: int = 50,
    ) -> dict[str, Any]:
        """Search Jira issues using JQL."""
        payload: dict[str, Any] = {
            "jql": jql,
            "startAt": start_at,
            "maxResults": max_results,
        }
        if fields is not None:
            payload["fields"] = fields

        return self._post("/rest/api/2/search", payload)

    def search_all(
        self,
        jql: str,
        fields: list[str] | None = None,
        max_results: int = 100,
    ) -> Iterator[dict[str, Any]]:
        """Yield all Jira search pages using JQL."""
        start_at = 0
        while True:
            payload = self.search(
                jql,
                fields=fields,
                start_at=start_at,
                max_results=max_results,
            )
            yield payload

            total = payload.get("total")
            if not isinstance(total, int):
                raise RuntimeError("Unexpected Jira search response")

            start_at += max_results
            if start_at >= total:
                return

    def issue_url(self, key: str) -> str:
        """Build a browser URL for a Jira issue key."""
        return f"{self.base_url}/browse/{key}"

    def fields(self) -> list[Any]:
        """Fetch Jira field metadata."""
        fields = self._request_json("GET", "/rest/api/2/field")
        if not isinstance(fields, list):
            raise RuntimeError("Unexpected Jira fields response")
        return fields

    def _get(self, url: str) -> dict[str, Any]:
        """Fetch a Jira endpoint and require a JSON object response."""
        payload = self._request_json("GET", url)
        if not isinstance(payload, dict):
            raise RuntimeError(f"Unexpected Jira response for {url}")
        return payload

    def _post(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Post to a Jira endpoint and require a JSON object response."""
        response_payload = self._request_json("POST", url, json=payload)
        if not isinstance(response_payload, dict):
            raise RuntimeError(f"Unexpected Jira response for {url}")
        return response_payload

    def _request_json(
        self, method: str, url: str, *, json: dict[str, Any] | None = None
    ) -> dict[str, Any] | list[Any]:
        """Wait for the next request slot and decode the Jira response."""
        with httpx.Client(**self._default_request_params) as client:
            remaining = self._next_request_at - monotonic()
            if remaining > 0:
                sleep(remaining)

            try:
                response = client.request(method, url, json=json)
            finally:
                self._next_request_at = monotonic() + self._request_delay

            response.raise_for_status()
            return response.json()

    @property
    def _default_request_params(self) -> dict[str, Any]:
        """Return the default request parameters."""
        return {
            "base_url": self.base_url,
            "headers": {
                "Authorization": f"Bearer {self.api_token}",
            },
            "timeout": 30.0,
        }
