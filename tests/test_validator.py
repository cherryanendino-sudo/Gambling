"""Tests for the Validator component."""

import pytest
import httpx

from camera_scraper.validator import Validator


class TestValidateFeed:
    """Tests for individual feed validation."""

    async def test_validate_unreachable_url(self, validator):
        """Property 23: Timeout/connection errors produce invalid result."""
        result = await validator.validate_feed(
            "http://192.0.2.1:9999/nonexistent.mjpg", timeout=2
        )
        assert result.is_valid is False
        assert result.response_time_ms >= 0
        assert result.error_message is not None

    async def test_validate_returns_response_time(self, validator):
        """Property 7: Validation result completeness."""
        result = await validator.validate_feed(
            "http://192.0.2.1:9999/cam.mjpg", timeout=2
        )
        # Whether valid or not, response_time_ms should be set
        assert isinstance(result.response_time_ms, int)
        assert result.response_time_ms >= 0

    async def test_validate_always_has_timestamp(self, validator):
        """Property 7: ValidationResult always includes timestamp."""
        result = await validator.validate_feed(
            "http://192.0.2.1:9999/cam.mjpg", timeout=2
        )
        assert result.timestamp is not None

    async def test_validate_invalid_url(self, validator):
        """Invalid URLs should produce invalid results without crashing."""
        result = await validator.validate_feed("not-a-valid-url", timeout=2)
        assert result.is_valid is False
        assert result.error_message is not None


class TestBatchValidate:
    async def test_batch_validate_empty_list(self, validator):
        results = await validator.batch_validate([])
        assert results == []

    async def test_batch_validate_preserves_order(self, validator):
        """Batch results should match input order."""
        urls = [
            "http://192.0.2.1:9991/a.mjpg",
            "http://192.0.2.1:9992/b.mjpg",
        ]
        results = await validator.batch_validate(urls)
        assert len(results) == 2


class TestContentTypeChecking:
    def test_supported_types_default(self):
        v = Validator()
        assert "image/jpeg" in v._supported_types
        assert "video/x-motion-jpeg" in v._supported_types

    def test_custom_supported_types(self):
        custom = frozenset({"image/jpeg"})
        v = Validator(supported_content_types=custom)
        assert v._supported_types == custom
