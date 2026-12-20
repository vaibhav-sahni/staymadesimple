"""Who may call what: the 401 / 403 matrix across every protected endpoint.

This is the most valuable security test in the project: one table of
(method, url, which roles are allowed). A new endpoint without a role check,
or a role check that is too loose, shows up here.
"""
import pytest

# (method, path, role allowed to call it). Bodies are irrelevant: the role check
# runs before validation of anything the endpoint does with the body.
ADMIN = [
    ("GET", "/admin/properties"),
    ("GET", "/admin/properties/unverified"),
    ("PUT", "/admin/properties/1/verify"),
    ("DELETE", "/admin/properties/1"),
    ("GET", "/admin/owners"),
    ("GET", "/admin/owners/unverified"),
    ("PUT", "/admin/owners/1/verify"),
    ("DELETE", "/admin/owners/1"),
    ("GET", "/admin/bookings"),
]
OWNER = [
    ("POST", "/owner/properties"),
    ("GET", "/owner/properties"),
    ("GET", "/owner/properties/1/rooms"),
    ("POST", "/owner/properties/1/rooms"),
    ("PUT", "/owner/properties/1/rooms/1"),
    ("GET", "/owner/bookings"),
    ("GET", "/owner/bookings/active"),
    ("GET", "/owner/bookings/completed"),
    ("GET", "/owner/properties/1/bookings"),
    ("GET", "/owner/properties/1/bookings/active"),
    ("GET", "/owner/properties/1/bookings/completed"),
]
LOGGED_IN = [
    ("GET", "/me"),
    ("GET", "/customer/mybookings"),
    ("GET", "/customer/mybookings/1"),
    ("PUT", "/customer/mybookings/1"),
    ("DELETE", "/customer/mybookings/1"),
    ("POST", "/properties/1/bookings"),
    ("POST", "/properties/1/reviews"),
]


@pytest.mark.parametrize("method,path", ADMIN + OWNER + LOGGED_IN)
def test_no_token_is_401(client, method, path):
    assert client.request(method, path, json={}).status_code == 401


@pytest.mark.parametrize("method,path", ADMIN)
@pytest.mark.parametrize("role", ["owner", "alice"])
def test_admin_endpoints_reject_non_admins(client, as_user, method, path, role):
    assert client.request(method, path, headers=as_user(role), json={}).status_code == 403


@pytest.mark.parametrize("method,path", OWNER)
@pytest.mark.parametrize("role", ["admin", "alice"])
def test_owner_endpoints_reject_non_owners(client, as_user, method, path, role):
    assert client.request(method, path, headers=as_user(role), json={}).status_code == 403


def test_token_for_deleted_user_is_rejected(client, as_user, db):
    from sqlmodel import Session
    from app.models import UserAuth

    headers = as_user("alice")
    with Session(db.auth_engine) as s:
        s.delete(s.get(UserAuth, db.users["alice"]["id"]))
        s.commit()
    assert client.get("/me", headers=headers).status_code == 401


def test_token_role_must_match_database_role(client, db):
    """A token that *claims* to be Admin is useless if the DB says the user is a User."""
    from app.auth import create_access_token

    forged = create_access_token({"sub": str(db.users["alice"]["id"]), "role": "Admin"})
    res = client.get("/admin/properties", headers={"Authorization": f"Bearer {forged}"})
    assert res.status_code == 403
