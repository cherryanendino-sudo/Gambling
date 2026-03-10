"""Tests for the API endpoints."""

import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from camera_scraper.api import create_api
from camera_scraper.models import CameraFeed, ValidationResult
from camera_scraper.repository import Repository


@pytest.fixture
def make_feed():
    def _make(url=None, location=None, is_active=True):
        now = datetime.now(timezone.utc)
        return CameraFeed(
            id=str(uuid.uuid4()),
            url=url or f"http://cam{uuid.uuid4().hex[:8]}.example.com/video.mjpg",
            source_url="http://example.com",
            discovery_timestamp=now,
            last_validation_timestamp=now,
            response_time_ms=150,
            is_active=is_active,
            location=location,
        )

    return _make


@pytest.fixture
def make_validation():
    def _make(is_valid=True):
        return ValidationResult(
            is_valid=is_valid,
            response_time_ms=150,
            status_code=200,
            content_type="image/jpeg",
            timestamp=datetime.now(timezone.utc),
        )

    return _make


@pytest_asyncio.fixture
async def api_client(tmp_path, make_feed, make_validation):
    """Create an API test client with seeded data."""
    db_path = str(tmp_path / "test_api.db")
    repo = Repository(db_path=db_path)
    await repo.initialize()

    # Seed some data
    for i in range(5):
        await repo.store_feed(
            make_feed(location="New York" if i < 3 else "London"),
            make_validation(),
        )

    app = create_api(repo)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    await repo.close()


@pytest_asyncio.fixture
async def empty_api_client(tmp_path):
    """Create an API test client with no data."""
    db_path = str(tmp_path / "test_api_empty.db")
    repo = Repository(db_path=db_path)
    await repo.initialize()

    app = create_api(repo)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    await repo.close()


class TestGetFeeds:
    async def test_get_all_feeds(self, api_client):
        response = await api_client.get("/feeds")
        assert response.status_code == 200
        data = response.json()
        assert "feeds" in data
        assert "total_count" in data
        assert data["total_count"] == 5

    async def test_get_feeds_with_location_filter(self, api_client):
        """Property 18: Location filter accuracy."""
        response = await api_client.get("/feeds?location=New York")
        assert response.status_code == 200
        data = response.json()
        for feed in data["feeds"]:
            assert "New York" in feed["location"]

    async def test_get_feeds_pagination(self, api_client):
        """Property 21: Pagination correctness."""
        response = await api_client.get("/feeds?page=1&page_size=2")
        assert response.status_code == 200
        data = response.json()
        assert len(data["feeds"]) == 2
        assert data["total_count"] == 5
        assert data["page"] == 1

    async def test_get_feeds_invalid_status(self, api_client):
        response = await api_client.get("/feeds?status=unknown")
        assert response.status_code == 400


class TestGetFeedById:
    async def test_get_existing_feed(self, api_client):
        # First get all feeds to find an ID
        response = await api_client.get("/feeds")
        feeds = response.json()["feeds"]
        feed_id = feeds[0]["id"]

        response = await api_client.get(f"/feeds/{feed_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == feed_id

    async def test_get_nonexistent_feed(self, api_client):
        """Property 19: ID-based retrieval - 404 for nonexistent."""
        response = await api_client.get("/feeds/nonexistent-id")
        assert response.status_code == 404

    async def test_feed_response_completeness(self, api_client):
        """Property 20: API response completeness."""
        response = await api_client.get("/feeds")
        feed = response.json()["feeds"][0]

        required_fields = [
            "id",
            "url",
            "location",
            "description",
            "source_url",
            "discovery_timestamp",
            "last_validation_timestamp",
            "response_time_ms",
            "failure_count",
            "is_active",
            "content_type",
        ]
        for field in required_fields:
            assert field in feed, f"Missing field: {field}"


class TestExportFeeds:
    async def test_export_json(self, api_client):
        """Property 28: Export format support (JSON)."""
        response = await api_client.get("/feeds/export?format=json")
        assert response.status_code == 200
        data = response.json()
        assert "feeds" in data

    async def test_export_csv(self, api_client):
        """Property 28: Export format support (CSV)."""
        response = await api_client.get("/feeds/export?format=csv")
        assert response.status_code == 200
        assert "text/csv" in response.headers["content-type"]
        content = response.text
        assert "id" in content  # CSV header
        assert "url" in content

    async def test_export_invalid_format(self, api_client):
        response = await api_client.get("/feeds/export?format=xml")
        assert response.status_code == 400

    async def test_export_with_filter(self, api_client):
        """Property 30: Filtered export accuracy."""
        response = await api_client.get(
            "/feeds/export?format=json&location=New York"
        )
        data = response.json()
        for feed in data["feeds"]:
            assert "New York" in feed["location"]

    async def test_export_empty_csv(self, empty_api_client):
        response = await empty_api_client.get("/feeds/export?format=csv")
        assert response.status_code == 200


class TestHealth:
    async def test_health_endpoint(self, api_client):
        """Property 31: Health endpoint completeness."""
        response = await api_client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "active_feed_count" in data
        assert "last_scraping_operation" in data
        assert "last_revalidation_operation" in data
        assert "timestamp" in data

    async def test_health_reports_active_count(self, api_client):
        response = await api_client.get("/health")
        data = response.json()
        assert data["active_feed_count"] >= 0
