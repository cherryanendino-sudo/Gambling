"""Tests for the Scraper component."""

import pytest

from camera_scraper.scraper import Scraper


class TestExtractFeeds:
    """Tests for feed URL extraction from HTML."""

    def test_extract_camera_urls_from_html(self, scraper, sample_html_with_cameras):
        """Property 2: URL extraction completeness."""
        feeds = scraper.extract_feeds(
            sample_html_with_cameras,
            "http://example.com/cameras",
        )
        urls = [f.url for f in feeds]

        # Should find camera URLs
        assert any("cam1.example.com" in u for u in urls)
        assert any("cam2.example.com" in u for u in urls)
        assert any("cam3.example.com" in u for u in urls)
        assert any("cam4.example.com" in u for u in urls)
        assert any("cam5.example.com" in u for u in urls)

    def test_extract_with_url_pattern(self, scraper, sample_html_with_cameras):
        """Property 2 with pattern filtering."""
        feeds = scraper.extract_feeds(
            sample_html_with_cameras,
            "http://example.com/cameras",
            url_pattern=r".*\.mjpg$",
        )
        urls = [f.url for f in feeds]
        assert len(urls) >= 1
        assert all(u.endswith(".mjpg") for u in urls)

    def test_extract_metadata(self, scraper, sample_html_with_cameras):
        """Property 3: Metadata extraction preservation."""
        feeds = scraper.extract_feeds(
            sample_html_with_cameras,
            "http://example.com/cameras",
        )

        # At least some feeds should have descriptions from title attributes
        descriptions = [f.description for f in feeds if f.description]
        assert len(descriptions) > 0

    def test_extract_from_empty_html(self, scraper, sample_html_empty):
        feeds = scraper.extract_feeds(
            sample_html_empty,
            "http://example.com/cameras",
        )
        assert len(feeds) == 0

    def test_extract_from_malformed_html(self, scraper, sample_html_malformed):
        """Property 22: Error resilience - malformed HTML should not crash."""
        feeds = scraper.extract_feeds(
            sample_html_malformed,
            "http://example.com/cameras",
        )
        # Should not raise, may return 0 or some feeds
        assert isinstance(feeds, list)

    def test_no_duplicate_urls(self, scraper):
        """Extracted feeds should have unique URLs."""
        html = """
        <html><body>
            <a href="http://cam.example.com/video.mjpg">Link 1</a>
            <a href="http://cam.example.com/video.mjpg">Link 2</a>
            <img src="http://cam.example.com/video.mjpg">
        </body></html>
        """
        feeds = scraper.extract_feeds(
            html,
            "http://example.com",
            url_pattern=r".*\.mjpg",
        )
        urls = [f.url for f in feeds]
        assert len(urls) == len(set(urls))

    def test_source_url_preserved(self, scraper, sample_html_with_cameras):
        """Each feed should reference its discovery source."""
        source = "http://example.com/cameras"
        feeds = scraper.extract_feeds(sample_html_with_cameras, source)
        for feed in feeds:
            assert feed.source_url == source

    def test_feeds_have_unique_ids(self, scraper, sample_html_with_cameras):
        """Property 9: Each extracted feed should have a unique ID."""
        feeds = scraper.extract_feeds(
            sample_html_with_cameras,
            "http://example.com/cameras",
        )
        ids = [f.id for f in feeds]
        assert len(ids) == len(set(ids))

    def test_extract_with_invalid_pattern(self, scraper, sample_html_with_cameras):
        """Property 27: Invalid pattern should fall through gracefully."""
        feeds = scraper.extract_feeds(
            sample_html_with_cameras,
            "http://example.com/cameras",
            url_pattern="[invalid",
        )
        # Should not crash, may use default patterns
        assert isinstance(feeds, list)
