"""
Customer ingestion pipeline using the dlt (data load tool) library.

Flow:
  Flask Mock Server (paginated JSON)
      → dlt @resource  (auto-paginated generator)
      → dlt pipeline   (merge / upsert into PostgreSQL)
      → FastAPI query layer reads from the same table

dlt handles:
  - Schema inference and table creation / migration
  - Upsert logic via write_disposition="merge" + primary_key
  - Type coercion and column mapping
  - Load state and lineage tracking between runs
"""

import os
import logging
from typing import Generator

import httpx
import dlt
from dlt.destinations import postgres
from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

MOCK_SERVER_URL = os.getenv("MOCK_SERVER_URL", "http://mock-server:8080")
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:password@localhost:5432/customer_db",
)


@dlt.resource(
    name="customers",
    write_disposition="merge", 
    primary_key="customer_id",
)
def customers_resource(
    mock_url: str = MOCK_SERVER_URL,
    page_size: int = 50,
) -> Generator[dict, None, None]:
    """
    dlt resource that paginates through the Flask mock server and
    yields one customer dict at a time.  dlt batches and loads them
    into the destination automatically.
    """
    page = 1
    fetched = 0

    with httpx.Client(timeout=30.0) as client:
        while True:
            response = client.get(
                f"{mock_url}/api/customers",
                params={"page": page, "limit": page_size},
            )
            response.raise_for_status()
            payload = response.json()

            records = payload.get("data", [])
            total = payload.get("total", 0)

            for record in records:
                yield record

            fetched += len(records)
            logger.info(
                "Fetched page %d — %d / %d records", page, fetched, total
            )

            if fetched >= total or not records:
                break

            page += 1



@dlt.source(name="mock_server")
def mock_server_source(mock_url: str = MOCK_SERVER_URL) -> dlt.TDataItem:
    """dlt source wrapping the Flask mock server."""
    yield customers_resource(mock_url=mock_url)



def run_dlt_pipeline() -> None:
    """
    Configure and execute the dlt pipeline.

    dlt will:
      1. Pull all pages from the Flask mock server via customers_resource
      2. Infer / apply the schema to PostgreSQL
      3. Merge (upsert) records using customer_id as the primary key
    """
    pipeline = dlt.pipeline(
        pipeline_name="customer_pipeline",
        destination=postgres(credentials=DATABASE_URL),
        dataset_name="public", 
        dev_mode=False,         
    )

    load_info = pipeline.run(
        mock_server_source(mock_url=MOCK_SERVER_URL),
        loader_file_format="jsonl",
    )

    logger.info("dlt load completed: %s", load_info)
    load_info.raise_on_failed_jobs()

def run_ingestion(db: Session) -> dict:
    """
    Full pipeline entry point:
      1. dlt fetches all pages from Flask and upserts into PostgreSQL
      2. Query the live row count and return it to the caller
    """
    run_dlt_pipeline()

    result = db.execute(text("SELECT COUNT(*) FROM customers"))
    records_processed = result.scalar() or 0

    return {
        "status": "success",
        "records_processed": records_processed,
    }
