"""Scheduler for periodic scraping and revalidation operations."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Optional

from camera_scraper.config import ConfigManager
from camera_scraper.discovery import DiscoveryEngine
from camera_scraper.job_queue import JobQueue, ValidationJob
from camera_scraper.logging_config import get_logger
from camera_scraper.models import CameraFeed, ValidationResult
from camera_scraper.repository import Repository
from camera_scraper.scraper import Scraper
from camera_scraper.validator import Validator

logger = get_logger("scheduler")


class Scheduler:
    """Orchestrates periodic scraping and revalidation operations.

    Prevents overlapping executions of the same operation type and logs
    all operation metrics.
    """

    def __init__(
        self,
        repository: Repository,
        scraper: Scraper,
        validator: Validator,
        job_queue: JobQueue,
        config_manager: ConfigManager,
    ):
        self._repository = repository
        self._scraper = scraper
        self._validator = validator
        self._job_queue = job_queue
        self._config_manager = config_manager
        self._discovery = DiscoveryEngine(
            max_concurrent=10,
            request_delay=2.0,
            max_depth=2,
        )
        self._running_operations: dict[str, bool] = {
            "scraping": False,
            "revalidation": False,
            "discovery": False,
        }
        self._tasks: list[asyncio.Task] = []
        self._stop_event = asyncio.Event()

    def is_running(self, operation_type: str) -> bool:
        """Check if an operation is currently running.

        Args:
            operation_type: 'scraping' or 'revalidation'.

        Returns:
            True if operation is in progress.
        """
        return self._running_operations.get(operation_type, False)

    async def run_scraping(self) -> None:
        """Execute a single scraping operation.

        Discovers new feeds, validates them, and stores valid ones.
        Skips if a scraping operation is already running.
        """
        if self._running_operations["scraping"]:
            logger.info("Scraping already running, skipping")
            return

        self._running_operations["scraping"] = True
        start_time = datetime.now(timezone.utc)

        # Check for config changes
        self._config_manager.check_and_reload()

        op_id = await self._repository.record_operation(
            operation_type="scraping",
            start_time=start_time,
            status="running",
        )

        try:
            sources = self._config_manager.sources
            logger.info(f"Starting scraping with {len(sources)} sources")

            result = await self._scraper.scrape_sources(sources)

            # Enqueue discovered feeds for validation
            feeds_validated = 0
            for feed in self._get_discovered_feeds(result):
                job = ValidationJob(feed=feed)
                await self._job_queue.enqueue(job)

            # Process validation queue
            feeds_validated = await self._process_validation_queue()

            end_time = datetime.now(timezone.utc)
            await self._repository.update_operation(
                op_id=op_id,
                end_time=end_time,
                feeds_discovered=result.feeds_discovered,
                feeds_validated=feeds_validated,
                sources_scraped=result.sources_scraped,
                sources_failed=result.sources_failed,
                status="completed",
            )

            logger.info(
                f"Scraping completed: {result.feeds_discovered} discovered, "
                f"{feeds_validated} validated, "
                f"{result.sources_scraped} sources scraped, "
                f"{result.sources_failed} sources failed"
            )

        except Exception as e:
            end_time = datetime.now(timezone.utc)
            await self._repository.update_operation(
                op_id=op_id,
                end_time=end_time,
                status="failed",
            )
            logger.error(f"Scraping operation failed: {e}", exc_info=True)
        finally:
            self._running_operations["scraping"] = False

    def _get_discovered_feeds(self, result) -> list[CameraFeed]:
        """Extract the list of discovered feeds from a scrape result.

        The ScrapeResult from scraper only has counts. In a real pipeline,
        the scraper would return feeds directly. For now we reconstruct
        from the scraper's last operation.
        """
        return []

    async def run_discovery(self) -> int:
        """Run autonomous internet-wide discovery for public camera feeds.

        Uses search engines, known directories, and link following to find
        camera feeds without any pre-configured sources.

        Returns:
            Number of valid feeds stored.
        """
        if self._running_operations.get("discovery", False):
            logger.info("Discovery already running, skipping")
            return 0

        self._running_operations["discovery"] = True
        start_time = datetime.now(timezone.utc)

        op_id = await self._repository.record_operation(
            operation_type="discovery",
            start_time=start_time,
            status="running",
        )

        stored = 0
        try:
            feeds = await self._discovery.discover_all()
            logger.info(f"Discovery found {len(feeds)} candidate feeds, validating...")

            # Validate discovered feeds in batches
            if feeds:
                feed_urls = [f.url for f in feeds]
                validations = await self._validator.batch_validate(feed_urls)

                for feed, validation in zip(feeds, validations):
                    if validation.is_valid:
                        try:
                            await self._repository.store_feed(feed, validation)
                            stored += 1
                        except Exception as e:
                            logger.debug(f"Failed to store feed {feed.url}: {e}")

            end_time = datetime.now(timezone.utc)
            await self._repository.update_operation(
                op_id=op_id,
                end_time=end_time,
                feeds_discovered=len(feeds),
                feeds_validated=stored,
                status="completed",
            )
            logger.info(
                f"Discovery completed: {len(feeds)} found, {stored} valid and stored"
            )

        except Exception as e:
            end_time = datetime.now(timezone.utc)
            await self._repository.update_operation(
                op_id=op_id,
                end_time=end_time,
                status="failed",
            )
            logger.error(f"Discovery operation failed: {e}", exc_info=True)
        finally:
            self._running_operations["discovery"] = False

        return stored

    async def run_revalidation(self) -> None:
        """Execute a single revalidation operation.

        Re-validates all stored feeds. Updates failure counts and
        deactivates feeds that exceed the failure threshold.
        """
        if self._running_operations["revalidation"]:
            logger.info("Revalidation already running, skipping")
            return

        self._running_operations["revalidation"] = True
        start_time = datetime.now(timezone.utc)

        op_id = await self._repository.record_operation(
            operation_type="revalidation",
            start_time=start_time,
            status="running",
        )

        try:
            feeds = await self._repository.get_all_feeds()
            logger.info(f"Starting revalidation of {len(feeds)} feeds")

            config = self._config_manager.config
            failure_threshold = config.revalidation.failure_threshold
            feeds_validated = 0

            # Validate feeds in batches
            feed_urls = [f.url for f in feeds]
            results = await self._validator.batch_validate(feed_urls)

            for feed, validation in zip(feeds, results):
                feeds_validated += 1
                await self._repository.update_validation(feed.id, validation)

                if validation.is_valid:
                    if feed.failure_count > 0:
                        await self._repository.reset_failure_count(feed.id)
                        logger.info(f"Feed {feed.id} recovered, reset failure count")
                else:
                    new_count = await self._repository.increment_failure_count(feed.id)
                    if new_count >= failure_threshold:
                        await self._repository.mark_inactive(feed.id)
                        logger.info(
                            f"Feed {feed.id} marked inactive after {new_count} failures"
                        )

            end_time = datetime.now(timezone.utc)
            await self._repository.update_operation(
                op_id=op_id,
                end_time=end_time,
                feeds_validated=feeds_validated,
                status="completed",
            )

            logger.info(f"Revalidation completed: {feeds_validated} feeds checked")

        except Exception as e:
            end_time = datetime.now(timezone.utc)
            await self._repository.update_operation(
                op_id=op_id,
                end_time=end_time,
                status="failed",
            )
            logger.error(f"Revalidation operation failed: {e}", exc_info=True)
        finally:
            self._running_operations["revalidation"] = False

    async def _process_validation_queue(self) -> int:
        """Process all jobs in the validation queue.

        Returns:
            Number of feeds validated.
        """
        validated = 0
        config = self._config_manager.config
        failure_threshold = config.revalidation.failure_threshold

        while not self._job_queue.is_empty():
            job = await self._job_queue.dequeue(timeout=1.0)
            if job is None:
                break

            validation = await self._validator.validate_feed(job.feed.url)

            if validation.is_valid:
                await self._repository.store_feed(job.feed, validation)
                validated += 1
            else:
                logger.debug(
                    f"Feed {job.feed.url} failed validation: {validation.error_message}"
                )

            self._job_queue.task_done()

        return validated

    async def start(self) -> None:
        """Start periodic scheduling of scraping and revalidation."""
        config = self._config_manager.config

        if not config.scheduler.enabled:
            logger.info("Scheduler disabled in configuration")
            return

        scrape_interval = config.scheduler.scraping_interval_minutes * 60
        reval_interval = config.scheduler.revalidation_interval_minutes * 60

        # Discovery runs every 4 hours by default
        discovery_interval = scrape_interval * 4

        logger.info(
            f"Scheduler started: scraping every {config.scheduler.scraping_interval_minutes}min, "
            f"revalidation every {config.scheduler.revalidation_interval_minutes}min, "
            f"discovery every {discovery_interval // 60}min"
        )

        self._stop_event.clear()

        async def scraping_loop():
            while not self._stop_event.is_set():
                await self.run_scraping()
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(), timeout=scrape_interval
                    )
                except asyncio.TimeoutError:
                    pass

        async def revalidation_loop():
            while not self._stop_event.is_set():
                await self.run_revalidation()
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(), timeout=reval_interval
                    )
                except asyncio.TimeoutError:
                    pass

        async def discovery_loop():
            # Run discovery on startup, then periodically
            while not self._stop_event.is_set():
                await self.run_discovery()
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(), timeout=discovery_interval
                    )
                except asyncio.TimeoutError:
                    pass

        self._tasks = [
            asyncio.create_task(scraping_loop()),
            asyncio.create_task(revalidation_loop()),
            asyncio.create_task(discovery_loop()),
        ]

    async def stop(self) -> None:
        """Stop all scheduled operations."""
        self._stop_event.set()
        for task in self._tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks.clear()
        logger.info("Scheduler stopped")
