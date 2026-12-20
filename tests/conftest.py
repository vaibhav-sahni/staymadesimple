"""Shared test setup.

The app reads its settings from environment variables when it is imported,
so we set safe fake values *before* anything imports `app`. No real database
is needed: create_engine() does not connect until the first query.
"""
import os

os.environ.setdefault("AUTH_DATABASE_URL", "postgresql://test:test@localhost/auth_test")
os.environ.setdefault("RENTAL_DATABASE_URL", "postgresql://test:test@localhost/rental_test")
os.environ.setdefault("SECRET_KEY", "test-secret-key")

import pytest
from fastapi.testclient import TestClient

from app.auth import get_password_hash
from app.db import get_auth_session
from app.main import app
from app.models import UserAuth


class FakeResult:
    def __init__(self, row):
        self._row = row

    def first(self):
        return self._row


class FakeSession:
    """Stands in for a database session: every query returns `row`."""

    def __init__(self, row=None):
        self.row = row

    def exec(self, _statement):
        return FakeResult(self.row)


@pytest.fixture
def make_client():
    """Build a TestClient whose auth database returns `row` (a user, or None)."""

    def _make(row=None):
        app.dependency_overrides[get_auth_session] = lambda: FakeSession(row)
        # Not used as a context manager, so startup tasks do not run.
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
