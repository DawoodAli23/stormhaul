"""One shared HTTP session with timeouts, a retry, and consistent errors."""

from __future__ import annotations

from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .errors import UpstreamError

TIMEOUT_SECONDS = (5, 25)

_session = requests.Session()
_session.headers["User-Agent"] = "Stormhaul/1.0 (truck route weather planner)"
_session.mount(
    "https://",
    HTTPAdapter(
        pool_maxsize=16,
        max_retries=Retry(
            total=1,
            backoff_factor=0.5,
            status_forcelist=(502, 503, 504),
            allowed_methods=None,
            raise_on_status=False,
        ),
    ),
)


def fetch_json(method: str, url: str, *, service: str, **kwargs: Any) -> Any:
    """Call a third-party API and return its JSON, or raise :class:`UpstreamError`."""
    try:
        response = _session.request(method, url, timeout=TIMEOUT_SECONDS, **kwargs)
    except requests.RequestException as error:
        raise UpstreamError(f"The {service} did not respond. Try again in a moment.") from error
    if response.status_code == 429:
        raise UpstreamError(f"The {service} is over its free limit. Try again in a minute.")
    if not response.ok:
        raise UpstreamError(f"The {service} could not handle this request.")
    try:
        return response.json()
    except ValueError as error:
        raise UpstreamError(f"The {service} sent an unreadable reply.") from error
