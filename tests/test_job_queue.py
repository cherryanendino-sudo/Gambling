"""Tests for the JobQueue component."""

import uuid
from datetime import datetime, timezone

import pytest

from camera_scraper.job_queue import JobQueue, ValidationJob
from camera_scraper.models import CameraFeed


def _make_job(url="http://cam.example.com/video.mjpg"):
    now = datetime.now(timezone.utc)
    feed = CameraFeed(
        id=str(uuid.uuid4()),
        url=url,
        source_url="http://example.com",
        discovery_timestamp=now,
        last_validation_timestamp=now,
        response_time_ms=0,
    )
    return ValidationJob(feed=feed)


class TestJobQueue:
    async def test_enqueue_and_dequeue(self, job_queue):
        job = _make_job()
        result = await job_queue.enqueue(job)
        assert result is True
        assert job_queue.size() == 1

        dequeued = await job_queue.dequeue()
        assert dequeued is not None
        assert dequeued.feed.url == job.feed.url

    async def test_queue_ordering(self, job_queue):
        """Jobs should come out in FIFO order."""
        for i in range(3):
            await job_queue.enqueue(_make_job(f"http://cam{i}.example.com/v.mjpg"))

        urls = []
        for _ in range(3):
            job = await job_queue.dequeue()
            urls.append(job.feed.url)

        assert urls == [
            "http://cam0.example.com/v.mjpg",
            "http://cam1.example.com/v.mjpg",
            "http://cam2.example.com/v.mjpg",
        ]

    async def test_dequeue_empty_returns_none(self):
        queue = JobQueue(max_size=100)
        result = await queue.dequeue(timeout=0.1)
        assert result is None

    async def test_size_tracking(self, job_queue):
        assert job_queue.size() == 0
        assert job_queue.is_empty() is True

        await job_queue.enqueue(_make_job())
        assert job_queue.size() == 1
        assert job_queue.is_empty() is False

    async def test_drain(self, job_queue):
        for _ in range(5):
            await job_queue.enqueue(_make_job())

        jobs = await job_queue.drain()
        assert len(jobs) == 5
        assert job_queue.is_empty() is True

    async def test_is_full(self):
        queue = JobQueue(max_size=2)
        await queue.enqueue(_make_job())
        await queue.enqueue(_make_job())
        assert queue.is_full() is True
