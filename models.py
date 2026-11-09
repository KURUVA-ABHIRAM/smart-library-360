"""
models.py - THE DATABASE TABLES

Each Python class below is one table. Each "mapped_column" is one column.
  - primary_key  : the unique ID of each row
  - ForeignKey   : a link to a row in another table
  - unique       : no two rows may have the same value
  - CheckConstraint : a rule the database itself enforces, so even a
                      bug in our code cannot break it

Tables:
  1. users              - everyone who can log in (admin / librarian / reader)
  2. readers            - library members (a reader may or may not have a login)
  3. categories         - subjects like Science, Fiction, History
  4. books              - one row per book TITLE
  5. book_copies        - one row per physical COPY of a title
  6. transactions       - issue / return history
  7. reservations       - the waiting queue for books
  8. activity_logs      - who did what, and when
  9. digital_resources  - e-books and online links for the Digital Library
                          (an extra table, needed for /api/digital-library)
"""
from datetime import date, datetime, timezone
from typing import List, Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from enums import CopyStatus, ReservationStatus, TransactionStatus, UserRole


def utc_now() -> datetime:
    """Current time in UTC. We always store UTC so the data is the same
    wherever the server runs."""
    return datetime.now(timezone.utc)


def enum_column(enum_class):
    """Store an enum as plain text (e.g. 'admin'). validate_strings makes
    SQLAlchemy reject any value that is not in the list."""
    return Enum(enum_class, native_enum=False, length=20, validate_strings=True)


# ---------------------------------------------------------------------------
# 1. USERS
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(100))
    # We store only the HASH of the password, never the password itself.
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(enum_column(UserRole), default=UserRole.reader)
    is_active: Mapped[bool] = mapped_column(default=True)
    # Logout trick: every login token carries this number. Logging out adds 1,
    # so all older tokens stop working immediately.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    reader: Mapped[Optional["Reader"]] = relationship(back_populates="user", uselist=False)
    activity_logs: Mapped[List["ActivityLog"]] = relationship(back_populates="user")


# ---------------------------------------------------------------------------
# 2. READERS
# ---------------------------------------------------------------------------
class Reader(Base):
    __tablename__ = "readers"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Friendly unique ID printed on the library card, e.g. "LIB-0001".
    member_code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    # Optional link to a login account. unique=True: one account, one reader.
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), unique=True
    )
    full_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20))
    class_or_department: Mapped[Optional[str]] = mapped_column(String(60))
    address: Mapped[Optional[str]] = mapped_column(String(255))
    joined_on: Mapped[date] = mapped_column(Date, default=date.today)
    is_active: Mapped[bool] = mapped_column(default=True)
    # The most books this reader may hold at the same time.
    max_books: Mapped[int] = mapped_column(Integer, default=3)

    __table_args__ = (CheckConstraint("max_books >= 1", name="ck_reader_max_books_positive"),)

    user: Mapped[Optional[User]] = relationship(back_populates="reader")
    transactions: Mapped[List["Transaction"]] = relationship(back_populates="reader")
    reservations: Mapped[List["Reservation"]] = relationship(back_populates="reader")


# ---------------------------------------------------------------------------
# 3. CATEGORIES
# ---------------------------------------------------------------------------
class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    description: Mapped[Optional[str]] = mapped_column(String(255))

    books: Mapped[List["Book"]] = relationship(back_populates="category")


# ---------------------------------------------------------------------------
# 4. BOOKS  (one row per title)
# ---------------------------------------------------------------------------
class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    isbn: Mapped[Optional[str]] = mapped_column(String(20), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200), index=True)
    author: Mapped[str] = mapped_column(String(120), index=True)
    publisher: Mapped[Optional[str]] = mapped_column(String(120))
    publication_year: Mapped[Optional[int]] = mapped_column(Integer)
    # RESTRICT: a category that still has books cannot be deleted.
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), index=True)
    description: Mapped[Optional[str]] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(30), default="English")
    shelf_location: Mapped[Optional[str]] = mapped_column(String(30))
    # Inventory counters. They are always changed in the SAME database
    # transaction as the copy and transaction rows, so they stay correct.
    total_copies: Mapped[int] = mapped_column(Integer, default=1)
    available_copies: Mapped[int] = mapped_column(Integer, default=1)
    # Where the QR code picture is saved (filled in on Day 5).
    qr_code_path: Mapped[Optional[str]] = mapped_column(String(255))
    # "Deleting" a book only sets this to False, so old transaction history
    # still has a book to point to.
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    __table_args__ = (
        CheckConstraint("total_copies >= 0", name="ck_book_total_not_negative"),
        CheckConstraint("available_copies >= 0", name="ck_book_available_not_negative"),
        CheckConstraint("available_copies <= total_copies", name="ck_book_available_within_total"),
    )

    category: Mapped[Category] = relationship(back_populates="books")
    copies: Mapped[List["BookCopy"]] = relationship(back_populates="book", cascade="all, delete-orphan")
    transactions: Mapped[List["Transaction"]] = relationship(back_populates="book")
    reservations: Mapped[List["Reservation"]] = relationship(back_populates="book")

    @property
    def is_available(self) -> bool:
        return self.available_copies > 0


# ---------------------------------------------------------------------------
# 5. BOOK COPIES  (one row per physical copy)
# ---------------------------------------------------------------------------
class BookCopy(Base):
    __tablename__ = "book_copies"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    # Barcode-style unique ID of this physical copy, e.g. "BK-0007-02".
    copy_code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    status: Mapped[CopyStatus] = mapped_column(enum_column(CopyStatus), default=CopyStatus.available)
    added_on: Mapped[date] = mapped_column(Date, default=date.today)

    book: Mapped[Book] = relationship(back_populates="copies")
    transactions: Mapped[List["Transaction"]] = relationship(back_populates="copy")


# ---------------------------------------------------------------------------
# 6. TRANSACTIONS  (issue / return history)
# ---------------------------------------------------------------------------
class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    reader_id: Mapped[int] = mapped_column(ForeignKey("readers.id", ondelete="RESTRICT"), index=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="RESTRICT"), index=True)
    copy_id: Mapped[int] = mapped_column(ForeignKey("book_copies.id", ondelete="RESTRICT"), index=True)
    # Which staff member handled the issue (may be empty for imported data).
    issued_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    issue_date: Mapped[date] = mapped_column(Date, default=date.today)
    due_date: Mapped[date] = mapped_column(Date)
    return_date: Mapped[Optional[date]] = mapped_column(Date)
    status: Mapped[TransactionStatus] = mapped_column(
        enum_column(TransactionStatus), default=TransactionStatus.issued, index=True
    )
    # Fine in whole rupees.
    fine_amount: Mapped[int] = mapped_column(Integer, default=0)
    remarks: Mapped[Optional[str]] = mapped_column(String(255))

    __table_args__ = (
        CheckConstraint("due_date >= issue_date", name="ck_txn_due_after_issue"),
        CheckConstraint("return_date IS NULL OR return_date >= issue_date", name="ck_txn_return_after_issue"),
        CheckConstraint("fine_amount >= 0", name="ck_txn_fine_not_negative"),
    )

    reader: Mapped[Reader] = relationship(back_populates="transactions")
    book: Mapped[Book] = relationship(back_populates="transactions")
    copy: Mapped[BookCopy] = relationship(back_populates="transactions")

    # Extra "read-only" values worked out when needed (not stored).
    @property
    def is_overdue(self) -> bool:
        return self.status == TransactionStatus.issued and self.due_date < date.today()

    @property
    def days_overdue(self) -> int:
        return (date.today() - self.due_date).days if self.is_overdue else 0

    @property
    def reader_name(self) -> Optional[str]:
        return self.reader.full_name if self.reader else None

    @property
    def book_title(self) -> Optional[str]:
        return self.book.title if self.book else None


# ---------------------------------------------------------------------------
# 7. RESERVATIONS  (the waiting queue)
# ---------------------------------------------------------------------------
class Reservation(Base):
    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(primary_key=True)
    reader_id: Mapped[int] = mapped_column(ForeignKey("readers.id", ondelete="CASCADE"), index=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    status: Mapped[ReservationStatus] = mapped_column(
        enum_column(ReservationStatus), default=ReservationStatus.active, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime)

    # No duplicate ACTIVE reservation: one reader cannot be in the queue for
    # the same book twice. The "where" part means cancelled or fulfilled
    # reservations do not count, so the reader can reserve again later.
    # The queue order is simply the order of created_at (then id).
    __table_args__ = (
        Index(
            "uq_one_active_reservation",
            "reader_id",
            "book_id",
            unique=True,
            sqlite_where=text("status = 'active'"),
            postgresql_where=text("status = 'active'"),
        ),
    )

    reader: Mapped[Reader] = relationship(back_populates="reservations")
    book: Mapped[Book] = relationship(back_populates="reservations")

    @property
    def reader_name(self) -> Optional[str]:
        return self.reader.full_name if self.reader else None

    @property
    def book_title(self) -> Optional[str]:
        return self.book.title if self.book else None


# ---------------------------------------------------------------------------
# 8. ACTIVITY LOGS
# ---------------------------------------------------------------------------
class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # SET NULL: if a user is deleted, the log line stays (the user becomes blank).
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(50), index=True)        # e.g. "ISSUE_BOOK"
    entity_type: Mapped[Optional[str]] = mapped_column(String(30))     # e.g. "book"
    entity_id: Mapped[Optional[int]] = mapped_column(Integer)
    details: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)

    user: Mapped[Optional[User]] = relationship(back_populates="activity_logs")


# ---------------------------------------------------------------------------
# 9. DIGITAL RESOURCES  (e-books, articles, links)
# ---------------------------------------------------------------------------
class DigitalResource(Base):
    __tablename__ = "digital_resources"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), index=True)
    author: Mapped[Optional[str]] = mapped_column(String(120))
    description: Mapped[Optional[str]] = mapped_column(Text)
    subject: Mapped[Optional[str]] = mapped_column(String(80), index=True)
    language: Mapped[str] = mapped_column(String(30), default="English")
    resource_type: Mapped[str] = mapped_column(String(30), default="e-book")
    resource_url: Mapped[str] = mapped_column(String(500))
    license_type: Mapped[Optional[str]] = mapped_column(String(80))     # e.g. "CC BY 4.0"
    license_details: Mapped[Optional[str]] = mapped_column(Text)
    added_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
