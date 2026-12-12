"""Small, polite HTTP helper: one client, a descriptive User-Agent, bounded retries."""

from __future__ import annotations

import time
from typing import Any

import httpx

USER_AGENT = "urban-mobility-lakehouse/0.1 (open-data portfolio project)"
DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


def make_client(timeout: httpx.Timeout = DEFAULT_TIMEOUT) -> httpx.Client:
    return httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}, follow_redirects=True)


def get_json(
    client: httpx.Client,
    url: str,
    params: dict[str, Any] | None = None,
    retries: int = 3,
    backoff_seconds: float = 2.0,
) -> Any:
    """GET `url` and decode JSON. Retries transport errors and 429/5xx with linear backoff."""
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = client.get(url, params=params)
            if response.status_code in (429, 500, 502, 503, 504):
                raise httpx.HTTPStatusError(
                    f"retryable status {response.status_code}",
                    request=response.request,
                    response=response,
                )
            response.raise_for_status()
            return response.json()
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            last = exc
            if attempt < retries:
                time.sleep(backoff_seconds * attempt)
    assert last is not None
    raise last
