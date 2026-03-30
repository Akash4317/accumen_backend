# Customer Data Pipeline

A 3-service Docker data pipeline: Flask mock server → **dlt-powered** FastAPI ingestion → PostgreSQL.

## Architecture

```
Flask API (port 8080)
    └── serves 25 customers from JSON
            │
            ▼
FastAPI Pipeline (port 8000)
    └── POST /api/ingest
        → dlt @resource  (auto-paginates Flask)
        → dlt pipeline   (merge/upsert into PostgreSQL)
            │
            ▼
PostgreSQL (port 5432)
    └── customer_db.customers   ← dlt managed, upserted on each run
        _dlt_loads              ← dlt load history / lineage
        _dlt_pipeline_state     ← dlt run state
```

## How dlt is used

The `dlt` (data load tool) library powers the entire ingestion pipeline inside `pipeline-service/services/ingestion.py`:

| dlt concept | What it does here |
|---|---|
| `@dlt.resource` | Declares `customers_resource` — a generator that auto-paginates the Flask API |
| `@dlt.source` | Groups resources under `mock_server_source` |
| `write_disposition="merge"` | Upserts records — updates existing rows, inserts new ones |
| `primary_key="customer_id"` | Tells dlt which field identifies a unique record |
| `dlt.pipeline(destination=postgres(...))` | Manages the connection, schema evolution, and load jobs |
| `_dlt_loads` table | Stores load metadata / lineage — queryable via `/api/pipeline/status` |

## Prerequisites

- Docker Desktop (running)
- Docker Compose v2+

## Quick Start

```bash
cd project-root
docker-compose up -d --build

curl -X POST http://localhost:8000/api/ingest
```

## Testing

```bash
curl http://localhost:8080/api/health
curl http://localhost:8000/api/health

curl "http://localhost:8080/api/customers?page=1&limit=5"

curl http://localhost:8080/api/customers/CUST-001

curl -X POST http://localhost:8000/api/ingest

curl http://localhost:8000/api/pipeline/status

curl "http://localhost:8000/api/customers?page=1&limit=5"

curl http://localhost:8000/api/customers/CUST-001

open http://localhost:8000/docs
```

## API Reference

### Flask Mock Server – `http://localhost:8080`

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Health check |
| GET | `/api/customers?page=1&limit=10` | Paginated customer list |
| GET | `/api/customers/{id}` | Single customer (404 if missing) |

### FastAPI Pipeline – `http://localhost:8000`

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Health check |
| POST | `/api/ingest` | Run dlt pipeline → fetch all from Flask → upsert to PostgreSQL |
| GET | `/api/pipeline/status` | dlt load history + row count |
| GET | `/api/customers?page=1&limit=10` | Paginated customers from DB |
| GET | `/api/customers/{id}` | Single customer from DB |
| GET | `/docs` | Swagger UI |

**Ingest response:**
```json
{
  "status": "success",
  "records_processed": 25
}
```

**Pipeline status response:**
```json
{
  "total_customers_in_db": 25,
  "recent_dlt_loads": [
    {
      "load_id": "1712345678.123456",
      "status": "loaded",
      "inserted_at": "2024-04-05 12:34:38.123456"
    }
  ],
  "mock_server_url": "http://mock-server:8080"
}
```

## Project Structure

```
project-root/
├── docker-compose.yml
├── README.md
├── mock-server/
│   ├── app.py                    # Flask application
│   ├── data/customers.json       # 25 customer records
│   ├── Dockerfile
│   └── requirements.txt
└── pipeline-service/
    ├── main.py                   # FastAPI routes
    ├── database.py               # SQLAlchemy engine & session
    ├── models/customer.py        # ORM model for customers table
    ├── services/ingestion.py     # dlt resource, source & pipeline
    ├── Dockerfile
    └── requirements.txt          # includes dlt[postgres]
```

## Teardown

```bash
docker-compose down -v   
```

## Architecture

```
Flask API (port 8080)
    └── serves 25 customers from JSON
            │
            ▼
FastAPI Pipeline (port 8000)
    └── POST /api/ingest → fetches & upserts into DB
            │
            ▼
PostgreSQL (port 5432)
    └── customer_db.customers table
```

## Prerequisites

- Docker Desktop (running)
- Docker Compose v2+

## Quick Start

```bash
# 1. Clone / enter project root
cd root

# 2. Start all services
docker compose up -d --build
```

## Testing

```bash
# Health checks
curl http://localhost:8080/api/health
curl http://localhost:8000/api/health

# Flask – paginated customer list
curl "http://localhost:8080/api/customers?page=1&limit=5"

# Flask – single customer
curl http://localhost:8080/api/customers/CUST-001

# Ingest Flask data into PostgreSQL
curl -X POST http://localhost:8000/api/ingest

# FastAPI – paginated customers from DB
curl "http://localhost:8000/api/customers?page=1&limit=5"

# FastAPI – single customer from DB
curl http://localhost:8000/api/customers/CUST-001
```

## API Reference

### Flask Mock Server – `http://localhost:8080`

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Health check |
| GET | `/api/customers?page=1&limit=10` | Paginated customer list |
| GET | `/api/customers/{id}` | Single customer (404 if missing) |

**Response format:**
```json
{
  "data": [...],
  "total": 25,
  "page": 1,
  "limit": 10,
  "total_pages": 3
}
```

### FastAPI Pipeline – `http://localhost:8000`

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Health check |
| POST | `/api/ingest` | Fetch all from Flask → upsert to PostgreSQL |
| GET | `/api/customers?page=1&limit=10` | Paginated customers from DB |
| GET | `/api/customers/{id}` | Single customer from DB |
| GET | `/docs` | Interactive Swagger UI |

**Ingest response:**
```json
{
  "status": "success",
  "records_processed": 25
}
```

## Project Structure

```
project-root/
├── docker-compose.yml
├── README.md
├── mock-server/
│   ├── app.py                 
│   ├── data/
│   │   └── customers.json    
│   ├── Dockerfile
│   └── requirements.txt
└── pipeline-service/
    ├── main.py               
    ├── database.py           
    ├── models/
    │   └── customer.py       
    ├── services/
    │   └── ingestion.py       
    ├── Dockerfile
    └── requirements.txt
```

## Notes

- **Upsert logic**: If a customer already exists (`customer_id` PK conflict), all fields are updated.
- **Auto-pagination**: The ingestion service fetches all pages from Flask automatically.
- **Healthchecks**: Docker Compose waits for each service to be healthy before starting dependents.
- **Swagger UI**: Visit `http://localhost:8000/docs` for interactive API docs.

## Teardown

```bash
docker compose down -v   
```
