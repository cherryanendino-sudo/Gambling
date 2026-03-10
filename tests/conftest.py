"""Shared test fixtures for the Public Camera Scraper test suite."""

import asyncio
import os
import tempfile
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio

from camera_scraper.config import AppConfig, ConfigManager
from camera_scraper.job_queue import JobQueue
from camera_scraper.models import (
    CameraFeed,
    FeedFilters,
    Pagination,
    SourceConfig,
    ValidationResult,
)
from camera_scraper.repository import Repository
from camera_scraper.scraper import Scraper
from camera_scraper.validator import Validator


@pytest.fixture
def sample_feed():
    """Create a sample CameraFeed for testing."""
    now = datetime.now(timezone.utc)
    return CameraFeed(
        id=str(uuid.uuid4()),
        url="http://example.com/camera.mjpg",
        source_url="http://example.com/cameras",
        discovery_timestamp=now,
        last_validation_timestamp=now,
        response_time_ms=150,
        is_active=True,
        location="New York, USA",
        description="Test camera feed",
        failure_count=0,
        content_type="video/x-motion-jpeg",
    )


@pytest.fixture
def sample_validation():
    """Create a sample successful ValidationResult."""
    return ValidationResult(
        is_valid=True,
        response_time_ms=150,
        status_code=200,
        content_type="video/x-motion-jpeg",
        timestamp=datetime.now(timezone.utc),
    )


@pytest.fixture
def sample_failed_validation():
    """Create a sample failed ValidationResult."""
    return ValidationResult(
        is_valid=False,
        response_time_ms=10000,
        status_code=None,
        content_type=None,
        error_message="Connection timeout",
        timestamp=datetime.now(timezone.utc),
    )


@pytest.fixture
def sample_source_config():
    """Create a sample SourceConfig."""
    return SourceConfig(
        url="http://example.com/cameras",
        url_pattern=r"http://.*\.mjpg",
        rate_limit_requests=10,
        rate_limit_period=60,
        enabled=True,
    )


@pytest_asyncio.fixture
async def repository(tmp_path):
    """Create a temporary repository for testing."""
    db_path = str(tmp_path / "test.db")
    repo = Repository(db_path=db_path)
    await repo.initialize()
    yield repo
    await repo.close()


@pytest.fixture
def scraper():
    """Create a Scraper instance for testing."""
    return Scraper(max_retries=1)


@pytest.fixture
def validator():
    """Create a Validator instance for testing."""
    return Validator(timeout=5, max_concurrent=5)


@pytest.fixture
def job_queue():
    """Create a JobQueue instance for testing."""
    return JobQueue(max_size=100)


@pytest.fixture
def sample_html_with_cameras():
    """HTML content containing camera feed URLs."""
    return """
    <html>
    <body>
        <h1>Public Cameras</h1>
        <div class="camera-list">
            <div class="camera-item">
                <a href="http://cam1.example.com/video.mjpg" title="Downtown Camera">
                    <span class="location">New York</span>
                </a>
            </div>
            <div class="camera-item">
                <a href="http://cam2.example.com/snapshot.jpg?size=640x480" title="Beach Camera">
                    <span class="location">Miami</span>
                </a>
            </div>
            <div class="camera-item">
                <img src="http://cam3.example.com/live.mjpeg" alt="Mountain View">
            </div>
            <div class="camera-item">
                <a href="http://cam4.example.com/axis-cgi/mjpg/video.cgi" title="Office Camera">
                    <span class="location">San Francisco</span>
                </a>
            </div>
            <div class="not-a-camera">
                <a href="http://example.com/about">About Us</a>
            </div>
        </div>
        <script>
            var stream_url = "http://cam5.example.com/live/stream.m3u8";
        </script>
    </body>
    </html>
    """


@pytest.fixture
def sample_html_empty():
    """HTML content with no camera feeds."""
    return "<html><body><h1>No cameras here</h1></body></html>"


@pytest.fixture
def sample_html_malformed():
    """Malformed HTML content."""
    return "<html><body><div><a href='broken"
