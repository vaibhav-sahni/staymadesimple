"""/admin/*: verification workflow, deletion, booking search."""
import pytest


class TestProperties:
    def test_list_all_properties(self, client, as_user, db):
        res = client.get("/admin/properties", headers=as_user("admin"))
        assert res.status_code == 200
        assert {p["property_id"] for p in res.json()} == {db.prop_id, db.prop2_id}

    def test_list_includes_average_rent_of_active_rooms(self, client, as_user, db):
        rows = {p["property_id"]: p for p in client.get("/admin/properties", headers=as_user("admin")).json()}
        assert rows[db.prop_id]["average_rent"] == 15000.0  # (10000 + 20000) / 2

    @pytest.mark.xfail(strict=True, reason="BUG: response_model=PropertyRead drops owner_name/owner_email that the endpoint builds")
    def test_unverified_lists_only_pending_with_owner_details(self, client, as_user, db):
        res = client.get("/admin/properties/unverified", headers=as_user("admin"))
        assert res.status_code == 200
        [row] = res.json()
        assert row["property_id"] == db.prop2_id
        assert row["owner_name"] == "Owner2"
        assert row["owner_email"] == "owner2@x.com"

    def test_verify_property(self, client, as_user, db):
        res = client.put(f"/admin/properties/{db.prop2_id}/verify?status=Verified", headers=as_user("admin"))
        assert res.status_code == 200
        assert res.json() == {"property_id": db.prop2_id, "verification_status": "Verified"}
        assert client.get("/admin/properties/unverified", headers=as_user("admin")).json() == []

    def test_verify_defaults_to_verified(self, client, as_user, db):
        res = client.put(f"/admin/properties/{db.prop2_id}/verify", headers=as_user("admin"))
        assert res.json()["verification_status"] == "Verified"

    def test_reject_property(self, client, as_user, db):
        res = client.put(f"/admin/properties/{db.prop2_id}/verify?status=Rejected", headers=as_user("admin"))
        assert res.json()["verification_status"] == "Rejected"

    def test_verify_with_invalid_status_is_400(self, client, as_user, db):
        res = client.put(f"/admin/properties/{db.prop_id}/verify?status=Banana", headers=as_user("admin"))
        assert res.status_code == 400

    def test_verify_missing_property_is_404(self, client, as_user):
        assert client.put("/admin/properties/9999/verify", headers=as_user("admin")).status_code == 404

    def test_delete_property(self, client, as_user, db):
        assert client.delete(f"/admin/properties/{db.prop2_id}", headers=as_user("admin")).status_code == 204
        ids = {p["property_id"] for p in client.get("/admin/properties", headers=as_user("admin")).json()}
        assert ids == {db.prop_id}

    def test_delete_missing_property_is_404(self, client, as_user):
        assert client.delete("/admin/properties/9999", headers=as_user("admin")).status_code == 404


class TestOwners:
    def test_list_owners_includes_name_and_email(self, client, as_user, db):
        rows = {o["owner_id"]: o for o in client.get("/admin/owners", headers=as_user("admin")).json()}
        assert rows[db.owner_id]["name"] == "Owner"
        assert rows[db.owner_id]["email"] == "owner@x.com"

    def test_unverified_owners(self, client, as_user, db):
        [row] = client.get("/admin/owners/unverified", headers=as_user("admin")).json()
        assert row["owner_id"] == db.owner2_id

    def test_verify_owner(self, client, as_user, db):
        res = client.put(f"/admin/owners/{db.owner2_id}/verify", headers=as_user("admin"))
        assert res.status_code == 200
        assert client.get("/admin/owners/unverified", headers=as_user("admin")).json() == []

    def test_verify_owner_invalid_status_is_400(self, client, as_user, db):
        assert client.put(f"/admin/owners/{db.owner_id}/verify?status=x", headers=as_user("admin")).status_code == 400

    def test_verify_missing_owner_is_404(self, client, as_user):
        assert client.put("/admin/owners/9999/verify", headers=as_user("admin")).status_code == 404

    def test_delete_owner_also_removes_their_login(self, client, as_user, db):
        from sqlmodel import Session
        from app.models import UserAuth

        res = client.delete(f"/admin/owners/{db.owner2_id}", headers=as_user("admin"))
        assert res.status_code == 204
        with Session(db.auth_engine) as s:
            assert s.get(UserAuth, db.users["owner2"]["id"]) is None

    def test_delete_missing_owner_is_404(self, client, as_user):
        assert client.delete("/admin/owners/9999", headers=as_user("admin")).status_code == 404


class TestBookingSearch:
    def test_lists_all_bookings(self, client, as_user, db, add_booking):
        b1 = add_booking("alice", db.room1_id)
        b2 = add_booking("bob", db.room3_id)
        ids = {b["booking_id"] for b in client.get("/admin/bookings", headers=as_user("admin")).json()}
        assert ids == {b1, b2}

    def test_filter_by_property(self, client, as_user, db, add_booking):
        b1 = add_booking("alice", db.room1_id)
        add_booking("bob", db.room3_id)
        rows = client.get(f"/admin/bookings?property_id={db.prop_id}", headers=as_user("admin")).json()
        assert [r["booking_id"] for r in rows] == [b1]

    def test_filter_by_customer(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id)
        b2 = add_booking("bob", db.room2_id)
        rows = client.get(f"/admin/bookings?customer_id={db.cust['bob']}", headers=as_user("admin")).json()
        assert [r["booking_id"] for r in rows] == [b2]

    def test_filter_by_owner(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id)
        b2 = add_booking("bob", db.room3_id)
        rows = client.get(f"/admin/bookings?owner_id={db.owner2_id}", headers=as_user("admin")).json()
        assert [r["booking_id"] for r in rows] == [b2]

    def test_filter_by_start_date_range(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id, start="2026-01-01", end="2026-02-01")
        b2 = add_booking("bob", db.room2_id, start="2026-06-01", end="2026-07-01")
        rows = client.get("/admin/bookings?start_date_from=2026-05-01", headers=as_user("admin")).json()
        assert [r["booking_id"] for r in rows] == [b2]

    def test_bad_date_is_422(self, client, as_user):
        assert client.get("/admin/bookings?start_date_from=nope", headers=as_user("admin")).status_code == 422
