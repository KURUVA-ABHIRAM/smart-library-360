"""
schemas.py - THE SHAPE OF DATA GOING IN AND OUT OF THE API

models.py describes what is stored in the database.
schemas.py describes what the frontend (Lovable) is allowed to SEND us and
what we SEND BACK.

  - "Create" / "Update" / "Request" classes check incoming data.
    If something is wrong (short password, bad email...), FastAPI stops
    the request and returns a clear error before our code even runs.
  - "Out" classes decide which fields are sent back. For example
    UserOut never contains the password hash.
"""
from datetime import date, datetime
from typing import Annotated, Generic, List, Optional, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from enums import ReservationStatus, TransactionStatus, UserRole

T = TypeVar("T")


# ---------------------------------------------------------------------------
# Reusable field types
# ---------------------------------------------------------------------------
def _check_password(value: str) -> str:
    if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
        raise ValueError("Password must contain at least one letter and one number")
    if len(value.encode("utf-8")) > 72:  # bcrypt cannot hash more than 72 bytes
        raise ValueError("Password is too long (maximum 72 bytes)")
    return value


# Email is lower-cased so "Ravi@Mail.com" and "ravi@mail.com" are the same.
Email = Annotated[
    str,
    Field(max_length=120, pattern=r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$"),
    AfterValidator(str.lower),
]
Phone = Annotated[str, Field(pattern=r"^[0-9+\-\s]{7,15}$")]
Username = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.]{3,30}$")]
Password = Annotated[str, Field(min_length=8, max_length=72), AfterValidator(_check_password)]
Isbn = Annotated[str, Field(pattern=r"^[0-9Xx\-]{10,17}$")]


class ORMModel(BaseModel):
    """Base class for "Out" schemas: lets them read data straight from
    database objects (user.username, book.title ...)."""

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Standard response wrappers - EVERY endpoint answers in this shape, so the
# frontend only has to learn one pattern.
#   success: true / false
#   message: short human-readable text
#   data   : the actual result (or null)
# Errors look like: {"success": false, "message": "...", "errors": [...]}
# ---------------------------------------------------------------------------
class APIResponse(BaseModel, Generic[T]):
    success: bool = True
    message: str = "OK"
    data: Optional[T] = None


class Page(BaseModel, Generic[T]):
    """A list of results split into pages (used by list endpoints)."""

    items: List[T]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    username: str = Field(min_length=1, description="Username or email address")
    password: str = Field(min_length=1)


class RegisterRequest(BaseModel):
    """Public sign-up. It always creates a READER account. Staff accounts
    can only be made by an admin (see UserCreate)."""

    username: Username
    email: Email
    full_name: str = Field(min_length=2, max_length=100)
    password: Password
    phone: Optional[Phone] = None
    class_or_department: Optional[str] = Field(default=None, max_length=60)


class UserCreate(BaseModel):
    """Used by an admin to create admin or librarian accounts."""

    username: Username
    email: Email
    full_name: str = Field(min_length=2, max_length=100)
    password: Password
    role: UserRole = UserRole.librarian


class UserOut(ORMModel):
    id: int
    username: str
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Seconds until the token expires")
    user: UserOut


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------
class CategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: Optional[str] = Field(default=None, max_length=255)


class CategoryOut(ORMModel):
    id: int
    name: str
    description: Optional[str] = None


# ---------------------------------------------------------------------------
# Books
# ---------------------------------------------------------------------------
class BookBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    author: str = Field(min_length=1, max_length=120)
    isbn: Optional[Isbn] = None
    publisher: Optional[str] = Field(default=None, max_length=120)
    publication_year: Optional[int] = Field(default=None, ge=1000, le=2100)
    category_id: int = Field(ge=1)
    description: Optional[str] = None
    language: str = Field(default="English", max_length=30)
    shelf_location: Optional[str] = Field(default=None, max_length=30)


class BookCreate(BookBase):
    total_copies: int = Field(default=1, ge=1, le=500)


class BookUpdate(BaseModel):
    """Every field is optional: send only what you want to change."""

    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    author: Optional[str] = Field(default=None, min_length=1, max_length=120)
    isbn: Optional[Isbn] = None
    publisher: Optional[str] = Field(default=None, max_length=120)
    publication_year: Optional[int] = Field(default=None, ge=1000, le=2100)
    category_id: Optional[int] = Field(default=None, ge=1)
    description: Optional[str] = None
    language: Optional[str] = Field(default=None, max_length=30)
    shelf_location: Optional[str] = Field(default=None, max_length=30)
    total_copies: Optional[int] = Field(default=None, ge=1, le=500)


class BookOut(ORMModel):
    id: int
    isbn: Optional[str] = None
    title: str
    author: str
    publisher: Optional[str] = None
    publication_year: Optional[int] = None
    category_id: int
    category: Optional[CategoryOut] = None
    description: Optional[str] = None
    language: str
    shelf_location: Optional[str] = None
    total_copies: int
    available_copies: int
    is_available: bool
    created_at: datetime


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------
class ReaderCreate(BaseModel):
    """Staff register a reader. Give BOTH username and password if the
    reader should also get a login; leave both out for a card-only member."""

    full_name: str = Field(min_length=2, max_length=100)
    email: Email
    phone: Optional[Phone] = None
    class_or_department: Optional[str] = Field(default=None, max_length=60)
    address: Optional[str] = Field(default=None, max_length=255)
    max_books: int = Field(default=3, ge=1, le=10)
    username: Optional[Username] = None
    password: Optional[Password] = None

    @model_validator(mode="after")
    def username_and_password_together(self):
        if (self.username is None) != (self.password is None):
            raise ValueError("Give both username and password, or neither")
        return self


class ReaderUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    email: Optional[Email] = None
    phone: Optional[Phone] = None
    class_or_department: Optional[str] = Field(default=None, max_length=60)
    address: Optional[str] = Field(default=None, max_length=255)
    max_books: Optional[int] = Field(default=None, ge=1, le=10)
    is_active: Optional[bool] = None


class ReaderBrief(ORMModel):
    """Only the safe, basic details (no phone, email or address)."""

    id: int
    member_code: str
    full_name: str


class ReaderOut(ORMModel):
    """Full details. Only staff, or the reader themself, may see this."""

    id: int
    member_code: str
    user_id: Optional[int] = None
    full_name: str
    email: str
    phone: Optional[str] = None
    class_or_department: Optional[str] = None
    address: Optional[str] = None
    joined_on: date
    is_active: bool
    max_books: int


# ---------------------------------------------------------------------------
# Transactions (issue / return)
# ---------------------------------------------------------------------------
class IssueRequest(BaseModel):
    reader_id: int = Field(ge=1)
    book_id: int = Field(ge=1)
    loan_days: int = Field(default=14, ge=1, le=60, description="Used when due_date is not given")
    due_date: Optional[date] = Field(default=None, description="Overrides loan_days")
    remarks: Optional[str] = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def due_date_not_in_past(self):
        if self.due_date is not None and self.due_date < date.today():
            raise ValueError("due_date cannot be in the past")
        return self


class ReturnRequest(BaseModel):
    transaction_id: int = Field(ge=1)
    return_date: Optional[date] = Field(default=None, description="Defaults to today")
    remarks: Optional[str] = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def return_date_not_in_future(self):
        if self.return_date is not None and self.return_date > date.today():
            raise ValueError("return_date cannot be in the future")
        return self


class TransactionOut(ORMModel):
    id: int
    reader_id: int
    reader_name: Optional[str] = None
    book_id: int
    book_title: Optional[str] = None
    copy_id: int
    issue_date: date
    due_date: date
    return_date: Optional[date] = None
    status: TransactionStatus
    is_overdue: bool
    days_overdue: int
    fine_amount: int
    remarks: Optional[str] = None


# ---------------------------------------------------------------------------
# Reservations
# ---------------------------------------------------------------------------
class ReservationCreate(BaseModel):
    book_id: int = Field(ge=1)
    reader_id: Optional[int] = Field(
        default=None,
        ge=1,
        description="Staff only. Readers always reserve for themselves.",
    )


class ReservationOut(ORMModel):
    id: int
    reader_id: int
    reader_name: Optional[str] = None
    book_id: int
    book_title: Optional[str] = None
    status: ReservationStatus
    created_at: datetime
    updated_at: Optional[datetime] = None
    queue_position: Optional[int] = Field(default=None, description="1 = next in line")


# ---------------------------------------------------------------------------
# QR codes
# ---------------------------------------------------------------------------
class QRCodeOut(BaseModel):
    book_id: int
    qr_url: str
    download_url: str


# ---------------------------------------------------------------------------
# Digital library
# ---------------------------------------------------------------------------
class DigitalResourceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    author: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = None
    subject: Optional[str] = Field(default=None, max_length=80)
    language: str = Field(default="English", max_length=30)
    resource_type: str = Field(default="e-book", max_length=30)
    resource_url: str = Field(pattern=r"^https?://\S+$", max_length=500)
    license_type: Optional[str] = Field(default=None, max_length=80)
    license_details: Optional[str] = None


class DigitalResourceOut(ORMModel):
    id: int
    title: str
    author: Optional[str] = None
    description: Optional[str] = None
    subject: Optional[str] = None
    language: str
    resource_type: str
    resource_url: str
    license_type: Optional[str] = None
    license_details: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Activity logs
# ---------------------------------------------------------------------------
class ActivityLogOut(ORMModel):
    id: int
    user_id: Optional[int] = None
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[int] = None
    details: Optional[str] = None
    created_at: datetime
