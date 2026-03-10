# Design Document: Public Camera Scraper

## Overview

The Public Camera Scraper is an autonomous system that discovers, validates, and manages publicly accessible camera feeds from the internet. The system operates without manual intervention, continuously expanding its collection through self-directed exploration of public sources.

The architecture follows a pipeline pattern with distinct stages: Discovery → Validation → Storage → API Access. A scheduler orchestrates periodic operations for both discovering new feeds and re-validating existing ones. The system is designed for resilience, handling failures gracefully while maintaining operational continuity.

Key design principles:
- **Autonomy**: The system operates independently once configured with initial seed sources
- **Resilience**: Individual component failures do not cascade; the system continues operating
- **Scalability**: Components can be scaled independently based on workload
- **Observability**: Comprehensive logging and health monitoring enable operational insight

## Architecture

### System Components

```mermaid
graph TB
    Scheduler[Scheduler] --> Scraper[Scraper]
    Scheduler --> Validator[Validator]
    Scraper --> JobQueue[Job Queue]
    JobQueue --> Validator
    Validator --> Repository[(Repository)]
    Repository --> API[API]
    Config[Configuration] --> Scraper
    Config --> Scheduler
```

### Component Responsibilities

**Scraper**
- Fetches content from configured source URLs
- Parses HTML/JSON to extract camera feed URLs and metadata
- Implements rate limiting per source
- Enqueues discovered feeds for validation
- Handles parsing errors and network failures gracefully

**Validator**
- Consumes validation jobs from the queue
- Attempts HTTP connections to camera feed URLs
- Verifies content type and accessibility
- Measures response time
- Returns validation results (valid/invalid, response time, error details)

**Repository**
- Persists camera feed metadata and validation history
- Manages unique identifiers for feeds
- Handles duplicate detection via URL hashing
- Tracks failure counts and active/inactive status
- Provides query interface for API layer

**Scheduler**
- Triggers periodic scraping operations
- Triggers periodic re-validation operations
- Prevents overlapping executions
- Logs operation metrics (start time, end time, feeds discovered/validated)

**API**
- Exposes REST endpoints for querying camera feeds
- Supports filtering by location, status, and identifier
- Provides pagination for large result sets
- Generates exports in JSON and CSV formats
- Returns system health metrics

**Job Queue**
- Decouples discovery from validation
- Enables asynchronous processing
- Supports retry logic for failed validations
- Provides backpressure management

### Data Flow

1. **Discovery Flow**: Scheduler → Scraper → Job Queue → Validator → Repository
2. **Re-validation Flow**: Scheduler → Repository (fetch feeds) → Job Queue → Validator → Repository (update)
3. **Query Flow**: API → Repository → API Response
4. **Health Check Flow**: API → Repository + Scheduler → Health Response

## Components and Interfaces

### Scraper Interface

```python
class Scraper:
    def scrape_sources(self, sources: List[SourceConfig]) -> ScrapeResult:
        """
        Scrapes configured sources for camera feed URLs.
        
        Args:
            sources: List of source configurations with URL, patterns, rate limits
            
        Returns:
            ScrapeResult containing discovered feeds and error summary
        """
        pass
    
    def extract_feeds(self, html_content: str, source_url: str) -> List[CameraFeed]:
        """
        Extracts camera feed URLs and metadata from HTML content.
        
        Args:
            html_content: Raw HTML from source page
            source_url: URL of the source page
            
        Returns:
            List of discovered camera feeds with metadata
        """
        pass
```

### Validator Interface

```python
class Validator:
    def validate_feed(self, feed_url: str, timeout: int = 10) -> ValidationResult:
        """
        Validates a camera feed URL for accessibility.
        
        Args:
            feed_url: URL of the camera feed to validate
            timeout: Connection timeout in seconds
            
        Returns:
            ValidationResult with status, response time, content type
        """
        pass
    
    def batch_validate(self, feed_urls: List[str]) -> List[ValidationResult]:
        """
        Validates multiple feeds concurrently.
        
        Args:
            feed_urls: List of camera feed URLs
            
        Returns:
            List of validation results in same order as input
        """
        pass
```

### Repository Interface

```python
class Repository:
    def store_feed(self, feed: CameraFeed, validation: ValidationResult) -> str:
        """
        Stores a camera feed with validation data.
        
        Args:
            feed: Camera feed metadata
            validation: Validation result
            
        Returns:
            Unique identifier for the stored feed
        """
        pass
    
    def get_feed(self, feed_id: str) -> Optional[CameraFeed]:
        """
        Retrieves a camera feed by identifier.
        
        Args:
            feed_id: Unique identifier
            
        Returns:
            Camera feed or None if not found
        """
        pass
    
    def query_feeds(self, filters: FeedFilters, pagination: Pagination) -> QueryResult:
        """
        Queries camera feeds with filters and pagination.
        
        Args:
            filters: Filter criteria (location, status, etc.)
            pagination: Page size and offset
            
        Returns:
            Query result with feeds and total count
        """
        pass
    
    def update_validation(self, feed_id: str, validation: ValidationResult) -> bool:
        """
        Updates validation status for an existing feed.
        
        Args:
            feed_id: Unique identifier
            validation: New validation result
            
        Returns:
            True if update succeeded
        """
        pass
    
    def increment_failure_count(self, feed_id: str) -> int:
        """
        Increments failure count and returns new count.
        
        Args:
            feed_id: Unique identifier
            
        Returns:
            New failure count
        """
        pass
    
    def mark_inactive(self, feed_id: str) -> bool:
        """
        Marks a feed as inactive.
        
        Args:
            feed_id: Unique identifier
            
        Returns:
            True if update succeeded
        """
        pass
    
    def reset_failure_count(self, feed_id: str) -> bool:
        """
        Resets failure count to zero.
        
        Args:
            feed_id: Unique identifier
            
        Returns:
            True if update succeeded
        """
        pass
```

### Scheduler Interface

```python
class Scheduler:
    def schedule_scraping(self, interval: timedelta, enabled: bool = True) -> None:
        """
        Schedules periodic scraping operations.
        
        Args:
            interval: Time between scraping operations
            enabled: Whether automatic scheduling is enabled
        """
        pass
    
    def schedule_revalidation(self, interval: timedelta) -> None:
        """
        Schedules periodic re-validation operations.
        
        Args:
            interval: Time between re-validation operations
        """
        pass
    
    def is_running(self, operation_type: str) -> bool:
        """
        Checks if an operation is currently running.
        
        Args:
            operation_type: 'scraping' or 'revalidation'
            
        Returns:
            True if operation is in progress
        """
        pass
```

### API Interface

```python
class API:
    def get_feeds(self, filters: Optional[FeedFilters] = None, 
                  pagination: Optional[Pagination] = None) -> Response:
        """
        GET /feeds - Retrieves camera feeds with optional filters.
        
        Query params:
            location: Filter by location
            status: Filter by active/inactive
            page: Page number
            page_size: Results per page
            
        Returns:
            JSON response with feeds array and pagination metadata
        """
        pass
    
    def get_feed_by_id(self, feed_id: str) -> Response:
        """
        GET /feeds/{feed_id} - Retrieves a specific camera feed.
        
        Returns:
            JSON response with feed details or 404
        """
        pass
    
    def export_feeds(self, format: str, filters: Optional[FeedFilters] = None) -> Response:
        """
        GET /feeds/export - Exports camera feeds in specified format.
        
        Query params:
            format: 'json' or 'csv'
            location: Optional location filter
            status: Optional status filter
            
        Returns:
            File download response
        """
        pass
    
    def get_health(self) -> Response:
        """
        GET /health - Returns system health status.
        
        Returns:
            JSON response with health metrics
        """
        pass
```

## Data Models

### CameraFeed

```python
@dataclass
class CameraFeed:
    id: str  # Unique identifier (UUID)
    url: str  # Camera feed URL
    location: Optional[str]  # Geographic location
    description: Optional[str]  # Camera description
    source_url: str  # URL where feed was discovered
    discovery_timestamp: datetime  # When feed was first discovered
    last_validation_timestamp: datetime  # Most recent validation
    response_time_ms: int  # Last measured response time
    failure_count: int  # Consecutive validation failures
    is_active: bool  # Whether feed is currently active
    content_type: str  # MIME type (e.g., 'image/jpeg', 'video/x-motion-jpeg')
```

### ValidationResult

```python
@dataclass
class ValidationResult:
    is_valid: bool  # Whether validation succeeded
    response_time_ms: int  # Response time in milliseconds
    status_code: Optional[int]  # HTTP status code
    content_type: Optional[str]  # Content-Type header value
    error_message: Optional[str]  # Error details if validation failed
    timestamp: datetime  # When validation was performed
```

### SourceConfig

```python
@dataclass
class SourceConfig:
    url: str  # Source website URL
    url_pattern: Optional[str]  # Regex pattern for extracting camera URLs
    rate_limit_requests: int  # Max requests per minute
    rate_limit_period: int  # Period in seconds
    enabled: bool  # Whether source is active
```

### ScrapeResult

```python
@dataclass
class ScrapeResult:
    feeds_discovered: int  # Number of feeds found
    sources_scraped: int  # Number of sources processed
    sources_failed: int  # Number of sources that failed
    errors: List[str]  # Error messages
    start_time: datetime
    end_time: datetime
```

### FeedFilters

```python
@dataclass
class FeedFilters:
    location: Optional[str] = None
    is_active: Optional[bool] = None
    min_response_time: Optional[int] = None
    max_response_time: Optional[int] = None
```

### Pagination

```python
@dataclass
class Pagination:
    page: int = 1
    page_size: int = 50
```

## Database Schema

```sql
CREATE TABLE camera_feeds (
    id VARCHAR(36) PRIMARY KEY,
    url VARCHAR(2048) UNIQUE NOT NULL,
    url_hash VARCHAR(64) UNIQUE NOT NULL,  -- For efficient duplicate detection
    location VARCHAR(255),
    description TEXT,
    source_url VARCHAR(2048) NOT NULL,
    discovery_timestamp TIMESTAMP NOT NULL,
    last_validation_timestamp TIMESTAMP NOT NULL,
    response_time_ms INTEGER NOT NULL,
    failure_count INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT TRUE,
    content_type VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_location ON camera_feeds(location);
CREATE INDEX idx_is_active ON camera_feeds(is_active);
CREATE INDEX idx_last_validation ON camera_feeds(last_validation_timestamp);
CREATE INDEX idx_url_hash ON camera_feeds(url_hash);

CREATE TABLE scraping_operations (
    id VARCHAR(36) PRIMARY KEY,
    operation_type VARCHAR(20) NOT NULL,  -- 'scraping' or 'revalidation'
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP,
    feeds_discovered INTEGER DEFAULT 0,
    feeds_validated INTEGER DEFAULT 0,
    sources_scraped INTEGER DEFAULT 0,
    sources_failed INTEGER DEFAULT 0,
    status VARCHAR(20) NOT NULL,  -- 'running', 'completed', 'failed'
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_operation_type ON scraping_operations(operation_type);
CREATE INDEX idx_start_time ON scraping_operations(start_time);
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Scraper processes all configured sources

*For any* set of source configurations, when the scraper is initiated, it SHALL attempt to fetch content from all enabled sources regardless of individual source failures.

**Validates: Requirements 1.1, 7.1**

### Property 2: URL extraction completeness

*For any* HTML content containing camera feed URLs, the scraper SHALL extract all URLs that match the configured pattern (or all camera-like URLs if no pattern is specified).

**Validates: Requirements 1.2, 8.2**

### Property 3: Metadata extraction preservation

*For any* HTML content containing camera metadata fields (location, description), the scraper SHALL extract and preserve all available metadata fields in the resulting CameraFeed object.

**Validates: Requirements 1.3**

### Property 4: Discovery-to-validation pipeline

*For any* camera feed URL discovered by the scraper, that URL SHALL be enqueued for validation before the scraping operation completes.

**Validates: Requirements 1.4**

### Property 5: Validation timeout enforcement

*For any* camera feed URL validation attempt, the validator SHALL complete (either successfully or with timeout error) within the configured timeout period plus a small margin for processing overhead.

**Validates: Requirements 2.1**

### Property 6: Content type validation

*For any* HTTP response received during validation, the validator SHALL check the Content-Type header against the list of supported formats and mark the feed as invalid if the content type is unsupported.

**Validates: Requirements 2.4**

### Property 7: Validation result completeness

*For any* validation operation (successful or failed), the returned ValidationResult SHALL include both validation status (valid/invalid) and response time measurement.

**Validates: Requirements 2.2, 2.3, 2.5**

### Property 8: Storage round-trip preservation

*For any* valid CameraFeed with validation data, storing it to the repository and then retrieving it by ID SHALL return a feed with all original fields intact (URL, metadata, timestamps, response time).

**Validates: Requirements 3.1, 3.4, 3.5**

### Property 9: Unique identifier assignment

*For any* set of camera feeds stored in the repository, all assigned identifiers SHALL be unique (no two feeds share the same ID).

**Validates: Requirements 3.2**

### Property 10: Duplicate URL handling

*For any* camera feed URL that already exists in the repository, attempting to store a feed with that URL again SHALL update the existing record rather than creating a new record, preserving the original discovery timestamp.

**Validates: Requirements 3.3, 3.5**

### Property 11: Scheduler prevents overlapping executions

*For any* scheduled operation type (scraping or revalidation), if an operation of that type is currently running, the scheduler SHALL skip the next scheduled trigger for that operation type.

**Validates: Requirements 4.5**

### Property 12: Operation logging completeness

*For any* scheduled operation (scraping or revalidation), the system SHALL log both start time and end time along with operation metrics (feeds discovered/validated, sources processed).

**Validates: Requirements 4.3, 4.4**

### Property 13: Batch revalidation coverage

*For any* set of stored camera feeds, when re-validation is initiated, the validator SHALL attempt to validate all feeds in the set.

**Validates: Requirements 5.2**

### Property 14: Failure count increment

*For any* camera feed that fails validation, the repository SHALL increment that feed's failure count by exactly 1.

**Validates: Requirements 5.3**

### Property 15: Threshold-based deactivation

*For any* camera feed whose failure count equals or exceeds the configured threshold, the repository SHALL mark that feed as inactive.

**Validates: Requirements 5.4**

### Property 16: Failure count reset on success

*For any* camera feed with a non-zero failure count that passes validation, the repository SHALL reset the failure count to zero.

**Validates: Requirements 5.5**

### Property 17: Active feed filtering

*For any* API query requesting active feeds, the response SHALL contain only feeds where is_active is true.

**Validates: Requirements 6.1**

### Property 18: Location filter accuracy

*For any* API query with a location filter, all returned feeds SHALL have a location field matching the filter value.

**Validates: Requirements 6.2**

### Property 19: ID-based retrieval accuracy

*For any* valid feed identifier, querying the API with that ID SHALL return the feed with that exact ID, or return a 404 if no such feed exists.

**Validates: Requirements 6.3**

### Property 20: API response completeness

*For any* camera feed returned by the API, the response SHALL include all required fields: URL, metadata, last_validation_timestamp, response_time_ms, and is_active status.

**Validates: Requirements 6.5**

### Property 21: Pagination correctness

*For any* paginated query with page size N and page number P, the API SHALL return exactly N results (or fewer if insufficient results exist) starting at offset (P-1) * N.

**Validates: Requirements 6.6**

### Property 22: Error resilience in scraping

*For any* set of source URLs where some sources fail (unreachable, parsing errors), the scraper SHALL continue processing all remaining sources and return results from successful sources.

**Validates: Requirements 7.1, 7.2**

### Property 23: Timeout handling in validation

*For any* validation attempt that times out, the validator SHALL mark the feed as invalid and include timeout information in the error message.

**Validates: Requirements 7.3**

### Property 24: Storage error propagation

*For any* repository operation that encounters a storage error, the repository SHALL return an error status (not success) and log the error details.

**Validates: Requirements 7.4**

### Property 25: Rate limiting compliance

*For any* source configuration with rate limiting parameters (N requests per M seconds), the scraper SHALL not exceed N requests to that source within any M-second window.

**Validates: Requirements 7.5, 8.3**

### Property 26: Configuration reload without restart

*For any* valid configuration file update, the scraper SHALL detect the change and reload the configuration within a reasonable time period (e.g., next scheduled check) without requiring process restart.

**Validates: Requirements 8.1, 8.4**

### Property 27: Configuration validation

*For any* configuration file containing invalid entries, the scraper SHALL log warnings for each invalid entry and continue operating with valid entries only.

**Validates: Requirements 8.5**

### Property 28: Export format support

*For any* export request specifying a supported format (JSON or CSV), the API SHALL generate an export in that format containing all requested feeds.

**Validates: Requirements 9.1, 9.2**

### Property 29: Export metadata completeness

*For any* feed included in an export, all stored metadata fields SHALL be present in the exported data.

**Validates: Requirements 9.3**

### Property 30: Filtered export accuracy

*For any* export request with filter criteria, the exported data SHALL contain only feeds matching all specified filter criteria.

**Validates: Requirements 9.5**

### Property 31: Health endpoint completeness

*For any* health endpoint query, the response SHALL include all required metrics: total active feed count, last successful scraping timestamp, and last successful validation timestamp.

**Validates: Requirements 10.1, 10.2, 10.3, 10.4**

## Error Handling

### Error Categories

**Network Errors**
- Connection timeouts: Log error, mark feed as invalid, continue processing
- DNS resolution failures: Log error, mark feed as invalid, continue processing
- Connection refused: Log error, mark feed as invalid, continue processing
- SSL/TLS errors: Log error, mark feed as invalid, continue processing

**Parsing Errors**
- Malformed HTML: Log error with URL, skip that source, continue with remaining sources
- Invalid URL formats: Log error, skip that URL, continue extracting other URLs
- Missing required fields: Log warning, store feed with partial metadata

**Storage Errors**
- Database connection failures: Log error, retry with exponential backoff (max 3 attempts)
- Constraint violations: Log error, return error status to caller
- Disk space exhaustion: Log critical error, pause operations, alert administrator

**Validation Errors**
- Unsupported content types: Mark feed as invalid, log content type received
- HTTP error status codes (4xx, 5xx): Mark feed as invalid, log status code
- Empty response body: Mark feed as invalid, log error

**Configuration Errors**
- Missing configuration file: Log error, use default configuration, continue operating
- Invalid JSON/YAML syntax: Log error, use last known good configuration
- Invalid parameter values: Log warning, use default values for invalid parameters

### Error Recovery Strategies

**Retry Logic**
- Network errors: Exponential backoff (1s, 2s, 4s, 8s, max 3 retries)
- Storage errors: Exponential backoff (100ms, 200ms, 400ms, max 3 retries)
- Validation timeouts: No retry (mark as failed, will retry on next revalidation cycle)

**Circuit Breaker Pattern**
- If a source fails 5 consecutive times, mark source as temporarily disabled
- Re-enable source after 1 hour cooldown period
- Log circuit breaker state changes

**Graceful Degradation**
- If repository is unavailable, queue validation results in memory (max 1000 items)
- If job queue is full, apply backpressure (slow down scraping)
- If API is overloaded, return 503 with Retry-After header

### Logging Strategy

**Log Levels**
- ERROR: Component failures, storage errors, critical issues requiring attention
- WARN: Parsing errors, invalid configurations, circuit breaker activations
- INFO: Operation start/end, feeds discovered/validated counts, configuration reloads
- DEBUG: Individual URL processing, validation attempts, detailed timing information

**Structured Logging Format**
```json
{
  "timestamp": "2024-01-15T10:30:45Z",
  "level": "ERROR",
  "component": "validator",
  "operation": "validate_feed",
  "feed_url": "http://example.com/camera",
  "error": "connection_timeout",
  "duration_ms": 10000,
  "context": {
    "retry_attempt": 1,
    "source": "example.com"
  }
}
```

## Testing Strategy

### Dual Testing Approach

The system requires both unit testing and property-based testing for comprehensive coverage:

**Unit Tests** focus on:
- Specific examples of URL extraction from known HTML structures
- Edge cases like empty responses, malformed HTML, missing metadata
- Error conditions like network timeouts, invalid content types
- Integration points between components (e.g., scraper → queue → validator)
- Configuration loading with various valid and invalid configurations

**Property-Based Tests** focus on:
- Universal properties that hold across all inputs (as defined in Correctness Properties section)
- Comprehensive input coverage through randomization
- Invariants that must be maintained (e.g., unique IDs, failure count accuracy)
- Round-trip properties (e.g., store then retrieve preserves data)

Both approaches are complementary and necessary. Unit tests catch concrete bugs in specific scenarios, while property tests verify general correctness across a wide input space.

### Property-Based Testing Configuration

**Framework Selection**: Use Hypothesis (Python), fast-check (JavaScript/TypeScript), or QuickCheck (Haskell) depending on implementation language.

**Test Configuration**:
- Minimum 100 iterations per property test (due to randomization)
- Seed-based reproducibility for failed test cases
- Shrinking enabled to find minimal failing examples

**Property Test Tagging**:
Each property-based test MUST include a comment tag referencing its design document property:

```python
# Feature: public-camera-scraper, Property 1: Scraper processes all configured sources
@given(st.lists(source_configs()))
def test_scraper_processes_all_sources(sources):
    result = scraper.scrape_sources(sources)
    assert result.sources_scraped == len([s for s in sources if s.enabled])
```

### Test Data Generators

**For Property-Based Tests**:
- `camera_feed()`: Generates random CameraFeed objects with valid URLs and metadata
- `source_config()`: Generates random SourceConfig objects with various rate limits
- `html_with_cameras()`: Generates HTML containing random camera URLs
- `validation_result()`: Generates random ValidationResult objects
- `feed_filters()`: Generates random filter combinations

**For Unit Tests**:
- Known camera aggregator HTML samples
- Edge cases: empty HTML, HTML with no URLs, HTML with malformed URLs
- Specific error responses: 404, 500, timeout, SSL errors
- Boundary conditions: exactly at rate limit, exactly at failure threshold

### Integration Testing

**Component Integration**:
- Test scraper → job queue → validator pipeline with real queue implementation
- Test validator → repository integration with real database
- Test API → repository integration with real queries

**End-to-End Testing**:
- Deploy full system with test configuration
- Trigger scraping operation
- Verify feeds are discovered, validated, and stored
- Query API to retrieve stored feeds
- Verify health endpoint returns accurate metrics

### Performance Testing

**Load Testing**:
- Scrape 100 sources concurrently
- Validate 10,000 feeds concurrently
- Query API with 1000 concurrent requests
- Verify response times meet requirements (API < 2s, health < 1s, export < 10s)

**Stress Testing**:
- Test with 100,000+ stored feeds
- Test export with maximum feed count (10,000)
- Test with slow/unresponsive source websites
- Verify graceful degradation under load

### Test Coverage Goals

- Line coverage: > 80%
- Branch coverage: > 75%
- All correctness properties: 100% (each property has at least one property-based test)
- All error paths: 100% (each error condition has at least one unit test)

