"""Tests for the Repository component."""

import uuid
from datetime import datetime, timezone

import pytest

from camera_scraper.models import (
    CameraFeed,
    FeedFilters,
    Pagination,
    ValidationResult,
)
from camera_scraper.repository import Repository


@pytest.fixture
def make_feed():
    """Factory for creating test feeds."""

    def _make(url=None, location=None, description=None):
        now = datetime.now(timezone.utc)
        return CameraFeed(
            id=str(uuid.uuid4()),
            url=url or f"http://cam{uuid.uuid4().hex[:8]}.example.com/video.mjpg",
            source_url="http://example.com/cameras",
            discovery_timestamp=now,
            last_validation_timestamp=now,
            response_time_ms=150,
            location=location,
            description=description,
        )

    return _make


@pytest.fixture
def make_validation():
    """Factory for creating test validation results."""

    def _make(is_valid=True, response_time_ms=150, content_type="image/jpeg"):
        return ValidationResult(
            is_valid=is_valid,
            response_time_ms=response_time_ms,
            status_code=200 if is_valid else 500,
            content_type=content_type,
            timestamp=datetime.now(timezone.utc),
        )

    return _make


class TestStoreFeed:
    """Tests for storing camera feeds."""

    async def test_store_new_feed(self, repository, make_feed, make_validation):
        feed = make_feed()
        validation = make_validation()
        feed_id = await repository.store_feed(feed, validation)
        assert feed_id is not None
        assert len(feed_id) == 36  # UUID format

    async def test_store_and_retrieve(self, repository, make_feed, make_validation):
        """Property 8: Storage round-trip preservation."""
        feed = make_feed(location="NYC", description="Test cam")
        validation = make_validation()
        feed_id = await repository.store_feed(feed, validation)

        retrieved = await repository.get_feed(feed_id)
        assert retrieved is not None
        assert retrieved.url == feed.url
        assert retrieved.location == feed.location
        assert retrieved.description == feed.description
        assert retrieved.source_url == feed.source_url
        assert retrieved.response_time_ms == validation.response_time_ms

    async def test_duplicate_url_updates_existing(
        self, repository, make_feed, make_validation
    ):
        """Property 10: Duplicate URL handling."""
        feed1 = make_feed(url="http://cam.example.com/video.mjpg")
        validation1 = make_validation(response_time_ms=100)
        id1 = await repository.store_feed(feed1, validation1)

        feed2 = make_feed(url="http://cam.example.com/video.mjpg")
        validation2 = make_validation(response_time_ms=200)
        id2 = await repository.store_feed(feed2, validation2)

        # Should return same ID (updated, not duplicated)
        assert id1 == id2

        retrieved = await repository.get_feed(id1)
        assert retrieved.response_time_ms == 200

    async def test_unique_identifiers(self, repository, make_feed, make_validation):
        """Property 9: Unique identifier assignment."""
        ids = set()
        for i in range(10):
            feed = make_feed()
            validation = make_validation()
            feed_id = await repository.store_feed(feed, validation)
            ids.add(feed_id)

        assert len(ids) == 10


class TestGetFeed:
    async def test_get_nonexistent_feed(self, repository):
        result = await repository.get_feed("nonexistent-id")
        assert result is None


class TestQueryFeeds:
    async def test_query_with_no_filters(
        self, repository, make_feed, make_validation
    ):
        for _ in range(5):
            await repository.store_feed(make_feed(), make_validation())

        result = await repository.query_feeds(FeedFilters(), Pagination())
        assert result.total_count == 5
        assert len(result.feeds) == 5

    async def test_query_active_only(self, repository, make_feed, make_validation):
        """Property 17: Active feed filtering."""
        # Store active feeds
        for _ in range(3):
            await repository.store_feed(make_feed(), make_validation(is_valid=True))

        # Store inactive feed
        feed = make_feed()
        await repository.store_feed(feed, make_validation(is_valid=False))

        result = await repository.query_feeds(
            FeedFilters(is_active=True), Pagination()
        )
        assert all(f.is_active for f in result.feeds)

    async def test_query_by_location(self, repository, make_feed, make_validation):
        """Property 18: Location filter accuracy."""
        await repository.store_feed(
            make_feed(location="New York"), make_validation()
        )
        await repository.store_feed(
            make_feed(location="Los Angeles"), make_validation()
        )
        await repository.store_feed(
            make_feed(location="New York City"), make_validation()
        )

        result = await repository.query_feeds(
            FeedFilters(location="New York"), Pagination()
        )
        assert result.total_count >= 1
        for feed in result.feeds:
            assert "New York" in feed.location

    async def test_pagination(self, repository, make_feed, make_validation):
        """Property 21: Pagination correctness."""
        for _ in range(15):
            await repository.store_feed(make_feed(), make_validation())

        page1 = await repository.query_feeds(
            FeedFilters(), Pagination(page=1, page_size=5)
        )
        assert len(page1.feeds) == 5
        assert page1.total_count == 15

        page2 = await repository.query_feeds(
            FeedFilters(), Pagination(page=2, page_size=5)
        )
        assert len(page2.feeds) == 5

        page3 = await repository.query_feeds(
            FeedFilters(), Pagination(page=3, page_size=5)
        )
        assert len(page3.feeds) == 5

        # No overlap between pages
        page1_ids = {f.id for f in page1.feeds}
        page2_ids = {f.id for f in page2.feeds}
        page3_ids = {f.id for f in page3.feeds}
        assert page1_ids.isdisjoint(page2_ids)
        assert page2_ids.isdisjoint(page3_ids)

    async def test_pagination_last_page_partial(
        self, repository, make_feed, make_validation
    ):
        for _ in range(7):
            await repository.store_feed(make_feed(), make_validation())

        result = await repository.query_feeds(
            FeedFilters(), Pagination(page=2, page_size=5)
        )
        assert len(result.feeds) == 2
        assert result.total_count == 7


class TestValidationTracking:
    async def test_increment_failure_count(
        self, repository, make_feed, make_validation
    ):
        """Property 14: Failure count increment."""
        feed = make_feed()
        feed_id = await repository.store_feed(feed, make_validation())

        count = await repository.increment_failure_count(feed_id)
        assert count == 1

        count = await repository.increment_failure_count(feed_id)
        assert count == 2

    async def test_reset_failure_count(self, repository, make_feed, make_validation):
        """Property 16: Failure count reset on success."""
        feed = make_feed()
        feed_id = await repository.store_feed(feed, make_validation())

        await repository.increment_failure_count(feed_id)
        await repository.increment_failure_count(feed_id)

        result = await repository.reset_failure_count(feed_id)
        assert result is True

        retrieved = await repository.get_feed(feed_id)
        assert retrieved.failure_count == 0

    async def test_mark_inactive(self, repository, make_feed, make_validation):
        """Property 15: Threshold-based deactivation."""
        feed = make_feed()
        feed_id = await repository.store_feed(feed, make_validation())

        result = await repository.mark_inactive(feed_id)
        assert result is True

        retrieved = await repository.get_feed(feed_id)
        assert retrieved.is_active is False

    async def test_update_validation(self, repository, make_feed, make_validation):
        feed = make_feed()
        feed_id = await repository.store_feed(feed, make_validation(response_time_ms=100))

        new_validation = make_validation(response_time_ms=250)
        result = await repository.update_validation(feed_id, new_validation)
        assert result is True

        retrieved = await repository.get_feed(feed_id)
        assert retrieved.response_time_ms == 250


class TestOperations:
    async def test_record_and_get_operation(self, repository):
        """Property 12: Operation logging completeness."""
        now = datetime.now(timezone.utc)
        op_id = await repository.record_operation(
            operation_type="scraping",
            start_time=now,
            status="running",
        )
        assert op_id is not None

        await repository.update_operation(
            op_id=op_id,
            end_time=now,
            feeds_discovered=10,
            sources_scraped=3,
            status="completed",
        )

        last_op = await repository.get_last_successful_operation("scraping")
        assert last_op is not None
        assert last_op["feeds_discovered"] == 10

    async def test_active_feed_count(self, repository, make_feed, make_validation):
        for _ in range(5):
            await repository.store_feed(make_feed(), make_validation(is_valid=True))
        for _ in range(2):
            await repository.store_feed(make_feed(), make_validation(is_valid=False))

        count = await repository.get_active_feed_count()
        assert count == 5
