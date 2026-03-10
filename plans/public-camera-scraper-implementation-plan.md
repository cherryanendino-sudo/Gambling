# Public Camera Scraper - Implementation Plan

## Overview

Build a fully autonomous system that discovers, validates, and manages publicly available camera feeds. The system follows a pipeline architecture: Discovery -> Validation -> Storage -> API Access, with a scheduler orchestrating periodic operations.

## Technology Stack

- **Language**: Python 3.11+
- **Web Framework**: FastAPI (async, high performance, OpenAPI docs)
- **Database**: SQLite via aiosqlite (lightweight, zero-config, suitable for the scope)
- **HTTP Client**: httpx (async HTTP with timeout control)
- **HTML Parsing**: BeautifulSoup4 (robust HTML parsing)
- **Job Queue**: asyncio.Queue (in-process, sufficient for single-instance deployment)
- **Scheduler**: APScheduler (mature, supports cron and interval triggers)
- **Testing**: pytest + hypothesis (unit + property-based testing)
- **Config**: YAML via PyYAML (human-readable configuration)

## Project Structure

```
camera_scraper/
├── __init__.py
├── models.py          # Data models (CameraFeed, ValidationResult, etc.)
├── config.py          # Configuration management with hot-reload
├── repository.py      # SQLite repository with async operations
├── validator.py       # Feed URL validation with timeout/content-type checks
├── scraper.py         # Source scraping and URL extraction
├── job_queue.py       # Async job queue with backpressure
├── scheduler.py       # Periodic scraping and revalidation
├── api.py             # FastAPI REST endpoints
├── logging_config.py  # Structured logging setup
├── main.py            # Application entry point
tests/
├── __init__.py
├── conftest.py        # Shared fixtures
├── test_models.py     # Model validation tests
├── test_repository.py # Repository unit + property tests
├── test_validator.py  # Validator unit tests
├── test_scraper.py    # Scraper unit + property tests
├── test_api.py        # API endpoint tests
├── test_scheduler.py  # Scheduler tests
├── test_job_queue.py  # Queue tests
├── test_properties.py # Cross-component property-based tests
config/
├── sources.yaml       # Default source configuration
├── app.yaml           # Application configuration
pyproject.toml         # Project metadata and dependencies
README.md              # Documentation
```

## Implementation Phases

### Phase 1: Foundation (Models + Config + Repository)
1. `pyproject.toml` - Dependencies and project metadata
2. `camera_scraper/models.py` - All data classes from design doc
3. `camera_scraper/config.py` - YAML config loading with validation and hot-reload
4. `camera_scraper/logging_config.py` - Structured JSON logging
5. `camera_scraper/repository.py` - SQLite async repository with all CRUD operations
6. `config/sources.yaml` + `config/app.yaml` - Default configurations

### Phase 2: Core Pipeline (Validator + Scraper + Queue)
7. `camera_scraper/validator.py` - HTTP validation with timeout, content-type checks
8. `camera_scraper/scraper.py` - HTML parsing, URL extraction, rate limiting
9. `camera_scraper/job_queue.py` - Async queue with backpressure management

### Phase 3: Orchestration + API
10. `camera_scraper/scheduler.py` - APScheduler-based periodic operations
11. `camera_scraper/api.py` - FastAPI endpoints (feeds, export, health)
12. `camera_scraper/main.py` - Application bootstrap and lifecycle

### Phase 4: Testing
13. Unit tests for all components
14. Property-based tests for all 31 correctness properties
15. Integration test fixtures

### Phase 5: Documentation + PR
16. `README.md` - Setup, usage, API docs
17. Create PR with comprehensive description

## Key Design Decisions

1. **SQLite over PostgreSQL**: Simpler deployment, no external dependencies. The design supports swapping to PostgreSQL later via the repository abstraction.
2. **asyncio.Queue over Redis/RabbitMQ**: Keeps the system self-contained. The queue interface is abstract enough to swap implementations.
3. **FastAPI over Flask**: Native async support, automatic OpenAPI documentation, Pydantic integration.
4. **Hypothesis for property testing**: Best-in-class Python property testing framework, integrates with pytest.
5. **YAML config over JSON**: More human-readable, supports comments for documentation.

## Requirements Traceability

| Requirement | Component | Implementation |
|-------------|-----------|----------------|
| R1: Discover feeds | Scraper | `scraper.py` - `scrape_sources()`, `extract_feeds()` |
| R2: Validate feeds | Validator | `validator.py` - `validate_feed()`, `batch_validate()` |
| R3: Store feed data | Repository | `repository.py` - `store_feed()`, duplicate detection |
| R4: Schedule scraping | Scheduler | `scheduler.py` - `schedule_scraping()` |
| R5: Re-validate feeds | Scheduler + Validator | `scheduler.py` - `schedule_revalidation()` |
| R6: API access | API | `api.py` - GET /feeds, /feeds/{id} |
| R7: Error handling | All components | Try/except, logging, circuit breaker |
| R8: Configure sources | Config | `config.py` - YAML loading, hot-reload |
| R9: Export data | API | `api.py` - GET /feeds/export |
| R10: Health monitoring | API | `api.py` - GET /health |
