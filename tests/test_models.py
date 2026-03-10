"""Tests for data models."""

import uuid
from datetime import datetime, timezone

from camera_scraper.models import (
    CameraFeed,
    FeedFilters,
    Pagination,
    QueryResult,
    ScrapeResult,
    SourceConfig,
    ValidationResult,
)


class TestCameraFeed:
    def test_create_feed_with_required_fields(self):
        now = datetime.now(timezone.utc)
        feed = CameraFeed(
            id=str(uuid.uuid4()),
            url="http://example.com/cam.mjpg",
            source_url="http://example.com",
            discovery_timestamp=now,
            last_validation_timestamp=now,
            response_time_ms=100,
        )
        assert feed.url == "http://example.com/cam.mjpg"
        assert feed.is_active is True
        assert feed.failure_count == 0

    def test_create_feed_with_all_fields(self):
        now = datetime.now(timezone.utc)
        feed = CameraFeed(
            id="test-id",
            url="http://example.com/cam.mjpg",
            source_url="http://example.com",
            discovery_timestamp=now,
            last_validation_timestamp=now,
            response_time_ms=200,
            is_active=False,
            location="NYC",
            description="Test cam",
            failure_count=3,
            content_type="image/jpeg",
        )
        assert feed.location == "NYC"
        assert feed.failure_count == 3
        assert feed.is_active is False


class TestValidationResult:
    def test_valid_result(self):
        result = ValidationResult(
            is_valid=True,
            response_time_ms=150,
            status_code=200,
            content_type="image/jpeg",
            timestamp=datetime.now(timezone.utc),
        )
        assert result.is_valid is True
        assert result.error_message is None

    def test_invalid_result_with_error(self):
        result = ValidationResult(
            is_valid=False,
            response_time_ms=10000,
            error_message="Connection timeout",
            timestamp=datetime.now(timezone.utc),
        )
        assert result.is_valid is False
        assert result.error_message == "Connection timeout"


class TestSourceConfig:
    def test_defaults(self):
        config = SourceConfig(url="http://example.com")
        assert config.rate_limit_requests == 10
        assert config.rate_limit_period == 60
        assert config.enabled is True
        assert config.url_pattern is None


class TestPagination:
    def test_defaults(self):
        p = Pagination()
        assert p.page == 1
        assert p.page_size == 50

    def test_custom_values(self):
        p = Pagination(page=3, page_size=25)
        assert p.page == 3
        assert p.page_size == 25


class TestFeedFilters:
    def test_defaults_are_none(self):
        f = FeedFilters()
        assert f.location is None
        assert f.is_active is None
        assert f.min_response_time is None
        assert f.max_response_time is None


class TestQueryResult:
    def test_empty_result(self):
        r = QueryResult()
        assert r.feeds == []
        assert r.total_count == 0
