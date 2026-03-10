"""Configuration management with YAML loading and hot-reload support."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

from camera_scraper.logging_config import get_logger
from camera_scraper.models import SourceConfig

logger = get_logger("config")


@dataclass
class DatabaseConfig:
    path: str = "data/camera_feeds.db"


@dataclass
class SchedulerConfig:
    scraping_interval_minutes: int = 60
    revalidation_interval_minutes: int = 360
    enabled: bool = True


@dataclass
class ValidatorConfig:
    timeout_seconds: int = 10
    max_concurrent: int = 20
    supported_content_types: list[str] = field(
        default_factory=lambda: [
            "image/jpeg",
            "image/png",
            "image/gif",
            "video/x-motion-jpeg",
            "multipart/x-mixed-replace",
            "application/octet-stream",
            "video/mp4",
            "video/webm",
        ]
    )


@dataclass
class ScraperConfig:
    default_rate_limit_requests: int = 10
    default_rate_limit_period: int = 60
    max_retries: int = 3


@dataclass
class RevalidationConfig:
    failure_threshold: int = 5


@dataclass
class ApiConfig:
    host: str = "0.0.0.0"
    port: int = 8000
    default_page_size: int = 50
    max_page_size: int = 200
    export_max_feeds: int = 10000


@dataclass
class LoggingConfig:
    level: str = "INFO"
    format: str = "json"


@dataclass
class AppConfig:
    """Complete application configuration."""

    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    scheduler: SchedulerConfig = field(default_factory=SchedulerConfig)
    validator: ValidatorConfig = field(default_factory=ValidatorConfig)
    scraper: ScraperConfig = field(default_factory=ScraperConfig)
    revalidation: RevalidationConfig = field(default_factory=RevalidationConfig)
    api: ApiConfig = field(default_factory=ApiConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    sources: list[SourceConfig] = field(default_factory=list)


def _parse_source_config(data: dict) -> SourceConfig:
    """Parse a source configuration dictionary into a SourceConfig."""
    return SourceConfig(
        url=data.get("url", ""),
        url_pattern=data.get("url_pattern"),
        rate_limit_requests=data.get("rate_limit_requests", 10),
        rate_limit_period=data.get("rate_limit_period", 60),
        enabled=data.get("enabled", True),
    )


def _validate_source_config(source: SourceConfig) -> list[str]:
    """Validate a source config and return list of warnings."""
    warnings = []
    if not source.url:
        warnings.append("Source has empty URL")
    if source.rate_limit_requests <= 0:
        warnings.append(f"Source {source.url}: rate_limit_requests must be positive")
    if source.rate_limit_period <= 0:
        warnings.append(f"Source {source.url}: rate_limit_period must be positive")
    return warnings


def load_app_config(app_config_path: str = "config/app.yaml") -> AppConfig:
    """Load application configuration from YAML file.

    Args:
        app_config_path: Path to the app configuration file.

    Returns:
        Populated AppConfig instance.
    """
    config = AppConfig()

    try:
        path = Path(app_config_path)
        if path.exists():
            with open(path) as f:
                data = yaml.safe_load(f) or {}

            if "database" in data:
                config.database = DatabaseConfig(**data["database"])
            if "scheduler" in data:
                config.scheduler = SchedulerConfig(**data["scheduler"])
            if "validator" in data:
                config.validator = ValidatorConfig(**data["validator"])
            if "scraper" in data:
                config.scraper = ScraperConfig(**data["scraper"])
            if "revalidation" in data:
                config.revalidation = RevalidationConfig(**data["revalidation"])
            if "api" in data:
                config.api = ApiConfig(**data["api"])
            if "logging" in data:
                config.logging = LoggingConfig(**data["logging"])
        else:
            logger.warning(f"Config file not found at {app_config_path}, using defaults")

    except yaml.YAMLError as e:
        logger.error(f"Failed to parse config file: {e}")
    except Exception as e:
        logger.error(f"Failed to load config: {e}")

    return config


def load_sources_config(sources_config_path: str = "config/sources.yaml") -> list[SourceConfig]:
    """Load source configurations from YAML file.

    Args:
        sources_config_path: Path to the sources configuration file.

    Returns:
        List of validated SourceConfig instances.
    """
    sources: list[SourceConfig] = []

    try:
        path = Path(sources_config_path)
        if not path.exists():
            logger.warning(f"Sources config not found at {sources_config_path}")
            return sources

        with open(path) as f:
            data = yaml.safe_load(f) or {}

        raw_sources = data.get("sources", [])
        for raw in raw_sources:
            source = _parse_source_config(raw)
            warnings = _validate_source_config(source)
            for w in warnings:
                logger.warning(w)
            if source.url:
                sources.append(source)
            else:
                logger.warning("Skipping source with empty URL")

    except yaml.YAMLError as e:
        logger.error(f"Failed to parse sources config: {e}")
    except Exception as e:
        logger.error(f"Failed to load sources config: {e}")

    return sources


class ConfigManager:
    """Manages configuration with hot-reload support.

    Watches configuration files and reloads when changes are detected.
    """

    def __init__(
        self,
        app_config_path: str = "config/app.yaml",
        sources_config_path: str = "config/sources.yaml",
    ):
        self._app_config_path = app_config_path
        self._sources_config_path = sources_config_path
        self._lock = threading.Lock()

        self._app_config = load_app_config(app_config_path)
        self._sources = load_sources_config(sources_config_path)
        self._app_config.sources = self._sources

        self._app_mtime: Optional[float] = self._get_mtime(app_config_path)
        self._sources_mtime: Optional[float] = self._get_mtime(sources_config_path)

    @staticmethod
    def _get_mtime(path: str) -> Optional[float]:
        """Get file modification time, or None if file doesn't exist."""
        try:
            return os.path.getmtime(path)
        except OSError:
            return None

    def check_and_reload(self) -> bool:
        """Check if config files changed and reload if needed.

        Returns:
            True if configuration was reloaded.
        """
        reloaded = False

        with self._lock:
            app_mtime = self._get_mtime(self._app_config_path)
            sources_mtime = self._get_mtime(self._sources_config_path)

            if app_mtime != self._app_mtime:
                logger.info("App config file changed, reloading")
                self._app_config = load_app_config(self._app_config_path)
                self._app_mtime = app_mtime
                reloaded = True

            if sources_mtime != self._sources_mtime:
                logger.info("Sources config file changed, reloading")
                self._sources = load_sources_config(self._sources_config_path)
                self._sources_mtime = sources_mtime
                reloaded = True

            if reloaded:
                self._app_config.sources = self._sources

        return reloaded

    @property
    def config(self) -> AppConfig:
        """Get the current application configuration."""
        with self._lock:
            return self._app_config

    @property
    def sources(self) -> list[SourceConfig]:
        """Get the current source configurations."""
        with self._lock:
            return list(self._sources)
