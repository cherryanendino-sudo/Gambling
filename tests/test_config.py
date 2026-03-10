"""Tests for configuration management."""

import pytest

from camera_scraper.config import (
    AppConfig,
    ConfigManager,
    load_app_config,
    load_sources_config,
    _validate_source_config,
)
from camera_scraper.models import SourceConfig


class TestLoadAppConfig:
    def test_load_default_config(self):
        config = load_app_config("nonexistent.yaml")
        assert isinstance(config, AppConfig)
        assert config.database.path == "data/camera_feeds.db"
        assert config.validator.timeout_seconds == 10

    def test_load_existing_config(self):
        config = load_app_config("config/app.yaml")
        assert config.database.path == "data/camera_feeds.db"
        assert config.scheduler.scraping_interval_minutes == 60

    def test_load_invalid_yaml(self, tmp_path):
        bad_file = tmp_path / "bad.yaml"
        bad_file.write_text(": : : invalid yaml [[[")
        config = load_app_config(str(bad_file))
        # Should return defaults on parse error
        assert isinstance(config, AppConfig)


class TestLoadSourcesConfig:
    def test_load_sources(self):
        sources = load_sources_config("config/sources.yaml")
        assert len(sources) >= 1
        assert all(s.url for s in sources)

    def test_load_nonexistent_sources(self):
        sources = load_sources_config("nonexistent_sources.yaml")
        assert sources == []

    def test_load_empty_sources(self, tmp_path):
        empty_file = tmp_path / "empty.yaml"
        empty_file.write_text("sources: []\n")
        sources = load_sources_config(str(empty_file))
        assert sources == []


class TestValidateSourceConfig:
    def test_valid_config(self):
        source = SourceConfig(url="http://example.com", rate_limit_requests=5, rate_limit_period=60)
        warnings = _validate_source_config(source)
        assert len(warnings) == 0

    def test_empty_url(self):
        """Property 27: Configuration validation logs warnings."""
        source = SourceConfig(url="", rate_limit_requests=5, rate_limit_period=60)
        warnings = _validate_source_config(source)
        assert len(warnings) > 0

    def test_invalid_rate_limit(self):
        source = SourceConfig(url="http://example.com", rate_limit_requests=0, rate_limit_period=60)
        warnings = _validate_source_config(source)
        assert len(warnings) > 0


class TestConfigManager:
    def test_create_with_defaults(self, tmp_path):
        app_yaml = tmp_path / "app.yaml"
        app_yaml.write_text("database:\n  path: test.db\n")
        sources_yaml = tmp_path / "sources.yaml"
        sources_yaml.write_text("sources: []\n")

        manager = ConfigManager(str(app_yaml), str(sources_yaml))
        assert manager.config.database.path == "test.db"
        assert manager.sources == []

    def test_hot_reload(self, tmp_path):
        """Property 26: Configuration reload without restart."""
        import time

        app_yaml = tmp_path / "app.yaml"
        app_yaml.write_text("database:\n  path: original.db\n")
        sources_yaml = tmp_path / "sources.yaml"
        sources_yaml.write_text("sources: []\n")

        manager = ConfigManager(str(app_yaml), str(sources_yaml))
        assert manager.config.database.path == "original.db"

        # Ensure mtime difference is detectable
        time.sleep(0.1)

        # Modify config file
        app_yaml.write_text("database:\n  path: updated.db\n")

        # Should detect change and reload
        reloaded = manager.check_and_reload()
        assert reloaded is True
        assert manager.config.database.path == "updated.db"

    def test_no_reload_when_unchanged(self, tmp_path):
        app_yaml = tmp_path / "app.yaml"
        app_yaml.write_text("database:\n  path: test.db\n")
        sources_yaml = tmp_path / "sources.yaml"
        sources_yaml.write_text("sources: []\n")

        manager = ConfigManager(str(app_yaml), str(sources_yaml))
        reloaded = manager.check_and_reload()
        assert reloaded is False
