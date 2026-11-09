"""
database.py - CONNECTING PYTHON TO THE SQLITE DATABASE

What this file does:
  1. Reads settings from the .env file (so secrets are not in the code).
  2. Creates the "engine" - the connection to the SQLite database file.
  3. Gives every API request its own "session" (a short conversation
     with the database) and closes it when the request is finished.
  4. Creates all the tables automatically when the app starts.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# --- 1. Settings -----------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# If DATABASE_URL is empty in .env, use a file called smart_library.db
# inside the backend folder. SQLite needs no username or password.
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'smart_library.db'}"
IS_SQLITE = DATABASE_URL.startswith("sqlite")

# --- 2. The engine ---------------------------------------------------------
# check_same_thread=False: FastAPI may handle one request on several threads,
# and SQLite blocks that by default.
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
)


@event.listens_for(engine, "connect")
def turn_on_foreign_keys(dbapi_connection, connection_record):
    """SQLite ignores foreign keys unless we switch them on for each
    connection. Without this, a transaction could point to a reader that
    does not exist."""
    if IS_SQLITE:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


# --- 3. Sessions -----------------------------------------------------------
# autoflush=False and autocommit=False mean nothing is saved until we
# call db.commit() ourselves. This is what makes "all or nothing"
# operations (like issuing a book) safe.
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """Every table class in models.py inherits from this."""


def get_db():
    """FastAPI calls this for every request that needs the database.
    'yield' hands the session to the route; 'finally' closes it afterwards,
    even if an error happened."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# --- 4. Automatic database initialisation ---------------------------------
def init_db() -> None:
    """Create every table that does not exist yet. Safe to run many times:
    existing tables and data are left untouched."""
    import models  # noqa: F401  (importing models registers the tables)

    Base.metadata.create_all(bind=engine)
