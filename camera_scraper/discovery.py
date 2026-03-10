"""Autonomous camera feed discovery engine.

Searches the internet for publicly accessible camera feeds using multiple
strategies: search engine queries, known camera directories, and common
camera URL pattern scanning.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin, urlparse, quote_plus

import httpx
from bs4 import BeautifulSoup

from camera_scraper.logging_config import get_logger
from camera_scraper.models import CameraFeed

logger = get_logger("discovery")

# Search queries designed to find public camera feeds via search engines
SEARCH_QUERIES = [
    "inurl:/view/index.shtml",
    "inurl:axis-cgi/mjpg",
    "inurl:/mjpg/video.mjpg",
    "intitle:\"live view\" axis",
    "inurl:\"viewerframe?mode=\"",
    "intitle:\"webcamXP 5\"",
    "inurl:/view/viewer_index.shtml",
    "intitle:\"Network Camera NetworkCamera\"",
    "inurl:snap.jpg inurl:\"?cachebust\"",
    "public webcam MJPEG live stream",
    "public traffic camera live feed",
    "live weather camera stream",
]

# Known public camera directories and aggregators
KNOWN_DIRECTORIES = [
    "https://www.opentopia.com/hiddencam.php",
    "https://www.webcamtaxi.com/en/",
    "https://worldcam.eu/",
    "https://www.earthcam.com/network/",
    "https://www.skylinewebcams.com/en/webcam.html",
    "https://www.insecam.org/en/byrating/",
    "https://www.insecam.org/en/bycountry/US/",
    "https://www.insecam.org/en/bycountry/JP/",
    "https://www.insecam.org/en/bycountry/DE/",
    "https://www.insecam.org/en/bycountry/KR/",
]

# Patterns that indicate a URL is likely a camera feed
CAMERA_URL_PATTERNS = [
    re.compile(r"https?://[^\s\"'<>]+\.mjpg", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+\.mjpeg", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/axis-cgi/", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/view/index\.shtml", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/mjpg/video\.\w+", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/snapshot\.jpg", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/snap\.jpg", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/live/?stream", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+\.m3u8", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/video\.cgi", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/videostream\.cgi", re.IGNORECASE),
    re.compile(r"https?://[^\s\"'<>]+/image\.jpg\?", re.IGNORECASE),
    re.compile(r"https?://\d+\.\d+\.\d+\.\d+[:/]\S*\.jpg", re.IGNORECASE),
    re.compile(r"https?://\d+\.\d+\.\d+\.\d+[:/]\S*\.mjpg", re.IGNORECASE),
]

# User-Agent rotation to avoid blocks
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
]


def _is_camera_url(url: str) -> bool:
    """Check if a URL matches known camera feed patterns."""
    return any(pattern.search(url) for pattern in CAMERA_URL_PATTERNS)


def _extract_urls_from_html(html: str, base_url: str) -> list[tuple[str, dict]]:
    """Extract all URLs from HTML content with metadata."""
    results: list[tuple[str, dict]] = []
    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception:
        return results

    # Extract from links
    for tag in soup.find_all("a", href=True):
        url = urljoin(base_url, tag["href"])
        meta = {}
        title = tag.get("title") or tag.get_text(strip=True)
        if title and len(title) < 200:
            meta["description"] = title
        results.append((url, meta))

    # Extract from images
    for tag in soup.find_all("img", src=True):
        url = urljoin(base_url, tag["src"])
        meta = {}
        alt = tag.get("alt", "")
        if alt:
            meta["description"] = alt
        results.append((url, meta))

    # Extract from iframes
    for tag in soup.find_all("iframe", src=True):
        url = urljoin(base_url, tag["src"])
        results.append((url, {}))

    # Extract URLs from script tags and raw text
    for script in soup.find_all("script"):
        if script.string:
            found = re.findall(r'["\']?(https?://[^\s"\'<>]+)["\']?', script.string)
            for url in found:
                results.append((url, {}))

    # Also scan the raw HTML for IP-based camera URLs
    ip_urls = re.findall(
        r'https?://\d+\.\d+\.\d+\.\d+[^\s"\'<>]*', html
    )
    for url in ip_urls:
        results.append((url, {}))

    return results


class DiscoveryEngine:
    """Autonomous discovery engine that searches the internet for public cameras.

    Uses multiple strategies:
    1. Search engine queries with camera-specific dorks
    2. Known camera directory/aggregator scraping
    3. Link following from discovered pages
    4. Pattern matching on discovered URLs
    """

    def __init__(
        self,
        max_concurrent: int = 10,
        request_delay: float = 2.0,
        max_depth: int = 2,
        max_results_per_query: int = 50,
    ):
        self._max_concurrent = max_concurrent
        self._request_delay = request_delay
        self._max_depth = max_depth
        self._max_results_per_query = max_results_per_query
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._seen_urls: set[str] = set()
        self._user_agent_index = 0

    def _next_user_agent(self) -> str:
        """Rotate through user agents."""
        ua = USER_AGENTS[self._user_agent_index % len(USER_AGENTS)]
        self._user_agent_index += 1
        return ua

    async def _fetch(self, url: str, timeout: int = 15) -> Optional[str]:
        """Fetch a URL with error handling and rate limiting."""
        async with self._semaphore:
            await asyncio.sleep(self._request_delay)
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(timeout),
                    follow_redirects=True,
                    headers={"User-Agent": self._next_user_agent()},
                ) as client:
                    response = await client.get(url)
                    if response.status_code == 200:
                        return response.text
                    logger.debug(f"HTTP {response.status_code} for {url}")
                    return None
            except Exception as e:
                logger.debug(f"Fetch failed for {url}: {e}")
                return None

    async def search_via_duckduckgo(self, query: str) -> list[str]:
        """Search DuckDuckGo HTML for URLs matching a query.

        Uses the HTML version of DuckDuckGo to avoid API restrictions.

        Args:
            query: Search query string.

        Returns:
            List of discovered URLs from search results.
        """
        encoded = quote_plus(query)
        search_url = f"https://html.duckduckgo.com/html/?q={encoded}"
        urls: list[str] = []

        html = await self._fetch(search_url)
        if not html:
            return urls

        try:
            soup = BeautifulSoup(html, "html.parser")
            # DuckDuckGo HTML results have links in .result__url or .result__a
            for link in soup.find_all("a", class_="result__a"):
                href = link.get("href", "")
                if href and href.startswith("http"):
                    urls.append(href)
            # Also extract from result snippets
            for link in soup.find_all("a", href=True):
                href = link["href"]
                if href.startswith("http") and "duckduckgo" not in href:
                    urls.append(href)
        except Exception as e:
            logger.warning(f"Failed to parse search results: {e}")

        unique = list(dict.fromkeys(urls))  # Deduplicate preserving order
        return unique[: self._max_results_per_query]

    async def scrape_directory(self, directory_url: str) -> list[CameraFeed]:
        """Scrape a camera directory/aggregator page for camera feeds.

        Args:
            directory_url: URL of the camera directory page.

        Returns:
            List of discovered camera feeds.
        """
        feeds: list[CameraFeed] = []
        html = await self._fetch(directory_url)
        if not html:
            return feeds

        all_urls = _extract_urls_from_html(html, directory_url)
        now = datetime.now(timezone.utc)

        for url, meta in all_urls:
            if url in self._seen_urls:
                continue

            if _is_camera_url(url):
                self._seen_urls.add(url)
                feeds.append(
                    CameraFeed(
                        id=str(uuid.uuid4()),
                        url=url,
                        source_url=directory_url,
                        discovery_timestamp=now,
                        last_validation_timestamp=now,
                        response_time_ms=0,
                        description=meta.get("description"),
                        location=meta.get("location"),
                    )
                )

        return feeds

    async def follow_and_discover(
        self, page_url: str, depth: int = 0
    ) -> list[CameraFeed]:
        """Follow links on a page and discover camera feeds recursively.

        Args:
            page_url: URL to explore.
            depth: Current recursion depth.

        Returns:
            List of discovered camera feeds.
        """
        if depth >= self._max_depth:
            return []

        feeds: list[CameraFeed] = []
        html = await self._fetch(page_url)
        if not html:
            return feeds

        all_urls = _extract_urls_from_html(html, page_url)
        now = datetime.now(timezone.utc)
        pages_to_follow: list[str] = []

        for url, meta in all_urls:
            if url in self._seen_urls:
                continue
            self._seen_urls.add(url)

            if _is_camera_url(url):
                feeds.append(
                    CameraFeed(
                        id=str(uuid.uuid4()),
                        url=url,
                        source_url=page_url,
                        discovery_timestamp=now,
                        last_validation_timestamp=now,
                        response_time_ms=0,
                        description=meta.get("description"),
                        location=meta.get("location"),
                    )
                )
            elif depth < self._max_depth - 1:
                # Check if this page might lead to more cameras
                parsed = urlparse(url)
                if parsed.scheme in ("http", "https") and not url.endswith(
                    (".jpg", ".png", ".gif", ".css", ".js", ".ico")
                ):
                    lower = url.lower()
                    if any(
                        kw in lower
                        for kw in [
                            "camera",
                            "webcam",
                            "cam",
                            "live",
                            "stream",
                            "view",
                            "video",
                            "cctv",
                            "surveillance",
                        ]
                    ):
                        pages_to_follow.append(url)

        # Follow promising links (limit to avoid explosion)
        for follow_url in pages_to_follow[:5]:
            sub_feeds = await self.follow_and_discover(follow_url, depth + 1)
            feeds.extend(sub_feeds)

        return feeds

    async def discover_all(self) -> list[CameraFeed]:
        """Run all discovery strategies and return all found camera feeds.

        This is the main entry point. It:
        1. Searches DuckDuckGo with camera-specific queries
        2. Scrapes known camera directories
        3. Follows promising links from search results
        4. Deduplicates and returns all discovered feeds

        Returns:
            List of unique discovered camera feeds.
        """
        self._seen_urls.clear()
        all_feeds: list[CameraFeed] = []

        logger.info("Starting autonomous discovery...")

        # Strategy 1: Search engine queries
        logger.info(f"Running {len(SEARCH_QUERIES)} search queries")
        search_pages: list[str] = []
        for query in SEARCH_QUERIES:
            try:
                urls = await self.search_via_duckduckgo(query)
                search_pages.extend(urls)
                logger.info(f"Query '{query}' returned {len(urls)} results")
            except Exception as e:
                logger.warning(f"Search query failed: {query}: {e}")

        # Explore search result pages for camera feeds
        search_pages = list(dict.fromkeys(search_pages))  # Deduplicate
        logger.info(f"Exploring {len(search_pages)} pages from search results")
        for page_url in search_pages[:100]:  # Cap to avoid runaway
            try:
                feeds = await self.follow_and_discover(page_url, depth=0)
                all_feeds.extend(feeds)
            except Exception as e:
                logger.debug(f"Failed exploring {page_url}: {e}")

        # Strategy 2: Known camera directories
        logger.info(f"Scraping {len(KNOWN_DIRECTORIES)} known directories")
        for directory_url in KNOWN_DIRECTORIES:
            try:
                feeds = await self.scrape_directory(directory_url)
                all_feeds.extend(feeds)
                logger.info(
                    f"Directory {directory_url} yielded {len(feeds)} feeds"
                )
            except Exception as e:
                logger.warning(f"Directory scrape failed: {directory_url}: {e}")

        # Deduplicate by URL
        seen: set[str] = set()
        unique_feeds: list[CameraFeed] = []
        for feed in all_feeds:
            if feed.url not in seen:
                seen.add(feed.url)
                unique_feeds.append(feed)

        logger.info(
            f"Discovery complete: {len(unique_feeds)} unique feeds found"
        )
        return unique_feeds
