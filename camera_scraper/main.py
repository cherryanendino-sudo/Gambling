"""Application entry point for the Public Camera Scraper."""

import asyncio
import sys

from camera_scraper.api import create_api
from camera_scraper.config import ConfigManager
from camera_scraper.job_queue import JobQueue
from camera_scraper.logging_config import setup_logging
from camera_scraper.repository import Repository
from camera_scraper.scheduler import Scheduler
from camera_scraper.scraper import Scraper
from camera_scraper.validator import Validator


def create_application():
    """Bootstrap and return the full application stack.

    Returns:
        Tuple of (FastAPI app, Scheduler, Repository, ConfigManager).
    """
    config_manager = ConfigManager()
    config = config_manager.config

    setup_logging(level=config.logging.level, log_format=config.logging.format)

    repository = Repository(db_path=config.database.path)

    validator = Validator(
        timeout=config.validator.timeout_seconds,
        max_concurrent=config.validator.max_concurrent,
        supported_content_types=frozenset(config.validator.supported_content_types),
    )

    scraper = Scraper(max_retries=config.scraper.max_retries)

    job_queue = JobQueue()

    scheduler = Scheduler(
        repository=repository,
        scraper=scraper,
        validator=validator,
        job_queue=job_queue,
        config_manager=config_manager,
    )

    api = create_api(repository, config, scheduler=scheduler)

    @api.on_event("startup")
    async def startup():
        await repository.initialize()
        await scheduler.start()

    @api.on_event("shutdown")
    async def shutdown():
        await scheduler.stop()
        await repository.close()

    return api, scheduler, repository, config_manager


# Create the default app instance for uvicorn
app = create_application()[0]
