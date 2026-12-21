"""Sign up -> log in -> /me, end to end against the in-memory databases."""
import pytest
from sqlmodel import Session, select

from app.models import Customer, Owner, UserAuth

NEW_USER = {"email": "new@x.com", "password": "S3cret!pass", "full_name": "New Person", "role": "User"}


def test_signup_returns_a_working_token(client):
    res = client.post("/signup", json=NEW_USER)
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    me = client.get("/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["email"] == "new@x.com"
    assert me["role"] == "User"
    assert me["full_name"] == "New Person"


def test_password_is_stored_hashed_not_plain(client, db):
    client.post("/signup", json=NEW_USER)
    with Session(db.auth_engine) as s:
        user = s.exec(select(UserAuth).where(UserAuth.email == "new@x.com")).first()
    assert user.password_hash != NEW_USER["password"]
    assert user.password_hash.startswith("pbkdf2$")
    assert user.verification_status == "Pending"


def test_can_log_in_after_signup(client):
    client.post("/signup", json=NEW_USER)
    res = client.post("/login", json={"email": "new@x.com", "password": "S3cret!pass"})
    assert res.status_code == 200
    assert client.post("/login", json={"email": "new@x.com", "password": "wrong"}).status_code == 401


def test_signup_creates_a_customer_profile(client, db):
    client.post("/signup", json=NEW_USER)
    with Session(db.rental_engine) as s:
        cust = s.exec(select(Customer).where(Customer.email == "new@x.com")).first()
        assert cust is not None and cust.full_name == "New Person"
        assert s.exec(select(Owner).where(Owner.customer_id == cust.customer_id)).first() is None


def test_owner_signup_also_creates_an_owner_record(client, db):
    assert client.post("/signup", json={**NEW_USER, "role": "owner"}).status_code == 201  # role is case-insensitive
    with Session(db.rental_engine) as s:
        cust = s.exec(select(Customer).where(Customer.email == "new@x.com")).first()
        owner = s.exec(select(Owner).where(Owner.customer_id == cust.customer_id)).first()
    assert owner is not None
    assert owner.verification_status == "Pending"  # an admin must approve new owners


def test_new_owner_can_create_a_property_straight_away(client):
    token = client.post("/signup", json={**NEW_USER, "role": "Owner"}).json()["access_token"]
    body = {"property_description": "d", "room_description": "r", "city": "Goa", "address": "a",
            "number_of_rooms": 1, "rent_per_month": 100}
    res = client.post("/owner/properties", json=body, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, res.text


def test_duplicate_email_is_rejected(client):
    assert client.post("/signup", json=NEW_USER).status_code == 201
    res = client.post("/signup", json={**NEW_USER, "full_name": "Someone Else"})
    assert res.status_code == 400
    assert "already exists" in res.json()["detail"]


@pytest.mark.parametrize("role", ["Admin", "admin", "ADMIN"])
def test_cannot_self_register_as_admin(client, db, role):
    res = client.post("/signup", json={**NEW_USER, "role": role})
    assert res.status_code == 403
    # ...and no account was created as a side effect
    with Session(db.auth_engine) as s:
        assert s.exec(select(UserAuth).where(UserAuth.email == "new@x.com")).first() is None
    assert client.post("/login", json={"email": "new@x.com", "password": NEW_USER["password"]}).status_code == 401


def test_unknown_role_is_still_400(client):
    assert client.post("/signup", json={**NEW_USER, "role": "Hacker"}).status_code == 400
