"""Source scraping and camera feed URL extraction with rate limiting."""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from camera_scraper.logging_config import get_logger
from camera_scraper.models import CameraFeed, ScrapeResult, SourceConfig

logger = get_logger("scraper")

# Common camera feed URL patterns
DEFAULT_CAMERA_PATTERNS = [
    r"https?://[^\s\"'<>]+\.mjpg",
    r"https?://[^\s\"'<>]+\.mjpeg",
    r"https?://[^\s\"'<>]+\.jpg(?:\?[^\s\"'<>]*)?",
    r"https?://[^\s\"'<>]+/video(?:stream|feed)?",
    r"https?://[^\s\"'<>]+/axis-cgi/",
    r"https?://[^\s\"'<>]+/snapshot",
    r"https?://[^\s\"'<>]+\.m3u8",
    r"https?://[^\s\"'<>]+/live",
]


class RateLimiter:
    """Token-bucket rate limiter for controlling request frequency per source."""

    def __init__(self, max_requests: int, period_seconds: int):
        self._max_requests = max_requests
        self._period = period_seconds
        self._tokens = max_requests
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Wait until a request slot is available."""
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill

            # Refill tokens based on elapsed time
            if elapsed > 0:
                refill = int(elapsed / self._period * self._max_requests)
                self._tokens = min(self._max_requests, self._tokens + refill)
                if refill > 0:
                    self._last_refill = now

            if self._tokens <= 0:
                # Wait for a token to become available
                wait_time = self._period / self._max_requests
                await asyncio.sleep(wait_time)
                self._tokens = 1

            self._tokens -= 1


class Scraper:
    """Discovers camera feed URLs from configured public sources.

    Fetches HTML from source URLs, extracts camera feed URLs using patterns,
    and manages rate limiting per source.
    """

    def __init__(self, max_retries: int = 3):
        self._max_retries = max_retries
        self._rate_limiters: dict[str, RateLimiter] = {}

    def _get_rate_limiter(self, source: SourceConfig) -> RateLimiter:
        """Get or create a rate limiter for a source."""
        if source.url not in self._rate_limiters:
            self._rate_limiters[source.url] = RateLimiter(
                source.rate_limit_requests, source.rate_limit_period
            )
        return self._rate_limiters[source.url]

    async def scrape_sources(self, sources: list[SourceConfig]) -> ScrapeResult:
        """Scrape configured sources for camera feed URLs.

        Processes all enabled sources, collecting discovered feeds. Individual
        source failures don't prevent other sources from being scraped.

        Args:
            sources: List of source configurations.

        Returns:
            ScrapeResult containing discovered feeds and error summary.
        """
        start_time = datetime.now(timezone.utc)
        all_feeds: list[CameraFeed] = []
        errors: list[str] = []
        sources_scraped = 0
        sources_failed = 0

        enabled_sources = [s for s in sources if s.enabled]

        for source in enabled_sources:
            try:
                feeds = await self._scrape_source(source)
                all_feeds.extend(feeds)
                sources_scraped += 1
                logger.info(
                    f"Scraped {len(feeds)} feeds from {source.url}"
                )
            except Exception as e:
                sources_failed += 1
                error_msg = f"Failed to scrape {source.url}: {e}"
                errors.append(error_msg)
                logger.error(error_msg)

        end_time = datetime.now(timezone.utc)

        return ScrapeResult(
            feeds_discovered=len(all_feeds),
            sources_scraped=sources_scraped,
            sources_failed=sources_failed,
            errors=errors,
            start_time=start_time,
            end_time=end_time,
        )

    async def _scrape_source(self, source: SourceConfig) -> list[CameraFeed]:
        """Scrape a single source with rate limiting and retries."""
        rate_limiter = self._get_rate_limiter(source)
        await rate_limiter.acquire()

        html_content = await self._fetch_content(source.url)
        return self.extract_feeds(html_content, source.url, source.url_pattern)

    async def _fetch_content(self, url: str) -> str:
        """Fetch HTML content from a URL with retry logic."""
        last_error: Optional[Exception] = None

        for attempt in range(self._max_retries):
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(30.0),
                    follow_redirects=True,
                ) as client:
                    response = await client.get(url)
                    response.raise_for_status()
                    return response.text
            except Exception as e:
                last_error = e
                if attempt < self._max_retries - 1:
                    wait = 2**attempt  # Exponential backoff: 1s, 2s, 4s
                    logger.warning(
                        f"Retry {attempt + 1}/{self._max_retries} for {url}: {e}"
                    )
                    await asyncio.sleep(wait)

        raise last_error or RuntimeError(f"Failed to fetch {url}")

    def extract_feeds(
        self,
        html_content: str,
        source_url: str,
        url_pattern: Optional[str] = None,
    ) -> list[CameraFeed]:
        """Extract camera feed URLs and metadata from HTML content.

        Parses HTML to find camera feed URLs matching patterns. Also extracts
        available metadata like location and description.

        Args:
            html_content: Raw HTML from source page.
            source_url: URL of the source page.
            url_pattern: Optional regex pattern for filtering URLs.

        Returns:
            List of discovered camera feeds with metadata.
        """
        feeds: list[CameraFeed] = []
        seen_urls: set[str] = set()

        try:
            soup = BeautifulSoup(html_content, "html.parser")
        except Exception as e:
            logger.error(f"Failed to parse HTML from {source_url}: {e}")
            return feeds

        now = datetime.now(timezone.utc)

        # Extract URLs from various HTML elements
        candidate_urls = self._extract_urls_from_html(soup, source_url)

        # Filter by pattern
        if url_pattern:
            try:
                pattern = re.compile(url_pattern, re.IGNORECASE)
                candidate_urls = [
                    (url, meta) for url, meta in candidate_urls if pattern.search(url)
                ]
            except re.error as e:
                logger.warning(f"Invalid URL pattern '{url_pattern}': {e}")
                # Fall through to default patterns

        if not url_pattern:
            # Use default camera patterns
            filtered = []
            for url, meta in candidate_urls:
                for default_pattern in DEFAULT_CAMERA_PATTERNS:
                    if re.search(default_pattern, url, re.IGNORECASE):
                        filtered.append((url, meta))
                        break
            candidate_urls = filtered

        for url, metadata in candidate_urls:
            if url in seen_urls:
                continue
            seen_urls.add(url)

            feeds.append(
                CameraFeed(
                    id=str(uuid.uuid4()),
                    url=url,
                    source_url=source_url,
                    location=metadata.get("location"),
                    description=metadata.get("description"),
                    discovery_timestamp=now,
                    last_validation_timestamp=now,
                    response_time_ms=0,
                )
            )

        return feeds

    def _extract_urls_from_html(
        self, soup: BeautifulSoup, source_url: str
    ) -> list[tuple[str, dict]]:
        """Extract URLs and metadata from parsed HTML.

        Looks for URLs in:
        - <a> href attributes
        - <img> src attributes
        - <iframe> src attributes
        - <source> src attributes
        - Inline JavaScript strings

        Args:
            soup: Parsed BeautifulSoup document.
            source_url: Base URL for resolving relative URLs.

        Returns:
            List of (url, metadata_dict) tuples.
        """
        results: list[tuple[str, dict]] = []

        # Links
        for tag in soup.find_all("a", href=True):
            url = urljoin(source_url, tag["href"])
            metadata = self._extract_metadata_from_element(tag)
            results.append((url, metadata))

        # Images
        for tag in soup.find_all("img", src=True):
            url = urljoin(source_url, tag["src"])
            metadata = self._extract_metadata_from_element(tag)
            results.append((url, metadata))

        # Iframes
        for tag in soup.find_all("iframe", src=True):
            url = urljoin(source_url, tag["src"])
            metadata = self._extract_metadata_from_element(tag)
            results.append((url, metadata))

        # Source elements (in video tags)
        for tag in soup.find_all("source", src=True):
            url = urljoin(source_url, tag["src"])
            metadata = self._extract_metadata_from_element(tag.parent or tag)
            results.append((url, metadata))

        # URLs in script tags
        for script in soup.find_all("script"):
            if script.string:
                urls = re.findall(
                    r'["\']?(https?://[^\s"\'<>]+)["\']?', script.string
                )
                for url in urls:
                    results.append((url, {}))

        return results

    @staticmethod
    def _extract_metadata_from_element(tag) -> dict:
        """Extract metadata from an HTML element and its surrounding context."""
        metadata: dict = {}

        # Try title/alt attributes
        title = tag.get("title", "") or tag.get("alt", "")
        if title:
            metadata["description"] = title

        # Look for location in data attributes or nearby text
        location = tag.get("data-location", "") or tag.get("data-city", "")
        if location:
            metadata["location"] = location

        # Check parent elements for additional context
        parent = tag.parent
        if parent:
            # Look for location in nearby span/div with location-like classes
            loc_el = parent.find(class_=re.compile(r"location|city|country", re.I))
            if loc_el and loc_el.string:
                metadata["location"] = loc_el.string.strip()

            desc_el = parent.find(class_=re.compile(r"desc|title|name", re.I))
            if desc_el and desc_el.string and "description" not in metadata:
                metadata["description"] = desc_el.string.strip()

        return metadata
