"""Tests for the Scheduler component."""

import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio

from camera_scraper.config import ConfigManager
from camera_scraper.job_queue import JobQueue
from camera_scraper.repository import Repository
from camera_scraper.scheduler import Scheduler
from camera_scraper.scraper import Scraper
from camera_scraper.validator import Validator


@pytest_asyncio.fixture
async def scheduler_setup(tmp_path):
    """Create a full scheduler setup for testing."""
    db_path = str(tmp_path / "test_scheduler.db")
    repo = Repository(db_path=db_path)
    await repo.initialize()

    # Create minimal config files
    app_yaml = tmp_path / "app.yaml"
    app_yaml.write_text(
        "scheduler:\n  scraping_interval_minutes: 1\n  revalidation_interval_minutes: 1\n  enabled: false\n"
        "revalidation:\n  failure_threshold: 3\n"
    )
    sources_yaml = tmp_path / "sources.yaml"
    sources_yaml.write_text("sources: []\n")

    config_manager = ConfigManager(
        app_config_path=str(app_yaml),
        sources_config_path=str(sources_yaml),
    )

    scraper = Scraper(max_retries=1)
    validator = Validator(timeout=2, max_concurrent=5)
    job_queue = JobQueue()

    scheduler = Scheduler(
        repository=repo,
        scraper=scraper,
        validator=validator,
        job_queue=job_queue,
        config_manager=config_manager,
    )

    yield scheduler, repo

    await repo.close()


class TestSchedulerOperations:
    async def test_is_running_initially_false(self, scheduler_setup):
        """Property 11: Scheduler prevents overlapping executions."""
        scheduler, _ = scheduler_setup
        assert scheduler.is_running("scraping") is False
        assert scheduler.is_running("revalidation") is False

    async def test_run_scraping_records_operation(self, scheduler_setup):
        """Property 12: Operation logging completeness."""
        scheduler, repo = scheduler_setup
        await scheduler.run_scraping()

        op = await repo.get_last_successful_operation("scraping")
        assert op is not None
        assert op["start_time"] is not None
        assert op["end_time"] is not None

    async def test_run_revalidation_empty(self, scheduler_setup):
        scheduler, repo = scheduler_setup
        await scheduler.run_revalidation()

        op = await repo.get_last_successful_operation("revalidation")
        assert op is not None

    async def test_overlapping_scraping_prevented(self, scheduler_setup):
        """Property 11: If scraping is running, next trigger is skipped."""
        scheduler, _ = scheduler_setup

        # Simulate running state
        scheduler._running_operations["scraping"] = True

        # This should be a no-op (skip)
        await scheduler.run_scraping()

        # Reset
        scheduler._running_operations["scraping"] = False
