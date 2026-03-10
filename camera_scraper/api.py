"""FastAPI REST endpoints for querying camera feeds, exporting data, and health checks."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Optional

import asyncio

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Response
from fastapi.responses import JSONResponse, StreamingResponse

from camera_scraper.logging_config import get_logger
from camera_scraper.models import FeedFilters, Pagination
from camera_scraper.repository import Repository

logger = get_logger("api")


def _feed_to_dict(feed) -> dict:
    """Convert a CameraFeed to a JSON-serializable dictionary."""
    return {
        "id": feed.id,
        "url": feed.url,
        "location": feed.location,
        "description": feed.description,
        "source_url": feed.source_url,
        "discovery_timestamp": feed.discovery_timestamp.isoformat(),
        "last_validation_timestamp": feed.last_validation_timestamp.isoformat(),
        "response_time_ms": feed.response_time_ms,
        "failure_count": feed.failure_count,
        "is_active": feed.is_active,
        "content_type": feed.content_type,
    }


def create_api(repository: Repository, config=None, scheduler=None) -> FastAPI:
    """Create and configure the FastAPI application.

    Args:
        repository: Repository instance for data access.
        config: Optional application config for API settings.

    Returns:
        Configured FastAPI application.
    """
    app = FastAPI(
        title="Public Camera Scraper API",
        description="API for querying and exporting discovered public camera feeds",
        version="0.1.0",
    )

    default_page_size = 50
    max_page_size = 200
    export_max_feeds = 10000

    if config:
        default_page_size = config.api.default_page_size
        max_page_size = config.api.max_page_size
        export_max_feeds = config.api.export_max_feeds

    @app.get("/feeds")
    async def get_feeds(
        location: Optional[str] = Query(None, description="Filter by location"),
        status: Optional[str] = Query(
            None, description="Filter by status: 'active' or 'inactive'"
        ),
        page: int = Query(1, ge=1, description="Page number"),
        page_size: int = Query(
            default_page_size, ge=1, le=max_page_size, description="Results per page"
        ),
    ):
        """Retrieve camera feeds with optional filters and pagination.

        Returns a paginated list of camera feeds matching the specified filters.
        """
        filters = FeedFilters()

        if location:
            filters.location = location

        if status:
            if status.lower() == "active":
                filters.is_active = True
            elif status.lower() == "inactive":
                filters.is_active = False
            else:
                raise HTTPException(
                    status_code=400,
                    detail="Status must be 'active' or 'inactive'",
                )

        pagination = Pagination(page=page, page_size=page_size)
        result = await repository.query_feeds(filters, pagination)

        return {
            "feeds": [_feed_to_dict(f) for f in result.feeds],
            "total_count": result.total_count,
            "page": result.page,
            "page_size": result.page_size,
            "total_pages": (
                (result.total_count + result.page_size - 1) // result.page_size
                if result.page_size > 0
                else 0
            ),
        }

    @app.get("/feeds/export")
    async def export_feeds(
        format: str = Query("json", description="Export format: 'json' or 'csv'"),
        location: Optional[str] = Query(None, description="Filter by location"),
        status: Optional[str] = Query(None, description="Filter by status"),
    ):
        """Export camera feeds in JSON or CSV format.

        Supports filtering by location and status. Limited to configured max feeds.
        """
        filters = FeedFilters()
        if location:
            filters.location = location
        if status:
            if status.lower() == "active":
                filters.is_active = True
            elif status.lower() == "inactive":
                filters.is_active = False

        pagination = Pagination(page=1, page_size=export_max_feeds)
        result = await repository.query_feeds(filters, pagination)
        feeds_data = [_feed_to_dict(f) for f in result.feeds]

        if format.lower() == "csv":
            return _generate_csv_response(feeds_data)
        elif format.lower() == "json":
            return JSONResponse(
                content={"feeds": feeds_data, "total_count": result.total_count},
                headers={
                    "Content-Disposition": "attachment; filename=camera_feeds.json"
                },
            )
        else:
            raise HTTPException(
                status_code=400,
                detail="Format must be 'json' or 'csv'",
            )

    @app.get("/feeds/{feed_id}")
    async def get_feed_by_id(feed_id: str):
        """Retrieve a specific camera feed by identifier.

        Returns 404 if the feed is not found.
        """
        feed = await repository.get_feed(feed_id)
        if not feed:
            raise HTTPException(status_code=404, detail="Feed not found")
        return _feed_to_dict(feed)

    @app.post("/discover")
    async def trigger_discovery(background_tasks: BackgroundTasks):
        """Trigger an autonomous internet-wide discovery scan.

        Searches the internet for public camera feeds using search engines,
        known camera directories, and link following. Runs in the background.
        """
        if scheduler is None:
            raise HTTPException(
                status_code=503,
                detail="Scheduler not available",
            )

        if scheduler.is_running("discovery"):
            return {
                "status": "already_running",
                "message": "A discovery operation is already in progress",
            }

        background_tasks.add_task(scheduler.run_discovery)
        return {
            "status": "started",
            "message": "Discovery scan started in background. Check /health for progress.",
        }

    @app.get("/health")
    async def get_health():
        """Return system health status.

        Reports active feed count and timestamps of last successful operations.
        """
        active_count = await repository.get_active_feed_count()
        last_scrape = await repository.get_last_successful_operation("scraping")
        last_reval = await repository.get_last_successful_operation("revalidation")
        last_discovery = await repository.get_last_successful_operation("discovery")

        return {
            "status": "healthy",
            "active_feed_count": active_count,
            "last_scraping_operation": last_scrape,
            "last_revalidation_operation": last_reval,
            "last_discovery_operation": last_discovery,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    return app


def _generate_csv_response(feeds_data: list[dict]) -> StreamingResponse:
    """Generate a CSV streaming response from feed data."""
    if not feeds_data:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "id",
                "url",
                "location",
                "description",
                "source_url",
                "discovery_timestamp",
                "last_validation_timestamp",
                "response_time_ms",
                "failure_count",
                "is_active",
                "content_type",
            ]
        )
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=camera_feeds.csv"},
        )

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=feeds_data[0].keys())
    writer.writeheader()
    writer.writerows(feeds_data)
    output.seek(0)

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=camera_feeds.csv"},
    )
