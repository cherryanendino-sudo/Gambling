"""Data models for the Public Camera Scraper system."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class CameraFeed:
    """Represents a discovered public camera feed."""

    id: str
    url: str
    source_url: str
    discovery_timestamp: datetime
    last_validation_timestamp: datetime
    response_time_ms: int
    is_active: bool = True
    location: Optional[str] = None
    description: Optional[str] = None
    failure_count: int = 0
    content_type: str = ""


@dataclass
class ValidationResult:
    """Result of validating a camera feed URL."""

    is_valid: bool
    response_time_ms: int
    timestamp: datetime
    status_code: Optional[int] = None
    content_type: Optional[str] = None
    error_message: Optional[str] = None


@dataclass
class SourceConfig:
    """Configuration for a scraping source."""

    url: str
    rate_limit_requests: int = 10
    rate_limit_period: int = 60
    enabled: bool = True
    url_pattern: Optional[str] = None


@dataclass
class ScrapeResult:
    """Result of a scraping operation."""

    feeds_discovered: int
    sources_scraped: int
    sources_failed: int
    errors: list[str]
    start_time: datetime
    end_time: datetime


@dataclass
class FeedFilters:
    """Filters for querying camera feeds."""

    location: Optional[str] = None
    is_active: Optional[bool] = None
    min_response_time: Optional[int] = None
    max_response_time: Optional[int] = None


@dataclass
class Pagination:
    """Pagination parameters for queries."""

    page: int = 1
    page_size: int = 50


@dataclass
class QueryResult:
    """Result of a paginated query."""

    feeds: list[CameraFeed] = field(default_factory=list)
    total_count: int = 0
    page: int = 1
    page_size: int = 50
