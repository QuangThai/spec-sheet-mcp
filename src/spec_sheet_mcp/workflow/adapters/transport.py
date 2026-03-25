import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

from spec_sheet_mcp.config import settings

from .base import ProviderExecutionError


@dataclass(frozen=True)
class ProviderRuntimeOptions:
    timeout_seconds: float
    max_attempts: int
    backoff_seconds: float


class ProviderTransport:
    def __init__(self, *, provider: str, options: ProviderRuntimeOptions) -> None:
        self.provider = provider
        self.options = options

    def post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
        error_message: str,
        error_details: dict[str, object] | None = None,
    ) -> httpx.Response:
        last_error: httpx.HTTPError | None = None
        request_id = f"provider_req_{uuid4().hex}"

        for attempt in range(1, self.options.max_attempts + 1):
            started_at = time.perf_counter()
            try:
                with httpx.Client(timeout=self.options.timeout_seconds) as client:
                    response = client.post(
                        url,
                        headers=headers,
                        json=payload,
                    )
                response.raise_for_status()
                if not hasattr(response, "extensions"):
                    response.extensions = {}
                response.extensions["provider_request_id"] = request_id
                self._append_log_event(
                    event={
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "provider": self.provider,
                        "request_id": request_id,
                        "method": "POST",
                        "url": url,
                        "attempt": attempt,
                        "max_attempts": self.options.max_attempts,
                        "timeout_seconds": self.options.timeout_seconds,
                        "status": "success",
                        "status_code": getattr(response, "status_code", None),
                        "retry_after_seconds": self._extract_retry_after(None),
                        "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
                    }
                )
                return response
            except httpx.HTTPError as exc:
                last_error = exc
                self._append_log_event(
                    event={
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "provider": self.provider,
                        "request_id": request_id,
                        "method": "POST",
                        "url": url,
                        "attempt": attempt,
                        "max_attempts": self.options.max_attempts,
                        "timeout_seconds": self.options.timeout_seconds,
                        "status": "error",
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                        "retry_after_seconds": self._extract_retry_after(exc),
                        "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
                    }
                )
                if attempt < self.options.max_attempts and self.options.backoff_seconds > 0:
                    time.sleep(self.options.backoff_seconds)

        raise ProviderExecutionError(
            provider=self.provider,
            code="provider_api_error",
            message=f"{error_message}: {last_error}",
            retryable=True,
            details={
                **(error_details or {}),
                "request_id": request_id,
                "max_attempts": self.options.max_attempts,
                "timeout_seconds": self.options.timeout_seconds,
                "backoff_seconds": self.options.backoff_seconds,
                "retry_after_seconds": self._extract_retry_after(last_error),
            },
        ) from last_error

    @staticmethod
    def log_path() -> Path:
        return settings.workflow_output_dir / "provider_transport.jsonl"

    def _append_log_event(self, *, event: dict[str, object]) -> None:
        log_path = self.log_path()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._trim_jsonl_file(
            log_path,
            max_events=settings.provider_transport_log_max_events,
        )

    @staticmethod
    def _extract_retry_after(exc: httpx.HTTPError | None) -> float | None:
        if exc is None or not isinstance(exc, httpx.HTTPStatusError):
            return None
        retry_after = exc.response.headers.get("Retry-After")
        if retry_after is None:
            return None
        try:
            return float(retry_after)
        except ValueError:
            return None

    @staticmethod
    def _trim_jsonl_file(path: Path, *, max_events: int) -> None:
        if max_events <= 0 or not path.exists():
            return
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) <= max_events:
            return
        trimmed = "\n".join(lines[-max_events:]) + "\n"
        path.write_text(trimmed, encoding="utf-8")
