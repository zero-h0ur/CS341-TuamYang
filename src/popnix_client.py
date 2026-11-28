"""Stdlib-only HTTP client for POPNIX Flood (https://flood.pop.in.th/).

Principles:
- Stdlib only (urllib.request / urllib.parse / json / time).
- Enforces at least 1.0 second spacing between every outgoing request
  (well below the 300 req/min/IP limit).
- Exponential backoff retry on 429 (honoring Retry-After), 5xx, network errors,
  and transient malformed JSON; fail-fast on other 4xx errors.
- Returns both parsed JSON and exact unmodified raw_bytes for raw/ archiving.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from config.popnix import (
    DEFAULT_RETRIES,
    DEFAULT_TIMEOUT_SEC,
    MIN_REQUEST_INTERVAL_SEC,
    POPNIX_BASE_URL,
)

logger = logging.getLogger("popnix_client")


class PopnixAPIError(RuntimeError):
    """Raised when a POPNIX API request fails or returns an invalid payload."""


@dataclass
class PopnixResponse:
    url: str
    status: int
    raw_bytes: bytes
    data: Any


class PopnixClient:
    """Rate-limited, retry-capable client for flood.pop.in.th endpoints."""

    def __init__(
        self,
        base_url: str = POPNIX_BASE_URL,
        timeout: int = DEFAULT_TIMEOUT_SEC,
        retries: int = DEFAULT_RETRIES,
        min_interval_sec: float = MIN_REQUEST_INTERVAL_SEC,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        opener: Callable[..., Any] = urlopen,
    ):
        if retries < 0 or min_interval_sec < 0 or timeout <= 0:
            raise ValueError("Invalid client parameters: retries >= 0, min_interval_sec >= 0, timeout > 0")
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout
        self.retries = retries
        self.min_interval_sec = min_interval_sec
        self.sleep = sleep
        self.monotonic = monotonic
        self.opener = opener
        self._last_request_ts: Optional[float] = None
        self.headers = {
            "User-Agent": "CS341-TuamYang/1.0 (academic ingestion; popnix)",
            "Accept": "application/json, text/plain, */*",
        }

    def _wait_rate_limit(self) -> None:
        if self._last_request_ts is not None and self.min_interval_sec > 0:
            elapsed = self.monotonic() - self._last_request_ts
            remaining = self.min_interval_sec - elapsed
            if remaining > 0:
                self.sleep(remaining)
        self._last_request_ts = self.monotonic()

    def _build_url(self, path: str, params: Optional[Dict[str, Any]] = None) -> str:
        clean_path = path.lstrip("/")
        if params:
            return f"{self.base_url}{clean_path}?{urlencode(params)}"
        return f"{self.base_url}{clean_path}"

    def get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> PopnixResponse:
        url = self._build_url(path, params)
        req = Request(url, headers=self.headers)
        last_error: Optional[str] = None

        for attempt in range(self.retries + 1):
            self._wait_rate_limit()
            retry_after: Optional[float] = None
            try:
                with self.opener(req, timeout=self.timeout) as resp:
                    status = getattr(resp, "status", None) or getattr(resp, "code", 200) or 200
                    raw_bytes = resp.read()
                parsed = json.loads(raw_bytes.decode("utf-8"))
                return PopnixResponse(url=url, status=int(status), raw_bytes=raw_bytes, data=parsed)
            except HTTPError as exc:
                if exc.code != 429 and exc.code < 500:
                    raise PopnixAPIError(f"HTTP {exc.code} from POPNIX ({url})") from exc
                last_error = f"HTTP {exc.code}"
                header_val = exc.headers.get("Retry-After", "") if exc.headers else ""
                if header_val and str(header_val).strip().isdigit():
                    retry_after = float(min(int(str(header_val).strip()), 60))
            except (URLError, TimeoutError, OSError) as exc:
                last_error = str(exc)
            except (ValueError, UnicodeError) as exc:
                last_error = f"Invalid JSON from POPNIX: {exc}"

            if attempt == self.retries:
                raise PopnixAPIError(f"POPNIX request failed after {attempt + 1} attempts ({url}): {last_error}")

            backoff = retry_after if retry_after is not None else float(min(2 ** attempt, 16))
            logger.warning(
                "GET %s failed (attempt %d/%d): %s; retrying in %.1fs",
                url, attempt + 1, self.retries + 1, last_error, backoff,
            )
            self.sleep(backoff)

        raise PopnixAPIError(f"POPNIX request exhausted retries ({url})")

    def fetch_roads_snapshot(self) -> PopnixResponse:
        """Fetches current road sensor metadata list from api_roads.php."""
        resp = self.get_json("api_roads.php")
        if not isinstance(resp.data, dict) or not isinstance(resp.data.get("roads"), list):
            raise PopnixAPIError("api_roads.php response must be an object with a 'roads' list")
        return resp

    def fetch_roads_frames(self, service_date_bkk: str) -> PopnixResponse:
        """Fetches 10-minute depth frames (145 slots) for a Bangkok date."""
        resp = self.get_json("api_roads.php", {"frames": 1, "at": f"{service_date_bkk} 23:59"})
        if not isinstance(resp.data, dict) or not isinstance(resp.data.get("st"), dict):
            raise PopnixAPIError(f"api_roads.php frames response missing 'st' dict for {service_date_bkk}")
        return resp

    def fetch_rain_snapshot(self, at_bkk: str) -> PopnixResponse:
        """Fetches hourly rain station snapshot from api_rain.php?at=YYYY-MM-DD HH:00."""
        resp = self.get_json("api_rain.php", {"at": at_bkk})
        if isinstance(resp.data, dict) and isinstance(resp.data.get("stations"), list):
            return resp
        if isinstance(resp.data, list):
            return resp
        raise PopnixAPIError(f"api_rain.php response must contain 'stations' list for {at_bkk}")
