"""
enums.py - FIXED LISTS OF ALLOWED VALUES

An "enum" is a short list of choices that a field is allowed to have.
For example, a user's role can only be admin, librarian or reader -
nothing else. Keeping these lists in one file means models.py (database)
and schemas.py (API checks) always agree with each other.

The text on both sides of the "=" is the same on purpose. That text is
exactly what is saved in the database and sent to the frontend.
"""
import enum


class UserRole(str, enum.Enum):
    admin = "admin"
    librarian = "librarian"
    reader = "reader"


class CopyStatus(str, enum.Enum):
    available = "available"
    issued = "issued"
    lost = "lost"
    damaged = "damaged"


class TransactionStatus(str, enum.Enum):
    issued = "issued"      # the book is with the reader
    returned = "returned"  # the book is back in the library
    # "overdue" is NOT stored. It is worked out from the due date, so it
    # can never go out of date.


class ReservationStatus(str, enum.Enum):
    active = "active"        # waiting in the queue
    fulfilled = "fulfilled"  # the reader got the book
    cancelled = "cancelled"  # the reader (or staff) cancelled
    expired = "expired"      # the reader did not collect the book in time
