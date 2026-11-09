"""
main.py - THE FRONT DOOR OF THE BACKEND

This is the file you start with:   uvicorn main:app --reload

What it does:
  1. Creates the FastAPI app (and the Swagger documentation page at /docs).
  2. Creates all database tables when the app starts.
  3. Allows the Lovable frontend to call the API (CORS).
  4. Makes every error come back in the same JSON shape.
  5. Plugs in the routers (one file per module) from the routers/ folder.
"""
import importlib
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from database import SessionLocal, init_db

load_dotenv(Path(__file__).resolve().parent / ".env")

logger = logging.getLogger("smart_library")
logging.basicConfig(level=logging.INFO)

APP_VERSION = "1.0.0"
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

# ---------------------------------------------------------------------------
# Router modules, in the order we build them. Each file in routers/ must
# contain a variable called `router` that already has its own prefix, e.g.
#     router = APIRouter(prefix="/api/books", tags=["Books"])
# A router whose file does not exist yet is skipped, so the app runs at
# every stage of the project.
# ---------------------------------------------------------------------------
ROUTER_MODULES = [
    "authentication",
    "books",
    "readers",
    "transactions",
    "reservations",
    "qr_codes",
    "recommendations",
    "analytics",
    "digital_library",
    "reports",
]

TAGS_METADATA = [
    {"name": "System", "description": "Health check."},
    {"name": "Authentication", "description": "Login, register, current user, logout."},
    {"name": "Books", "description": "Add, edit, delete, list and search books."},
    {"name": "Readers", "description": "Library members and their borrowing history."},
    {"name": "Transactions", "description": "Issue and return books, overdue list."},
    {"name": "Reservations", "description": "Reserve books and see the waiting queue."},
    {"name": "QR Codes", "description": "Generate and download book QR codes."},
    {"name": "Recommendations", "description": "Suggested books for readers."},
    {"name": "Analytics", "description": "Dashboard numbers and charts."},
    {"name": "Digital Library", "description": "E-books and online resources."},
    {"name": "Reports", "description": "Downloadable CSV reports."},
]


# ---------------------------------------------------------------------------
# Start-up: create the tables
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("Database ready.")
    yield


app = FastAPI(
    title="Smart Library 360 API",
    description=(
        "Backend for the Smart Library 360 - an all-in-one library management system.\n\n"
        "Every response looks like `{success, message, data}`. "
        "Errors look like `{success: false, message, errors?}`. "
        "Protected endpoints need the header `Authorization: Bearer <token>`."
    ),
    version=APP_VERSION,
    openapi_tags=TAGS_METADATA,
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS - lets the browser-based Lovable app talk to this API.
# Allowed websites come from the .env file, never hard-coded secrets.
# ---------------------------------------------------------------------------
allowed_origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
origin_regex = os.getenv("CORS_ORIGIN_REGEX") or None

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=origin_regex,
    allow_credentials=False,  # we use Bearer tokens in a header, not cookies
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Error handling - one JSON shape for every kind of error
# ---------------------------------------------------------------------------
@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    """Errors we raise on purpose, e.g. 404 Book not found, 403 Not allowed."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"success": False, "message": str(exc.detail)},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """The frontend sent data that failed the checks in schemas.py."""
    errors = []
    for err in exc.errors():
        parts = [str(p) for p in err["loc"] if p not in ("body", "query", "path")]
        message = err["msg"].removeprefix("Value error, ")
        errors.append({"field": ".".join(parts) or "request", "message": message})
    return JSONResponse(
        status_code=422,
        content={"success": False, "message": "Validation failed", "errors": errors},
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    """A bug. Log the details for us, but show the user nothing sensitive."""
    logger.exception("Unexpected error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"success": False, "message": "Something went wrong on the server"},
    )


# ---------------------------------------------------------------------------
# Plug in the routers
# ---------------------------------------------------------------------------
def include_available_routers(application: FastAPI) -> None:
    for name in ROUTER_MODULES:
        module_path = f"routers.{name}"
        try:
            module = importlib.import_module(module_path)
        except ModuleNotFoundError as err:
            if err.name == module_path:  # the file is not written yet - skip it
                logger.info("Router '%s' not built yet - skipped.", name)
                continue
            raise  # a real problem, such as a missing package: show it
        application.include_router(module.router)
        logger.info("Router '%s' loaded.", name)


include_available_routers(app)


# ---------------------------------------------------------------------------
# Basic endpoints
# ---------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def home():
    return {
        "success": True,
        "message": "Smart Library 360 API is running",
        "data": {"docs": "/docs", "health": "/api/health"},
    }


@app.get("/api/health", tags=["System"])
def health_check():
    """Tells the frontend (and you) that the server and database are working."""
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        database_status = "connected"
    except Exception:
        logger.exception("Health check: database error")
        database_status = "error"
    finally:
        db.close()

    ok = database_status == "connected"
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "success": ok,
            "message": "Smart Library 360 API is running" if ok else "Database problem",
            "data": {
                "status": "ok" if ok else "error",
                "database": database_status,
                "version": APP_VERSION,
                "environment": ENVIRONMENT,
            },
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
