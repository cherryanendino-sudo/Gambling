"""Camera feed URL validation with timeout and content-type checks."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import httpx

from camera_scraper.logging_config import get_logger
from camera_scraper.models import ValidationResult

logger = get_logger("validator")

# Default supported content types for camera feeds
DEFAULT_SUPPORTED_TYPES = frozenset(
    {
        "image/jpeg",
        "image/png",
        "image/gif",
        "video/x-motion-jpeg",
        "multipart/x-mixed-replace",
        "application/octet-stream",
        "video/mp4",
        "video/webm",
    }
)


class Validator:
    """Validates camera feed URLs for accessibility and correct content type.

    Uses async HTTP requests with configurable timeouts. Supports both single
    and batch validation with concurrency control.
    """

    def __init__(
        self,
        timeout: int = 10,
        max_concurrent: int = 20,
        supported_content_types: frozenset[str] | None = None,
    ):
        self._timeout = timeout
        self._max_concurrent = max_concurrent
        self._supported_types = supported_content_types or DEFAULT_SUPPORTED_TYPES
        self._semaphore = asyncio.Semaphore(max_concurrent)

    async def validate_feed(
        self, feed_url: str, timeout: int | None = None
    ) -> ValidationResult:
        """Validate a camera feed URL for accessibility.

        Attempts an HTTP HEAD request (falling back to GET) to check if the URL
        is reachable and serves a supported content type.

        Args:
            feed_url: URL of the camera feed to validate.
            timeout: Connection timeout in seconds (overrides default).

        Returns:
            ValidationResult with status, response time, content type.
        """
        effective_timeout = timeout or self._timeout
        start = time.monotonic()
        now = datetime.now(timezone.utc)

        async with self._semaphore:
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(effective_timeout),
                    follow_redirects=True,
                ) as client:
                    # Try HEAD first (cheaper), fall back to GET
                    try:
                        response = await client.head(feed_url)
                    except httpx.HTTPStatusError:
                        response = await client.get(feed_url)

                    elapsed_ms = int((time.monotonic() - start) * 1000)

                    content_type = response.headers.get("content-type", "")
                    # Extract base content type (strip parameters like charset)
                    base_content_type = content_type.split(";")[0].strip().lower()

                    if response.status_code != 200:
                        return ValidationResult(
                            is_valid=False,
                            response_time_ms=elapsed_ms,
                            status_code=response.status_code,
                            content_type=base_content_type,
                            error_message=f"HTTP {response.status_code}",
                            timestamp=now,
                        )

                    is_supported = base_content_type in self._supported_types
                    if not is_supported:
                        return ValidationResult(
                            is_valid=False,
                            response_time_ms=elapsed_ms,
                            status_code=response.status_code,
                            content_type=base_content_type,
                            error_message=f"Unsupported content type: {base_content_type}",
                            timestamp=now,
                        )

                    return ValidationResult(
                        is_valid=True,
                        response_time_ms=elapsed_ms,
                        status_code=response.status_code,
                        content_type=base_content_type,
                        timestamp=now,
                    )

            except httpx.TimeoutException:
                elapsed_ms = int((time.monotonic() - start) * 1000)
                logger.warning(f"Timeout validating {feed_url} after {elapsed_ms}ms")
                return ValidationResult(
                    is_valid=False,
                    response_time_ms=elapsed_ms,
                    error_message="Connection timeout",
                    timestamp=now,
                )
            except httpx.ConnectError as e:
                elapsed_ms = int((time.monotonic() - start) * 1000)
                logger.warning(f"Connection error for {feed_url}: {e}")
                return ValidationResult(
                    is_valid=False,
                    response_time_ms=elapsed_ms,
                    error_message=f"Connection error: {e}",
                    timestamp=now,
                )
            except Exception as e:
                elapsed_ms = int((time.monotonic() - start) * 1000)
                logger.error(f"Unexpected error validating {feed_url}: {e}")
                return ValidationResult(
                    is_valid=False,
                    response_time_ms=elapsed_ms,
                    error_message=f"Unexpected error: {e}",
                    timestamp=now,
                )

    async def batch_validate(self, feed_urls: list[str]) -> list[ValidationResult]:
        """Validate multiple feeds concurrently.

        Respects the max_concurrent limit via semaphore.

        Args:
            feed_urls: List of camera feed URLs.

        Returns:
            List of validation results in same order as input.
        """
        tasks = [self.validate_feed(url) for url in feed_urls]
        return await asyncio.gather(*tasks)
