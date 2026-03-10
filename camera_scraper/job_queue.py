"""Async job queue for decoupling feed discovery from validation."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Optional

from camera_scraper.logging_config import get_logger
from camera_scraper.models import CameraFeed

logger = get_logger("job_queue")


@dataclass
class ValidationJob:
    """A job to validate a discovered camera feed."""

    feed: CameraFeed
    retry_count: int = 0
    max_retries: int = 3


class JobQueue:
    """Async job queue with backpressure management.

    Provides a bounded queue that decouples feed discovery from validation.
    When the queue is full, producers will block (backpressure).
    """

    def __init__(self, max_size: int = 1000):
        self._queue: asyncio.Queue[ValidationJob] = asyncio.Queue(maxsize=max_size)
        self._max_size = max_size

    async def enqueue(self, job: ValidationJob) -> bool:
        """Add a validation job to the queue.

        Blocks if the queue is full (backpressure).

        Args:
            job: Validation job to enqueue.

        Returns:
            True if the job was enqueued.
        """
        try:
            await asyncio.wait_for(self._queue.put(job), timeout=30.0)
            return True
        except asyncio.TimeoutError:
            logger.warning("Queue full, job rejected after timeout")
            return False

    async def dequeue(self, timeout: float = 5.0) -> Optional[ValidationJob]:
        """Remove and return a job from the queue.

        Args:
            timeout: Maximum time to wait for a job.

        Returns:
            ValidationJob or None if timeout.
        """
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    def size(self) -> int:
        """Return the current number of jobs in the queue."""
        return self._queue.qsize()

    def is_full(self) -> bool:
        """Check if the queue is at capacity."""
        return self._queue.full()

    def is_empty(self) -> bool:
        """Check if the queue has no pending jobs."""
        return self._queue.empty()

    def task_done(self) -> None:
        """Mark a dequeued job as completed."""
        self._queue.task_done()

    async def drain(self) -> list[ValidationJob]:
        """Remove and return all jobs from the queue.

        Returns:
            List of all pending jobs.
        """
        jobs: list[ValidationJob] = []
        while not self._queue.empty():
            try:
                job = self._queue.get_nowait()
                jobs.append(job)
            except asyncio.QueueEmpty:
                break
        return jobs
