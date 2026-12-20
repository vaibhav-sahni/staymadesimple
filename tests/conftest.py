"""Shared test setup.

The app reads its settings from environment variables when imported, so we set
safe fake values *before* importing `app`.

Two fixtures matter:

* `make_client(row)` : the old fake-session client, for tests of the auth layer
  alone (no tables needed).
* `db` / `client`    : two real in-memory SQLite databases (auth + rental) created
  from the same SQLModel models the app uses. Queries, joins and role checks
  therefore run for real. SQLite differs from Postgres in a few places (no
  ILIKE, no daterange, no DB triggers); tests that need those are marked.
"""
import os

os.environ.setdefault("AUTH_DATABASE_URL", "postgresql://test:test@localhost/auth_test")
os.environ.setdefault("RENTAL_DATABASE_URL", "postgresql://test:test@localhost/rental_test")
os.environ.setdefault("SECRET_KEY", "test-secret-key")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.auth import create_access_token, get_password_hash
from app.db import get_auth_session, get_rental_session
from app.main import app
from app.models import Booking, Customer, Owner, Property, Review, Room, UserAuth


# --------------------------------------------------------------------------
# Old-style fake session (used by tests/test_api.py)
# --------------------------------------------------------------------------
class FakeResult:
    def __init__(self, row):
        self._row = row

    def first(self):
        return self._row


class FakeSession:
    def __init__(self, row=None):
        self.row = row

    def exec(self, _statement):
        return FakeResult(self.row)


@pytest.fixture
def make_client():
    def _make(row=None):
        app.dependency_overrides[get_auth_session] = lambda: FakeSession(row)
        return TestClient(app)

    yield _make
    app.dependency_overrides.clear()


@pytest.fixture
def alice():
    return UserAuth(
        user_id=1002,
        email="alice@example.com",
        password_hash=get_password_hash("correct-password"),
        role="User",
        verification_status="Verified",
    )


# --------------------------------------------------------------------------
# Real in-memory databases
# --------------------------------------------------------------------------
def _memory_engine():
    # StaticPool + check_same_thread=False: every connection shares ONE in-memory DB,
    # which is needed because FastAPI runs sync endpoints in worker threads.
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


class World:
    """Handle on the seeded data, so tests can refer to people by name."""


@pytest.fixture
def db():
    auth_engine, rental_engine = _memory_engine(), _memory_engine()
    SQLModel.metadata.create_all(auth_engine, tables=[UserAuth.__table__])
    # The real schema declares `email TEXT NOT NULL UNIQUE`; the SQLModel class does not,
    # so mirror it here (the app relies on this constraint to reject duplicate sign-ups).
    with auth_engine.begin() as conn:
        conn.exec_driver_sql("CREATE UNIQUE INDEX ux_users_auth_email ON users_auth(email)")
    SQLModel.metadata.create_all(
        rental_engine,
        tables=[t for t in SQLModel.metadata.sorted_tables if t.name != "users_auth"],
    )

    def auth_session():
        with Session(auth_engine) as s:
            yield s

    def rental_session():
        with Session(rental_engine) as s:
            yield s

    app.dependency_overrides[get_auth_session] = auth_session
    app.dependency_overrides[get_rental_session] = rental_session

    w = World()
    w.auth_engine, w.rental_engine = auth_engine, rental_engine

    with Session(auth_engine) as a, Session(rental_engine) as r:
        users = {
            "admin": UserAuth(user_id=1, email="admin@x.com", password_hash="-", role="Admin", verification_status="Verified"),
            "owner": UserAuth(user_id=2, email="owner@x.com", password_hash="-", role="Owner", verification_status="Verified"),
            "owner2": UserAuth(user_id=3, email="owner2@x.com", password_hash="-", role="Owner", verification_status="Verified"),
            "alice": UserAuth(user_id=4, email="alice@x.com", password_hash="-", role="User", verification_status="Verified"),
            "bob": UserAuth(user_id=5, email="bob@x.com", password_hash="-", role="User", verification_status="Verified"),
        }
        a.add_all(users.values())
        a.commit()

        custs = {
            name: Customer(user_id=u.user_id, full_name=name.title(), email=u.email)
            for name, u in users.items()
            if name != "admin"
        }
        r.add_all(custs.values())
        r.commit()
        for c in custs.values():
            r.refresh(c)

        w.owner_rec = Owner(customer_id=custs["owner"].customer_id, verification_status="Verified")
        w.owner2_rec = Owner(customer_id=custs["owner2"].customer_id, verification_status="Pending")
        r.add_all([w.owner_rec, w.owner2_rec])
        r.commit()
        r.refresh(w.owner_rec)
        r.refresh(w.owner2_rec)

        # owner's verified property (2 rooms) and owner2's pending property (1 room)
        w.prop = Property(owner_id=w.owner_rec.owner_id, property_description="Sunny guest house",
                          room_description="Clean rooms", property_type="Guest House", city="Mumbai",
                          address="1 Main St", verification_status="Verified", average_rating=4.5)
        w.prop2 = Property(owner_id=w.owner2_rec.owner_id, property_description="Pending PG",
                           room_description="Basic", property_type="Boys PG", city="Pune",
                           address="2 Side St", verification_status="Pending")
        r.add_all([w.prop, w.prop2])
        r.commit()
        r.refresh(w.prop)
        r.refresh(w.prop2)

        w.room1 = Room(property_id=w.prop.property_id, room_number="R1", rent_per_month=10000)
        w.room2 = Room(property_id=w.prop.property_id, room_number="R2", rent_per_month=20000)
        w.room3 = Room(property_id=w.prop2.property_id, room_number="R1", rent_per_month=5000)
        r.add_all([w.room1, w.room2, w.room3])
        r.commit()
        for x in (w.room1, w.room2, w.room3):
            r.refresh(x)

        w.users = {k: {"id": v.user_id, "role": v.role} for k, v in users.items()}
        w.cust = {k: v.customer_id for k, v in custs.items()}
        w.prop_id, w.prop2_id = w.prop.property_id, w.prop2.property_id
        w.room1_id, w.room2_id, w.room3_id = w.room1.room_id, w.room2.room_id, w.room3.room_id
        w.owner_id = w.owner_rec.owner_id
        w.owner2_id = w.owner2_rec.owner_id

    yield w
    app.dependency_overrides.clear()


@pytest.fixture
def client(db):
    return TestClient(app)


@pytest.fixture
def as_user(db):
    """Headers that authenticate as one of: admin, owner, owner2, alice, bob."""

    def _headers(name):
        u = db.users[name]
        token = create_access_token({"sub": str(u["id"]), "role": u["role"]})
        return {"Authorization": f"Bearer {token}"}

    return _headers


@pytest.fixture
def add_booking(db):
    def _add(customer, room_id, start="2026-01-01", end="2026-02-01", status="Active"):
        with Session(db.rental_engine) as s:
            b = Booking(customer_id=db.cust[customer], room_id=room_id,
                        start_date=start, end_date=end, booking_status=status)
            s.add(b)
            s.commit()
            s.refresh(b)
            return b.booking_id

    return _add
