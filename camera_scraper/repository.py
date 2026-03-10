"""SQLite-based repository for camera feed storage and retrieval."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import aiosqlite

from camera_scraper.logging_config import get_logger
from camera_scraper.models import (
    CameraFeed,
    FeedFilters,
    Pagination,
    QueryResult,
    ValidationResult,
)

logger = get_logger("repository")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS camera_feeds (
    id VARCHAR(36) PRIMARY KEY,
    url VARCHAR(2048) UNIQUE NOT NULL,
    url_hash VARCHAR(64) UNIQUE NOT NULL,
    location VARCHAR(255),
    description TEXT,
    source_url VARCHAR(2048) NOT NULL,
    discovery_timestamp TIMESTAMP NOT NULL,
    last_validation_timestamp TIMESTAMP NOT NULL,
    response_time_ms INTEGER NOT NULL,
    failure_count INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT 1,
    content_type VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_location ON camera_feeds(location);
CREATE INDEX IF NOT EXISTS idx_is_active ON camera_feeds(is_active);
CREATE INDEX IF NOT EXISTS idx_last_validation ON camera_feeds(last_validation_timestamp);
CREATE INDEX IF NOT EXISTS idx_url_hash ON camera_feeds(url_hash);

CREATE TABLE IF NOT EXISTS scraping_operations (
    id VARCHAR(36) PRIMARY KEY,
    operation_type VARCHAR(20) NOT NULL,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP,
    feeds_discovered INTEGER DEFAULT 0,
    feeds_validated INTEGER DEFAULT 0,
    sources_scraped INTEGER DEFAULT 0,
    sources_failed INTEGER DEFAULT 0,
    status VARCHAR(20) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_operation_type ON scraping_operations(operation_type);
CREATE INDEX IF NOT EXISTS idx_start_time ON scraping_operations(start_time);
"""


def _url_hash(url: str) -> str:
    """Generate a SHA-256 hash of a URL for duplicate detection."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def _row_to_feed(row: aiosqlite.Row) -> CameraFeed:
    """Convert a database row to a CameraFeed object."""
    return CameraFeed(
        id=row[0],
        url=row[1],
        location=row[3],
        description=row[4],
        source_url=row[5],
        discovery_timestamp=datetime.fromisoformat(row[6]),
        last_validation_timestamp=datetime.fromisoformat(row[7]),
        response_time_ms=row[8],
        failure_count=row[9],
        is_active=bool(row[10]),
        content_type=row[11] or "",
    )


class Repository:
    """Async SQLite repository for camera feed data.

    Handles storage, retrieval, duplicate detection, and validation tracking.
    """

    def __init__(self, db_path: str = "data/camera_feeds.db"):
        self._db_path = db_path
        self._db: Optional[aiosqlite.Connection] = None

    async def initialize(self) -> None:
        """Initialize the database connection and create schema."""
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self._db_path)
        await self._db.executescript(SCHEMA_SQL)
        await self._db.commit()
        logger.info(f"Repository initialized at {self._db_path}")

    async def close(self) -> None:
        """Close the database connection."""
        if self._db:
            await self._db.close()
            self._db = None

    async def store_feed(self, feed: CameraFeed, validation: ValidationResult) -> str:
        """Store a camera feed with validation data.

        If the URL already exists, updates the existing record instead.

        Args:
            feed: Camera feed metadata.
            validation: Validation result.

        Returns:
            Unique identifier for the stored feed.
        """
        assert self._db is not None, "Repository not initialized"

        url_hash = _url_hash(feed.url)

        try:
            # Check for existing feed by URL hash
            cursor = await self._db.execute(
                "SELECT id, discovery_timestamp FROM camera_feeds WHERE url_hash = ?",
                (url_hash,),
            )
            existing = await cursor.fetchone()

            if existing:
                # Update existing record, preserving original discovery timestamp
                feed_id = existing[0]
                await self._db.execute(
                    """UPDATE camera_feeds SET
                        location = ?, description = ?, source_url = ?,
                        last_validation_timestamp = ?, response_time_ms = ?,
                        content_type = ?, is_active = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?""",
                    (
                        feed.location,
                        feed.description,
                        feed.source_url,
                        validation.timestamp.isoformat(),
                        validation.response_time_ms,
                        validation.content_type or feed.content_type,
                        validation.is_valid,
                        feed_id,
                    ),
                )
                await self._db.commit()
                logger.info(f"Updated existing feed {feed_id}")
                return feed_id
            else:
                # Insert new record
                feed_id = feed.id or str(uuid.uuid4())
                now = datetime.now(timezone.utc)
                await self._db.execute(
                    """INSERT INTO camera_feeds
                        (id, url, url_hash, location, description, source_url,
                         discovery_timestamp, last_validation_timestamp,
                         response_time_ms, failure_count, is_active, content_type)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        feed_id,
                        feed.url,
                        url_hash,
                        feed.location,
                        feed.description,
                        feed.source_url,
                        (feed.discovery_timestamp or now).isoformat(),
                        validation.timestamp.isoformat(),
                        validation.response_time_ms,
                        0,
                        validation.is_valid,
                        validation.content_type or feed.content_type,
                    ),
                )
                await self._db.commit()
                logger.info(f"Stored new feed {feed_id}")
                return feed_id

        except Exception as e:
            logger.error(f"Storage error: {e}", exc_info=True)
            raise

    async def get_feed(self, feed_id: str) -> Optional[CameraFeed]:
        """Retrieve a camera feed by identifier.

        Args:
            feed_id: Unique identifier.

        Returns:
            Camera feed or None if not found.
        """
        assert self._db is not None, "Repository not initialized"

        cursor = await self._db.execute(
            "SELECT * FROM camera_feeds WHERE id = ?", (feed_id,)
        )
        row = await cursor.fetchone()

        if row:
            return _row_to_feed(row)
        return None

    async def query_feeds(
        self, filters: FeedFilters, pagination: Pagination
    ) -> QueryResult:
        """Query camera feeds with filters and pagination.

        Args:
            filters: Filter criteria.
            pagination: Page size and offset.

        Returns:
            Query result with feeds and total count.
        """
        assert self._db is not None, "Repository not initialized"

        where_clauses = []
        params: list = []

        if filters.location is not None:
            where_clauses.append("location LIKE ?")
            params.append(f"%{filters.location}%")

        if filters.is_active is not None:
            where_clauses.append("is_active = ?")
            params.append(1 if filters.is_active else 0)

        if filters.min_response_time is not None:
            where_clauses.append("response_time_ms >= ?")
            params.append(filters.min_response_time)

        if filters.max_response_time is not None:
            where_clauses.append("response_time_ms <= ?")
            params.append(filters.max_response_time)

        where_sql = ""
        if where_clauses:
            where_sql = "WHERE " + " AND ".join(where_clauses)

        # Get total count
        count_cursor = await self._db.execute(
            f"SELECT COUNT(*) FROM camera_feeds {where_sql}", params
        )
        count_row = await count_cursor.fetchone()
        total_count = count_row[0] if count_row else 0

        # Get paginated results
        offset = (pagination.page - 1) * pagination.page_size
        cursor = await self._db.execute(
            f"SELECT * FROM camera_feeds {where_sql} ORDER BY discovery_timestamp DESC LIMIT ? OFFSET ?",
            params + [pagination.page_size, offset],
        )
        rows = await cursor.fetchall()
        feeds = [_row_to_feed(row) for row in rows]

        return QueryResult(
            feeds=feeds,
            total_count=total_count,
            page=pagination.page,
            page_size=pagination.page_size,
        )

    async def get_all_active_feeds(self) -> list[CameraFeed]:
        """Retrieve all active camera feeds.

        Returns:
            List of active camera feeds.
        """
        assert self._db is not None, "Repository not initialized"

        cursor = await self._db.execute(
            "SELECT * FROM camera_feeds WHERE is_active = 1"
        )
        rows = await cursor.fetchall()
        return [_row_to_feed(row) for row in rows]

    async def get_all_feeds(self) -> list[CameraFeed]:
        """Retrieve all camera feeds regardless of status.

        Returns:
            List of all camera feeds.
        """
        assert self._db is not None, "Repository not initialized"

        cursor = await self._db.execute("SELECT * FROM camera_feeds")
        rows = await cursor.fetchall()
        return [_row_to_feed(row) for row in rows]

    async def update_validation(
        self, feed_id: str, validation: ValidationResult
    ) -> bool:
        """Update validation status for an existing feed.

        Args:
            feed_id: Unique identifier.
            validation: New validation result.

        Returns:
            True if update succeeded.
        """
        assert self._db is not None, "Repository not initialized"

        try:
            cursor = await self._db.execute(
                """UPDATE camera_feeds SET
                    last_validation_timestamp = ?,
                    response_time_ms = ?,
                    content_type = COALESCE(?, content_type),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?""",
                (
                    validation.timestamp.isoformat(),
                    validation.response_time_ms,
                    validation.content_type,
                    feed_id,
                ),
            )
            await self._db.commit()
            return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Update validation error: {e}", exc_info=True)
            raise

    async def increment_failure_count(self, feed_id: str) -> int:
        """Increment failure count and return new count.

        Args:
            feed_id: Unique identifier.

        Returns:
            New failure count.
        """
        assert self._db is not None, "Repository not initialized"

        try:
            await self._db.execute(
                """UPDATE camera_feeds SET
                    failure_count = failure_count + 1,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?""",
                (feed_id,),
            )
            await self._db.commit()

            cursor = await self._db.execute(
                "SELECT failure_count FROM camera_feeds WHERE id = ?", (feed_id,)
            )
            row = await cursor.fetchone()
            return row[0] if row else 0
        except Exception as e:
            logger.error(f"Increment failure count error: {e}", exc_info=True)
            raise

    async def mark_inactive(self, feed_id: str) -> bool:
        """Mark a feed as inactive.

        Args:
            feed_id: Unique identifier.

        Returns:
            True if update succeeded.
        """
        assert self._db is not None, "Repository not initialized"

        try:
            cursor = await self._db.execute(
                """UPDATE camera_feeds SET
                    is_active = 0, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?""",
                (feed_id,),
            )
            await self._db.commit()
            return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Mark inactive error: {e}", exc_info=True)
            raise

    async def reset_failure_count(self, feed_id: str) -> bool:
        """Reset failure count to zero.

        Args:
            feed_id: Unique identifier.

        Returns:
            True if update succeeded.
        """
        assert self._db is not None, "Repository not initialized"

        try:
            cursor = await self._db.execute(
                """UPDATE camera_feeds SET
                    failure_count = 0, is_active = 1,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?""",
                (feed_id,),
            )
            await self._db.commit()
            return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Reset failure count error: {e}", exc_info=True)
            raise

    async def record_operation(
        self,
        operation_type: str,
        start_time: datetime,
        end_time: Optional[datetime] = None,
        feeds_discovered: int = 0,
        feeds_validated: int = 0,
        sources_scraped: int = 0,
        sources_failed: int = 0,
        status: str = "running",
    ) -> str:
        """Record a scraping or revalidation operation.

        Args:
            operation_type: 'scraping' or 'revalidation'.
            start_time: When the operation started.
            end_time: When the operation ended (None if still running).
            feeds_discovered: Number of feeds found.
            feeds_validated: Number of feeds validated.
            sources_scraped: Number of sources processed.
            sources_failed: Number of sources that failed.
            status: Operation status ('running', 'completed', 'failed').

        Returns:
            Operation ID.
        """
        assert self._db is not None, "Repository not initialized"

        op_id = str(uuid.uuid4())
        await self._db.execute(
            """INSERT INTO scraping_operations
                (id, operation_type, start_time, end_time,
                 feeds_discovered, feeds_validated,
                 sources_scraped, sources_failed, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                op_id,
                operation_type,
                start_time.isoformat(),
                end_time.isoformat() if end_time else None,
                feeds_discovered,
                feeds_validated,
                sources_scraped,
                sources_failed,
                status,
            ),
        )
        await self._db.commit()
        return op_id

    async def update_operation(
        self,
        op_id: str,
        end_time: datetime,
        feeds_discovered: int = 0,
        feeds_validated: int = 0,
        sources_scraped: int = 0,
        sources_failed: int = 0,
        status: str = "completed",
    ) -> None:
        """Update a previously recorded operation."""
        assert self._db is not None, "Repository not initialized"

        await self._db.execute(
            """UPDATE scraping_operations SET
                end_time = ?, feeds_discovered = ?, feeds_validated = ?,
                sources_scraped = ?, sources_failed = ?, status = ?
            WHERE id = ?""",
            (
                end_time.isoformat(),
                feeds_discovered,
                feeds_validated,
                sources_scraped,
                sources_failed,
                status,
                op_id,
            ),
        )
        await self._db.commit()

    async def get_last_successful_operation(
        self, operation_type: str
    ) -> Optional[dict]:
        """Get the most recent successful operation of a given type.

        Args:
            operation_type: 'scraping' or 'revalidation'.

        Returns:
            Dict with operation details or None.
        """
        assert self._db is not None, "Repository not initialized"

        cursor = await self._db.execute(
            """SELECT id, start_time, end_time, feeds_discovered, feeds_validated,
                      sources_scraped, sources_failed
            FROM scraping_operations
            WHERE operation_type = ? AND status = 'completed'
            ORDER BY end_time DESC LIMIT 1""",
            (operation_type,),
        )
        row = await cursor.fetchone()
        if row:
            return {
                "id": row[0],
                "start_time": row[1],
                "end_time": row[2],
                "feeds_discovered": row[3],
                "feeds_validated": row[4],
                "sources_scraped": row[5],
                "sources_failed": row[6],
            }
        return None

    async def get_active_feed_count(self) -> int:
        """Get the total number of active camera feeds."""
        assert self._db is not None, "Repository not initialized"

        cursor = await self._db.execute(
            "SELECT COUNT(*) FROM camera_feeds WHERE is_active = 1"
        )
        row = await cursor.fetchone()
        return row[0] if row else 0
