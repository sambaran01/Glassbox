"""Fail-closed limits for the invite-only, single-workspace web demonstration."""

from __future__ import annotations

import re
import time
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pyarrow.csv as arrow_csv
import pyarrow.parquet as arrow_parquet
from starlette.responses import JSONResponse

from glassbox.leakage.models import ScanLimits

_AUTHENTICATED_USER_HEADER = b"x-glassbox-authenticated-user"
_SAFE_USER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")
_PUBLIC_HEALTH_PATHS = frozenset({"/api/v1/health", "/api/v1/ready"})
_ALLOWED_PUBLIC_MUTATIONS = (
    ("POST", re.compile(r"^/api/v1/jobs$")),
    ("POST", re.compile(r"^/api/v1/datasets/upload$")),
    ("POST", re.compile(r"^/api/v1/projects$")),
    ("PATCH", re.compile(r"^/api/v1/projects/[0-9a-f]{32}$")),
    ("POST", re.compile(r"^/api/v1/projects/[0-9a-f]{32}/plans/select$")),
    ("POST", re.compile(r"^/api/v1/plans$")),
    ("POST", re.compile(r"^/api/v1/plans/[0-9a-f]{32}/validate$")),
    ("POST", re.compile(r"^/api/v1/plans/[0-9a-f]{32}/approve$")),
    ("POST", re.compile(r"^/api/v1/jobs/[0-9a-f]{32}/cancel$")),
)

PUBLIC_DEMO_ALLOWED_JOB_KINDS = frozenset(
    {"ingest", "eda", "plan", "plan_validation", "plan_approval"}
)
_PUBLIC_DEMO_SCAN_LIMITS = ScanLimits()


def _origin_key(value: str) -> tuple[str, str, int | None] | None:
    if not value or len(value) > 512:
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            return None
        port = parsed.port
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if port == (443 if scheme == "https" else 80):
        port = None
    return scheme, parsed.hostname.lower(), port


def public_demo_eda_limits_are_safe(payload: dict[str, object]) -> bool:
    """Keep caller-selected EDA budgets within the worker's demo cgroup."""
    try:
        return (
            float(payload.get("memory_gb", 2.0)) <= 2.0
            and int(payload.get("threads", 1)) <= 1
            and float(payload.get("time_minutes", 30.0)) <= 30.0
        )
    except (TypeError, ValueError):
        return False


def public_demo_scan_limits_are_safe(limits: ScanLimits) -> bool:
    """Reject leakage-scan knobs above the bounded small-demo defaults."""
    maximum_fields = (
        "max_columns",
        "max_pairs",
        "sample_rows",
        "max_verification_passes",
        "max_duplicate_rows",
        "memory_bytes",
        "time_seconds",
        "temporary_disk_bytes",
        "max_findings",
    )
    return all(
        getattr(limits, field) <= getattr(_PUBLIC_DEMO_SCAN_LIMITS, field)
        for field in maximum_fields
    )


class DatasetRowLimitExceeded(ValueError):
    """The uploaded CSV or Parquet file exceeds the public row limit."""


class DatasetColumnLimitExceeded(ValueError):
    """The uploaded CSV or Parquet file exceeds the public column limit."""


class InvalidDemoDataset(ValueError):
    """A file cannot be counted safely under the public demo policy."""


def count_dataset_rows(
    path: Path, suffix: str, maximum_rows: int, maximum_columns: int
) -> int:
    """Count CSV rows in batches or Parquet rows from footer metadata only."""
    try:
        if suffix == ".csv":
            with path.open("rb") as source:
                reader = arrow_csv.open_csv(
                    source,
                    read_options=arrow_csv.ReadOptions(block_size=1024 * 1024),
                )
                try:
                    if len(reader.schema.names) > maximum_columns:
                        raise DatasetColumnLimitExceeded
                    row_count = 0
                    for batch in reader:
                        row_count += batch.num_rows
                        if row_count > maximum_rows:
                            raise DatasetRowLimitExceeded
                    return row_count
                finally:
                    reader.close()
        if suffix == ".parquet":
            with path.open("rb") as source:
                parquet_file = arrow_parquet.ParquetFile(source)
                try:
                    row_count = parquet_file.metadata.num_rows
                    column_count = parquet_file.metadata.num_columns
                finally:
                    parquet_file.close()
            if column_count > maximum_columns:
                raise DatasetColumnLimitExceeded
            if row_count > maximum_rows:
                raise DatasetRowLimitExceeded
            return row_count
    except (DatasetRowLimitExceeded, DatasetColumnLimitExceeded):
        raise
    except Exception as exc:
        raise InvalidDemoDataset from exc
    raise InvalidDemoDataset("unsupported dataset type")


class PublicDemoMiddleware:
    """Require the Caddy-asserted invite identity and throttle each invite."""

    def __init__(
        self,
        app: Any,
        *,
        enabled: bool,
        requests_per_minute: int,
    ) -> None:
        self.app = app
        self.enabled = enabled
        self.requests_per_minute = requests_per_minute
        self._request_times: dict[str, deque[float]] = {}

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if not self.enabled or scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        if not path.startswith("/api/") or path in _PUBLIC_HEALTH_PATHS:
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_user = headers.get(_AUTHENTICATED_USER_HEADER, b"")
        user = raw_user.decode("ascii", errors="ignore")
        if not _SAFE_USER.fullmatch(user):
            await self._reject(
                scope,
                receive,
                send,
                status_code=401,
                code="invite_authentication_required",
                message="An authenticated invite is required.",
            )
            return

        method = str(scope.get("method", "GET")).upper()
        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = headers.get(b"origin", b"").decode("ascii", errors="ignore")
            trusted_origin = headers.get(b"x-glassbox-expected-origin", b"").decode(
                "ascii", errors="ignore"
            )
            if not _origin_key(origin) or _origin_key(origin) != _origin_key(
                trusted_origin
            ):
                await self._reject(
                    scope,
                    receive,
                    send,
                    status_code=403,
                    code="public_demo_origin_rejected",
                    message="The browser request origin could not be verified.",
                )
                return
        if method in {"POST", "PUT", "PATCH", "DELETE"} and not self._allowed_mutation(
            method, path
        ):
            await self._reject(
                scope,
                receive,
                send,
                status_code=403,
                code="public_demo_execution_disabled",
                message="Model execution is disabled in the public demo.",
            )
            return

        now = time.monotonic()
        history = self._request_times.setdefault(user, deque())
        cutoff = now - 60
        while history and history[0] <= cutoff:
            history.popleft()
        if len(history) >= self.requests_per_minute:
            await self._reject(
                scope,
                receive,
                send,
                status_code=429,
                code="public_demo_rate_limited",
                message="The public demo request rate limit was reached.",
                headers={"Retry-After": "60"},
            )
            return
        history.append(now)
        await self.app(scope, receive, send)

    @staticmethod
    def _allowed_mutation(method: str, path: str) -> bool:
        """Allow only public-demo writes that cannot execute trained models."""
        return any(
            allowed_method == method and pattern.fullmatch(path)
            for allowed_method, pattern in _ALLOWED_PUBLIC_MUTATIONS
        )

    @staticmethod
    async def _reject(
        scope: dict[str, Any],
        receive: Any,
        send: Any,
        *,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        response_headers = {"Cache-Control": "no-store", **(headers or {})}
        response = JSONResponse(
            status_code=status_code,
            content={"error": {"code": code, "message": message}},
            headers=response_headers,
        )
        await response(scope, receive, send)
