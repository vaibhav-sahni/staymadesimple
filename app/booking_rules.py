"""Business rules for bookings, shared by the customer and property routers."""
from datetime import date
from typing import Optional

from fastapi import HTTPException
from sqlmodel import Session, select

from .models import Booking


def parse_day(value: str, field: str) -> date:
    """Parse a YYYY-MM-DD string, or raise a 422-style HTTP error."""
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{field} must be a date in YYYY-MM-DD format")


def check_date_order(start: str, end: str) -> None:
    if parse_day(end, "end_date") <= parse_day(start, "start_date"):
        raise HTTPException(status_code=422, detail="end_date must be after start_date")


def find_conflict(session: Session, room_id: int, start: str, end: str,
                  exclude_booking_id: Optional[int] = None) -> Optional[Booking]:
    """An Active booking of this room that overlaps [start, end), or None.

    Ranges are half-open like the database's daterange(..., '[)'): a stay ending on
    the 1st does not clash with one starting on the 1st.
    """
    start, end = parse_day(start, "start_date").isoformat(), parse_day(end, "end_date").isoformat()
    stmt = select(Booking).where(
        Booking.room_id == room_id,
        Booking.booking_status == "Active",
        Booking.start_date < end,
        Booking.end_date > start,
    )
    if exclude_booking_id is not None:
        stmt = stmt.where(Booking.booking_id != exclude_booking_id)
    return session.exec(stmt).first()
