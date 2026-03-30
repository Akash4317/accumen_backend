from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session
import httpx

from database import get_db, init_db
from models.customer import Customer
from services.ingestion import run_ingestion, MOCK_SERVER_URL


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Customer Data Pipeline",
    description=(
        "Ingests customer data from Flask mock server into PostgreSQL "
        "using the **dlt** (data load tool) library with merge/upsert semantics."
    ),
    version="2.0.0",
    lifespan=lifespan,
)


@app.get("/api/health")
def health_check():
    return {"status": "healthy", "service": "pipeline-service", "version": "2.0.0"}


@app.post("/api/ingest")
def ingest_customers(db: Session = Depends(get_db)):
    """
    Run the dlt pipeline:
    1. Auto-paginate through the Flask mock server
    2. Upsert all records into PostgreSQL (merge on customer_id)
    3. Return the total records now stored
    """
    try:
        result = run_ingestion(db)
        return result
    except httpx.ConnectError:
        raise HTTPException(
            status_code=503,
            detail=f"Cannot connect to mock-server at {MOCK_SERVER_URL}. Is it running?"
        )
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=502,
            detail=f"Mock server returned HTTP {e.response.status_code}"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/pipeline/status")
def pipeline_status(db: Session = Depends(get_db)):
    """
    Returns metadata about the current state of the pipeline:
    - Total customers in the database
    - dlt load history table (if available)
    """
    try:
        total = db.execute(text("SELECT COUNT(*) FROM customers")).scalar() or 0
    except Exception:
        total = 0

    # dlt writes load metadata into _dlt_loads
    try:
        loads = db.execute(
            text(
                "SELECT load_id, status, inserted_at "
                "FROM _dlt_loads ORDER BY inserted_at DESC LIMIT 5"
            )
        ).fetchall()
        load_history = [
            {"load_id": r[0], "status": r[1], "inserted_at": str(r[2])}
            for r in loads
        ]
    except Exception:
        load_history = []

    return {
        "total_customers_in_db": total,
        "recent_dlt_loads": load_history,
        "mock_server_url": MOCK_SERVER_URL,
    }


@app.get("/api/customers")
def get_customers(
    page: int = Query(default=1, ge=1, description="Page number"),
    limit: int = Query(default=10, ge=1, le=100, description="Records per page"),
    db: Session = Depends(get_db)
):
    """Return paginated list of customers from the database."""
    total = db.query(Customer).count()
    offset = (page - 1) * limit
    customers = db.query(Customer).offset(offset).limit(limit).all()

    return {
        "data": [c.to_dict() for c in customers],
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": (total + limit - 1) // limit if total > 0 else 0
    }


@app.get("/api/customers/{customer_id}")
def get_customer(customer_id: str, db: Session = Depends(get_db)):
    """Return a single customer by ID or 404 if not found."""
    customer = db.query(Customer).filter(
        Customer.customer_id == customer_id
    ).first()

    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    return {"data": customer.to_dict()}
