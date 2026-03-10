# Public Camera Scraper

An autonomous system that discovers, validates, and manages publicly accessible camera feeds from the internet. The system operates without manual intervention, continuously expanding its collection through self-directed exploration of public sources.

## Architecture

The system follows a pipeline pattern with distinct stages:

```
Discovery -> Validation -> Storage -> API Access
```

### Components

- **Scraper** - Fetches and parses source websites to extract camera feed URLs and metadata
- **Validator** - Verifies camera feed accessibility, checks content types, measures response times
- **Repository** - SQLite-based storage for feed metadata, validation history, and operation logs
- **Scheduler** - Orchestrates periodic scraping and revalidation operations
- **Job Queue** - Async queue decoupling discovery from validation with backpressure support
- **API** - FastAPI REST endpoints for querying feeds, exporting data, and health monitoring
- **Config Manager** - YAML-based configuration with hot-reload support

## Quick Start

### Prerequisites

- Python 3.11+

### Installation

```bash
pip install -e ".[dev]"
```

### Running

```bash
uvicorn camera_scraper.main:app --host 0.0.0.0 --port 8000
```

### Running Tests

```bash
pytest
```

With coverage:

```bash
pytest --cov=camera_scraper --cov-report=term-missing
```

## Configuration

### Application Config (`config/app.yaml`)

Controls database path, scheduler intervals, validator settings, API parameters, and logging.

### Sources Config (`config/sources.yaml`)

Defines which websites to scrape for camera feeds, with per-source URL patterns and rate limits. Configuration changes are detected and reloaded automatically without restart.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/feeds` | List feeds with optional filters and pagination |
| GET | `/feeds/{id}` | Get a specific feed by ID |
| GET | `/feeds/export` | Export feeds in JSON or CSV format |
| GET | `/health` | System health status and metrics |

### Query Parameters

**GET /feeds**
- `location` - Filter by location (partial match)
- `status` - Filter by `active` or `inactive`
- `page` - Page number (default: 1)
- `page_size` - Results per page (default: 50, max: 200)

**GET /feeds/export**
- `format` - `json` or `csv`
- `location` - Optional location filter
- `status` - Optional status filter

## Project Structure

```
camera_scraper/
    __init__.py          # Package init
    models.py            # Data models (CameraFeed, ValidationResult, etc.)
    config.py            # Configuration management with hot-reload
    logging_config.py    # Structured JSON logging
    repository.py        # SQLite async repository
    validator.py         # Feed URL validation
    scraper.py           # Source scraping and URL extraction
    job_queue.py         # Async job queue
    scheduler.py         # Periodic operation scheduling
    api.py               # FastAPI REST endpoints
    main.py              # Application entry point
tests/
    conftest.py          # Shared fixtures
    test_models.py       # Model tests
    test_repository.py   # Repository unit tests
    test_scraper.py      # Scraper unit tests
    test_validator.py    # Validator tests
    test_api.py          # API endpoint tests
    test_job_queue.py    # Queue tests
    test_scheduler.py    # Scheduler tests
    test_config.py       # Configuration tests
    test_properties.py   # Property-based tests (Hypothesis)
config/
    app.yaml             # Application configuration
    sources.yaml         # Scraping source definitions
```
