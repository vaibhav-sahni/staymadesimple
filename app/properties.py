from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select
from typing import List, Optional
from datetime import datetime, date

from .db import get_rental_session
from .deps import get_current_user
from .models import Property, Room, Booking, Review, Customer
from .schemas import PropertyRead, BookingCreate, BookingRead, RoomAvailability, ReviewCreate, ReviewRead, PropertyDetail
from datetime import datetime
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy import text, func, or_, exists
import logging
import traceback
import asyncio
from datetime import datetime, date as _date
from sqlmodel import Session
from .db import rental_engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/properties", tags=["properties"])


@router.get("", response_model=List[PropertyRead])
def list_properties(
    q: Optional[str] = None,
    city: Optional[str] = None,
    property_type: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_rating: Optional[float] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    available: Optional[bool] = None,  # current-day availability using room.is_booked
    available_from: Optional[date] = None,
    available_to: Optional[date] = None,
    sort: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    session: Session = Depends(get_rental_session),
):
    try:
        stmt = select(Property)

        # text query (simple ILIKE against description and city)
        if q:
            ilike_val = f"%{q}%"
            stmt = stmt.where(or_(
                Property.property_description.ilike(ilike_val),
                Property.room_description.ilike(ilike_val),
                Property.city.ilike(ilike_val),
            ))

        if city:
            stmt = stmt.where(Property.city == city)

        if property_type:
            # normalize user input (trim whitespace)
            property_type = property_type.strip()
            allowed_types = {"Guest House", "Boys PG", "Girls PG", "Serviced Apartment"}
            if property_type not in allowed_types:
                raise HTTPException(status_code=400, detail=f"Invalid property_type: {property_type}. Allowed: {', '.join(sorted(allowed_types))}")
            stmt = stmt.where(Property.property_type == property_type)

        if min_rating is not None:
            # Treat min_rating == 0 as "include unrated properties" as well
            if float(min_rating) == 0.0:
                stmt = stmt.where(or_(Property.average_rating >= 0, Property.average_rating == None))
            else:
                stmt = stmt.where(Property.average_rating >= min_rating)
        if max_rating is not None:
            stmt = stmt.where(Property.average_rating <= max_rating)

        # price filtering: correlated EXISTS — require at least one active room within price range
        # price filtering: interpret min_price/max_price as average rent per property
        if min_price is not None or max_price is not None:
            avg_rent_sub = select(func.avg(Room.rent_per_month)).where(Room.property_id == Property.property_id, Room.is_active == True).scalar_subquery()
            if min_price is not None:
                stmt = stmt.where(avg_rent_sub >= min_price)
            if max_price is not None:
                stmt = stmt.where(avg_rent_sub <= max_price)

        # availability (best-effort current-day using cached `room.is_booked`) using correlated EXISTS
        if available is True:
            avail_sub = select(Room).where(Room.property_id == Property.property_id, Room.is_active == True, Room.is_booked == False)
            stmt = stmt.where(avail_sub.exists())
        elif available is False:
            avail_sub = select(Room).where(Room.property_id == Property.property_id, Room.is_active == True, Room.is_booked == True)
            stmt = stmt.where(avail_sub.exists())

        # date-range availability: require at least one room without overlapping ACTIVE booking in the requested range
        if available_from is not None or available_to is not None:
            if available_from is None or available_to is None:
                raise HTTPException(status_code=400, detail="Both available_from and available_to must be provided for date-range availability")
            if available_from > available_to:
                raise HTTPException(status_code=400, detail="available_from must be <= available_to")

            # Use correlated NOT EXISTS against booking daterange overlap (server-side)
            date_filter_sql = text("""
            EXISTS (
              SELECT 1 FROM room r
              WHERE r.property_id = property.property_id AND r.is_active = true
                AND NOT EXISTS (
                  SELECT 1 FROM booking b
                  WHERE b.room_id = r.room_id
                    AND b.booking_status = 'Active'
                    AND daterange(b.start_date, b.end_date, '[)') && daterange(:avail_from, :avail_to, '[)')
                )
            )
            """)
            stmt = stmt.where(date_filter_sql.params(avail_from=available_from.isoformat(), avail_to=available_to.isoformat()))

        # safe sorting
        sort_map = {
            'rating_desc': Property.average_rating.desc(),
            'rating_asc': Property.average_rating.asc(),
            'city_asc': Property.city.asc(),
            'city_desc': Property.city.desc(),
        }
        if sort in sort_map:
            stmt = stmt.order_by(sort_map[sort])

        stmt = stmt.offset(offset).limit(limit)
        props = session.exec(stmt).all()
        results = [PropertyRead(
            property_id=p.property_id,
            owner_id=p.owner_id,
            property_description=p.property_description,
            room_description=p.room_description,
            property_type=p.property_type,
            city=p.city,
            address=p.address,
            google_maps_link=p.google_maps_link,
            verification_status=p.verification_status,
            average_rating=p.average_rating,
            average_rent=None,
            is_full=False,
        ) for p in props]
        # compute occupancy and availability per property
        for idx, p in enumerate(props):
            rooms = session.exec(select(Room).where(Room.property_id == p.property_id)).all()
            total_rooms = len(rooms)
            if total_rooms == 0:
                results[idx].is_full = False
                results[idx].rooms_available = 0
                results[idx].next_available = None
                results[idx].availability_text = "No rooms"
                continue

            room_ids = [r.room_id for r in rooms if getattr(r, 'room_id', None) is not None]
            if not room_ids:
                results[idx].is_full = False
                results[idx].rooms_available = total_rooms
                results[idx].next_available = None
                results[idx].availability_text = f"{total_rooms} rooms available"
                continue

            active_booked_rows = session.exec(select(Booking.room_id, Booking.end_date).where(Booking.booking_status == 'Active', Booking.room_id.in_(room_ids))).all()
            # active_booked_rows is list of tuples (room_id, end_date)
            booked_room_ids = set([r for r, _ in active_booked_rows])
            unique_booked = len(booked_room_ids)
            available = max(0, total_rooms - unique_booked)

            results[idx].rooms_available = available
            results[idx].is_full = (available == 0)

            if available > 0:
                results[idx].next_available = None
                results[idx].availability_text = f"{available} rooms available"
            else:
                # all rooms booked — compute earliest end_date among active bookings
                end_dates = [ed for _, ed in active_booked_rows if ed]
                parsed_dates = []
                for ed in end_dates:
                    # accept datetime/date objects directly
                    if isinstance(ed, datetime):
                        parsed_dates.append(ed)
                        continue
                    if isinstance(ed, date):
                        parsed_dates.append(datetime(ed.year, ed.month, ed.day))
                        continue
                    # try parsing strings
                    if isinstance(ed, str):
                        try:
                            parsed_dates.append(datetime.fromisoformat(ed))
                            continue
                        except Exception:
                            pass
                        try:
                            parsed_dates.append(datetime.strptime(ed, "%Y-%m-%d"))
                            continue
                        except Exception:
                            pass
                    # unknown type — skip
                if parsed_dates:
                    earliest = min(parsed_dates)
                    results[idx].next_available = earliest.date().isoformat()
                    results[idx].availability_text = f"Booked till {results[idx].next_available}"
                else:
                    results[idx].next_available = None
                    results[idx].availability_text = "Fully booked"

            # compute average rent per property (active rooms)
            try:
                avg_r = session.exec(select(func.avg(Room.rent_per_month)).where(Room.property_id == p.property_id, Room.is_active == True)).first()
                results[idx].average_rent = float(avg_r) if avg_r is not None else None
            except Exception:
                results[idx].average_rent = None

        return results
    except HTTPException:
        raise
    except Exception as exc:
        tb = traceback.format_exc()
        logger.exception("list_properties failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Internal server error (see server logs)\n{tb}")


async def expire_bookings_loop(sleep_seconds: int = 24 * 3600):
    """Background loop that marks bookings whose end_date has passed as Completed.

    This runs periodically (default daily). It is safe to call multiple times.
    """
    while True:
        try:
            today = _date.today()
            changed = 0
            with Session(rental_engine) as session:
                stmt = select(Booking).where(Booking.booking_status == 'Active')
                rows = session.exec(stmt).all()
                for b in rows:
                    ed = getattr(b, 'end_date', None)
                    if not ed:
                        continue
                    parsed = None
                    if isinstance(ed, str):
                        try:
                            parsed = datetime.fromisoformat(ed).date()
                        except Exception:
                            try:
                                parsed = datetime.strptime(ed, "%Y-%m-%d").date()
                            except Exception:
                                parsed = None
                    elif isinstance(ed, datetime):
                        parsed = ed.date()
                    elif isinstance(ed, _date):
                        parsed = ed

                    if parsed and parsed < today:
                        b.booking_status = 'Completed'
                        session.add(b)
                        changed += 1

                if changed > 0:
                    session.commit()
                    logger.info("expire_bookings_loop: marked %d bookings completed", changed)
        except Exception:
            logger.exception("expire_bookings_loop failed")
        await asyncio.sleep(sleep_seconds)


class RoomOut(BaseException):
    pass


@router.get("/{property_id}/rooms", response_model=List[RoomAvailability])
def list_property_rooms(property_id: int, session: Session = Depends(get_rental_session)):
    try:
        stmt = select(Room).where(Room.property_id == property_id)
        rooms = session.exec(stmt).all()
        results: List[RoomAvailability] = []
        for r in rooms:
            # find active bookings for this room
            active_rows = session.exec(
                select(Booking.end_date).where(
                    Booking.room_id == r.room_id,
                    Booking.booking_status == 'Active'
                )
            ).all()
            # active_rows is list of end_date values
            is_booked = len(active_rows) > 0
            next_available = None
            availability_text = "Available"

            if is_booked:
                parsed_dates = []
                for ed in active_rows:
                    # active_rows entries may be scalars or single-item tuples
                    val = ed[0] if isinstance(ed, (list, tuple)) and len(ed) > 0 else ed
                    # accept datetime/date objects directly
                    if isinstance(val, datetime):
                        parsed_dates.append(val)
                        continue
                    if isinstance(val, date):
                        parsed_dates.append(datetime(val.year, val.month, val.day))
                        continue
                    # try parsing strings
                    if isinstance(val, str):
                        try:
                            parsed_dates.append(datetime.fromisoformat(val))
                            continue
                        except Exception:
                            pass
                        try:
                            parsed_dates.append(datetime.strptime(val, "%Y-%m-%d"))
                            continue
                        except Exception:
                            pass

                if parsed_dates:
                    earliest = min(parsed_dates)
                    next_available = earliest.date().isoformat()
                    availability_text = f"Booked till {next_available}"
                else:
                    next_available = None
                    availability_text = "Booked"

            results.append(RoomAvailability(
                room_id=r.room_id,
                property_id=r.property_id,
                room_number=getattr(r, 'room_number', ''),
                rent_per_month=getattr(r, 'rent_per_month', 0.0),
                is_active=getattr(r, 'is_active', True),
                is_booked=is_booked,
                next_available=next_available,
                availability_text=availability_text,
            ))

        return results
    except Exception as exc:
        tb = traceback.format_exc()
        logger.exception("list_property_rooms failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Internal server error (see server logs)\n{tb}")


@router.post("/{property_id}/bookings", response_model=BookingRead, status_code=status.HTTP_201_CREATED)
def create_booking_for_property(property_id: int, payload: BookingCreate, current_user=Depends(get_current_user), session: Session = Depends(get_rental_session)):
    try:
        # resolve customer profile
        stmt = select(Property).where(Property.property_id == property_id)
        prop = session.exec(stmt).first()
        if not prop:
            raise HTTPException(status_code=404, detail="Property not found")

        room = session.get(Room, payload.room_id)
        if not room or room.property_id != property_id:
            raise HTTPException(status_code=404, detail="Room not found for this property")

        # Enforce property verification at application layer to provide clearer errors
        # The DB also enforces this via a trigger; check here and return a friendly 403 instead of an InternalError.
        prop_verif = getattr(prop, 'verification_status', None)
        if not prop_verif or str(prop_verif).lower() != 'verified':
            raise HTTPException(status_code=403, detail=f"Cannot book room {payload.room_id}, property is not verified")

        # get customer
        from .customers import get_customer_by_user
        cust = get_customer_by_user(session, current_user.user_id)
        if not cust:
            raise HTTPException(status_code=404, detail="Customer profile not found in rental DB")

        from .booking_rules import check_date_order, find_conflict
        check_date_order(payload.start_date, payload.end_date)
        if find_conflict(session, payload.room_id, payload.start_date, payload.end_date):
            raise HTTPException(status_code=409, detail="Room is already booked for those dates")

        booking = Booking(
            customer_id=cust.customer_id,
            room_id=payload.room_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            booking_status='Active',
        )

        # avoid nested transaction errors by using explicit add/flush/commit
        session.add(booking)
        logger.debug("create_booking_for_property: after add booking=%s", getattr(booking, 'booking_id', None))
        session.flush()
        logger.debug("create_booking_for_property: after flush booking=%s", getattr(booking, 'booking_id', None))
        try:
            session.commit()
            logger.debug("create_booking_for_property: committed booking=%s", getattr(booking, 'booking_id', None))
        except IntegrityError as e:
            # rollback and translate to 409 conflict
            session.rollback()
            logger.exception("IntegrityError creating booking: %s", e)
            raise HTTPException(status_code=409, detail="Booking conflicts with existing active booking")
        session.refresh(booking)

        return BookingRead(
            booking_id=booking.booking_id,
            property_id=room.property_id if room else None,
            room_id=booking.room_id,
            room_number=room.room_number if room else "",
            customer_id=booking.customer_id,
            customer_name=cust.full_name,
            start_date=str(booking.start_date) if getattr(booking, 'start_date', None) else None,
            end_date=str(booking.end_date) if getattr(booking, 'end_date', None) else None,
            booking_status=booking.booking_status,
        )
    except HTTPException:
        raise
    except Exception as exc:
        tb = traceback.format_exc()
        logger.exception("create_booking_for_property failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Internal server error (see server logs)\n{tb}")



@router.post("/{property_id}/reviews", response_model=ReviewRead, status_code=status.HTTP_201_CREATED)
def create_review_for_property(property_id: int, payload: ReviewCreate, current_user=Depends(get_current_user), session: Session = Depends(get_rental_session)):
    try:
        # only customers (auth role 'User' in auth DB) may post reviews
        # older code expected role 'customer' but signup stores 'User' for customers — accept either
        user_role = getattr(current_user, 'role', '') or ''
        if user_role.lower() not in ('user', 'customer'):
            raise HTTPException(status_code=403, detail="Only customers may post reviews")

        # verify property exists
        prop = session.get(Property, property_id)
        if not prop:
            raise HTTPException(status_code=404, detail="Property not found")

        # get customer profile
        from .customers import get_customer_by_user
        cust = get_customer_by_user(session, current_user.user_id)
        if not cust:
            raise HTTPException(status_code=404, detail="Customer profile not found in rental DB")

        from datetime import datetime

        # ensure customer actually completed a stay at this property
        room_stmt = select(Room.room_id).where(Room.property_id == property_id)
        room_rows = session.exec(room_stmt).all()
        # `room_rows` may be a list of scalar ints or a list of single-item tuples depending on SQLModel/DB driver.
        room_ids: list[int] = []
        for row in room_rows:
            if isinstance(row, (list, tuple)) and len(row) > 0:
                room_ids.append(row[0])
            else:
                room_ids.append(row)

        # filter out any falsy values
        room_ids = [r for r in room_ids if r]
        if not room_ids:
            raise HTTPException(status_code=403, detail="Only customers who have stayed may leave reviews")

        booking_stmt = select(Booking).where(
            Booking.customer_id == cust.customer_id,
            Booking.room_id.in_(room_ids),
            Booking.booking_status != 'Cancelled',
            Booking.end_date != None,
            Booking.end_date <= datetime.utcnow(),
        ).limit(1)
        past_booking = session.exec(booking_stmt).first()
        if not past_booking:
            raise HTTPException(status_code=403, detail="Only customers who have completed a stay may leave reviews")

        db_review = Review(
            property_id=property_id,
            customer_id=cust.customer_id,
            rating=payload.rating,
            review_text=payload.review_text if hasattr(payload, 'review_text') else getattr(payload, 'text', None),
            review_date=datetime.utcnow(),
        )

        # Use explicit add/flush/commit to avoid nested transaction errors on session
        try:
            session.add(db_review)
            session.flush()
            try:
                session.commit()
            except IntegrityError as e:
                session.rollback()
                logger.exception("IntegrityError creating review: %s", e)
                raise HTTPException(status_code=400, detail="Could not create review")
        except IntegrityError as e:
            # handle any integrity issues
            logger.exception("IntegrityError creating review (outer): %s", e)
            session.rollback()
            raise HTTPException(status_code=400, detail="Could not create review")

        session.refresh(db_review)
        return db_review
    except HTTPException:
        raise
    except Exception as exc:
        tb = traceback.format_exc()
        logger.exception("create_review_for_property failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Internal server error (see server logs)\n{tb}")


@router.get("/{property_id}/reviews", response_model=List[ReviewRead])
def list_reviews_for_property(property_id: int, limit: int = 50, offset: int = 0, session: Session = Depends(get_rental_session)):
    try:
        stmt = select(Review).where(Review.property_id == property_id).offset(offset).limit(limit)
        rows = session.exec(stmt).all()
        return rows
    except Exception as exc:
        # If the DB schema is missing the `text` column (or similar), fall back to a safe select
        if isinstance(exc, ProgrammingError) or 'column review.text does not exist' in str(exc):
            try:
                q = "SELECT review_id, property_id, customer_id, rating, created_at FROM review WHERE property_id = :pid LIMIT :lim OFFSET :off"
                res = session.execute(text(q), {'pid': property_id, 'lim': limit, 'off': offset})
                rows = res.fetchall()
                results = []
                for row in rows:
                    # row may be a tuple-like
                    if isinstance(row, tuple):
                        review_id, property_id, customer_id, rating, review_date = row
                        review_text = None
                    else:
                        review_id = getattr(row, 'review_id', None)
                        property_id = getattr(row, 'property_id', None)
                        customer_id = getattr(row, 'customer_id', None)
                        rating = getattr(row, 'rating', None)
                        review_text = getattr(row, 'review_text', None)
                        review_date = getattr(row, 'review_date', None)
                    results.append(schemas.ReviewRead(
                        review_id=review_id,
                        property_id=property_id,
                        customer_id=customer_id,
                        rating=rating,
                        review_text=review_text,
                        review_date=review_date,
                    ))
                return results
            except Exception:
                tb = traceback.format_exc()
                logger.exception("list_reviews_for_property fallback failed: %s", exc)
                raise HTTPException(status_code=500, detail=f"Internal server error (see server logs)\n{tb}")

        tb = traceback.format_exc()
        logger.exception("list_reviews_for_property failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Internal server error (see server logs)\n{tb}")


@router.get("/{property_id}", response_model=PropertyDetail)
def get_property_detail(property_id: int, session: Session = Depends(get_rental_session)):
    try:
        prop = session.get(Property, property_id)
        if not prop:
            raise HTTPException(status_code=404, detail="Property not found")

        # rooms and per-room availability
        room_rows = session.exec(select(Room).where(Room.property_id == property_id)).all()
        rooms: List[RoomAvailability] = []
        for r in room_rows:
            active_rows = session.exec(select(Booking.end_date).where(Booking.room_id == r.room_id, Booking.booking_status == 'Active')).all()
            is_booked = len(active_rows) > 0
            next_available = None
            availability_text = "Available"
            if is_booked:
                parsed_dates = []
                for ed in active_rows:
                    val = ed[0] if isinstance(ed, (list, tuple)) and len(ed) > 0 else ed
                    if isinstance(val, datetime):
                        parsed_dates.append(val)
                        continue
                    if isinstance(val, date):
                        parsed_dates.append(datetime(val.year, val.month, val.day))
                        continue
                    if isinstance(val, str):
                        try:
                            parsed_dates.append(datetime.fromisoformat(val))
                            continue
                        except Exception:
                            pass
                        try:
                            parsed_dates.append(datetime.strptime(val, "%Y-%m-%d"))
                            continue
                        except Exception:
                            pass
                if parsed_dates:
                    earliest = min(parsed_dates)
                    next_available = earliest.date().isoformat()
                    availability_text = f"Booked till {next_available}"
                else:
                    availability_text = "Booked"

            rooms.append(RoomAvailability(
                room_id=r.room_id,
                property_id=r.property_id,
                room_number=getattr(r, 'room_number', ''),
                rent_per_month=getattr(r, 'rent_per_month', 0.0),
                is_active=getattr(r, 'is_active', True),
                is_booked=is_booked,
                next_available=next_available,
                availability_text=availability_text,
            ))

        # property-level availability summary
        total_rooms = len(room_rows)
        rooms_available = 0
        is_full = False
        prop_next_available = None
        prop_availability_text = None
        if total_rooms == 0:
            rooms_available = 0
            is_full = False
            prop_availability_text = "No rooms"
        else:
            room_ids = [r.room_id for r in room_rows if getattr(r, 'room_id', None) is not None]
            if not room_ids:
                rooms_available = total_rooms
                is_full = False
                prop_availability_text = f"{total_rooms} rooms available"
            else:
                active_booked_rows = session.exec(select(Booking.room_id, Booking.end_date).where(Booking.booking_status == 'Active', Booking.room_id.in_(room_ids))).all()
                booked_room_ids = set([rid for rid, _ in active_booked_rows])
                unique_booked = len(booked_room_ids)
                rooms_available = max(0, total_rooms - unique_booked)
                is_full = (rooms_available == 0)
                if rooms_available > 0:
                    prop_availability_text = f"{rooms_available} rooms available"
                else:
                    end_dates = [ed for _, ed in active_booked_rows if ed]
                    parsed_dates = []
                    for ed in end_dates:
                        if isinstance(ed, datetime):
                            parsed_dates.append(ed)
                            continue
                        if isinstance(ed, date):
                            parsed_dates.append(datetime(ed.year, ed.month, ed.day))
                            continue
                        if isinstance(ed, str):
                            try:
                                parsed_dates.append(datetime.fromisoformat(ed))
                                continue
                            except Exception:
                                pass
                            try:
                                parsed_dates.append(datetime.strptime(ed, "%Y-%m-%d"))
                                continue
                            except Exception:
                                pass
                    if parsed_dates:
                        earliest = min(parsed_dates)
                        prop_next_available = earliest.date().isoformat()
                        prop_availability_text = f"Booked till {prop_next_available}"
                    else:
                        prop_availability_text = "Fully booked"

        # reviews with reviewer name
        rev_stmt = select(Review, Customer.full_name).join(Customer, Customer.customer_id == Review.customer_id).where(Review.property_id == property_id)
        rev_rows = session.exec(rev_stmt).all()
        reviews: List[ReviewRead] = []
        for rev, reviewer_name in rev_rows:
            reviews.append(ReviewRead(
                review_id=rev.review_id,
                property_id=rev.property_id,
                customer_id=rev.customer_id,
                rating=rev.rating,
                review_text=getattr(rev, 'review_text', None),
                review_date=getattr(rev, 'review_date', None),
                reviewer_name=reviewer_name,
            ))

        result = PropertyDetail(
            property_id=prop.property_id,
            owner_id=prop.owner_id,
            property_description=prop.property_description,
            room_description=prop.room_description,
            property_type=prop.property_type,
            city=prop.city,
            address=prop.address,
            google_maps_link=prop.google_maps_link,
            verification_status=prop.verification_status,
            average_rating=prop.average_rating,
            is_full=is_full,
            rooms_available=rooms_available,
            next_available=prop_next_available,
            availability_text=prop_availability_text,
            rooms=rooms,
            reviews=reviews,
        )

        return result
    except HTTPException:
        raise
    except Exception as exc:
        tb = traceback.format_exc()
        logger.exception("get_property_detail failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Internal server error (see server logs)\n{tb}")
