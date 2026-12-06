"""Shared async HTTP retry helper for Vachana / Gnani API providers."""

import asyncio
import logging
import random
from collections.abc import Mapping
from typing import Any

import httpx

from app.core.exceptions import ExternalProviderException

logger = logging.getLogger(__name__)

DEFAULT_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def parse_retry_after(response: httpx.Response, max_delay: float = 30.0) -> float | None:
    """Parse numeric Retry-After header seconds if present and valid."""
    headers = getattr(response, "headers", None)
    if not isinstance(headers, Mapping):
        return None
    raw_value = headers.get("retry-after") or headers.get("Retry-After")
    if not isinstance(raw_value, str):
        return None
    try:
        seconds = float(raw_value.strip())
    except ValueError:
        return None
    if seconds < 0:
        return None
    return min(seconds, max_delay)


def compute_backoff_delay(
    attempt: int,
    base_delay: float,
    *,
    retry_after: float | None = None,
    jitter_ratio: float = 0.2,
    max_delay: float = 30.0,
) -> float:
    """Compute bounded exponential backoff with optional jitter and Retry-After floor."""
    exp_delay = min(base_delay * (2 ** max(0, attempt - 1)), max_delay)
    if jitter_ratio > 0 and exp_delay > 0:
        jitter = random.uniform(0.0, exp_delay * jitter_ratio)
        exp_delay = min(exp_delay + jitter, max_delay)
    if retry_after is not None:
        return max(exp_delay, min(retry_after, max_delay))
    return exp_delay


def extract_http_error_message(response: httpx.Response, limit: int = 300) -> str:
    """Extract a bounded, human-readable error message from a Vachana HTTP response."""
    try:
        body = response.json()
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])[:limit]
            if body.get("message"):
                return str(body["message"])[:limit]
            if body.get("detail"):
                return str(body["detail"])[:limit]
    except Exception:
        pass
    text = (getattr(response, "text", None) or "").strip()
    if text:
        return text[:limit]
    reason = getattr(response, "reason_phrase", None)
    return str(reason)[:limit] if reason else "Request failed"


async def vachana_request_with_retry(
    *,
    provider: str,
    service_label: str,
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 45.0,
    max_retries: int = 3,
    base_delay: float = 1.0,
    retry_statuses: frozenset[int] = DEFAULT_RETRYABLE_STATUS_CODES,
    raise_on_error_status: bool = False,
) -> httpx.Response:
    """Execute an async HTTP request against Vachana APIs with jittered retry/backoff."""
    attempts = max(1, max_retries)
    last_error: Exception | None = None

    async with httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(1, attempts + 1):
            try:
                response = await client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    data=data,
                    files=files,
                    json=json_body,
                )

                if response.status_code in retry_statuses and attempt < attempts:
                    retry_after = parse_retry_after(response)
                    backoff = compute_backoff_delay(
                        attempt,
                        base_delay,
                        retry_after=retry_after,
                    )
                    logger.warning(
                        "%s returned HTTP %s. Retrying in %.2fs (attempt %d/%d)",
                        service_label,
                        response.status_code,
                        backoff,
                        attempt,
                        attempts,
                    )
                    await asyncio.sleep(backoff)
                    continue

                if raise_on_error_status and response.status_code >= 400:
                    err_detail = extract_http_error_message(response)
                    raise ExternalProviderException(
                        provider=provider,
                        message=f"{service_label} API error ({response.status_code}): {err_detail}",
                    )

                return response
            except ExternalProviderException:
                raise
            except (httpx.TimeoutException, TimeoutError) as exc:
                last_error = exc
                if attempt < attempts:
                    backoff = compute_backoff_delay(attempt, base_delay)
                    logger.warning(
                        "%s request timed out (%s). Retrying in %.2fs (attempt %d/%d)",
                        service_label,
                        type(exc).__name__,
                        backoff,
                        attempt,
                        attempts,
                    )
                    await asyncio.sleep(backoff)
                    continue
                raise ExternalProviderException(
                    provider=provider,
                    message=f"{service_label} API request timed out.",
                ) from exc
            except (httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError) as exc:
                last_error = exc
                if attempt < attempts:
                    backoff = compute_backoff_delay(attempt, base_delay)
                    logger.warning(
                        "%s connection failed (%s). Retrying in %.2fs (attempt %d/%d)",
                        service_label,
                        type(exc).__name__,
                        backoff,
                        attempt,
                        attempts,
                    )
                    await asyncio.sleep(backoff)
                    continue
                raise ExternalProviderException(
                    provider=provider,
                    message=f"Failed to connect to {service_label} service after retries: {exc}",
                ) from exc
            except Exception as exc:
                raise ExternalProviderException(
                    provider=provider,
                    message=f"Unexpected error communicating with {service_label}: {exc}",
                ) from exc

    raise ExternalProviderException(
        provider=provider,
        message=f"{service_label} request failed after {attempts} attempts: {last_error}",
    )
