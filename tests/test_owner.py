"""/owner/*: an owner manages their own properties, rooms and bookings, and nobody else's."""
import pytest

NEW_PROPERTY = {
    "property_description": "Lake view",
    "room_description": "Airy",
    "property_type": "Guest House",
    "city": "Goa",
    "address": "3 Beach Rd",
    "number_of_rooms": 3,
    "rent_per_month": 12000,
}


class TestCreateProperty:
    def test_creates_property_and_rooms(self, client, as_user):
        res = client.post("/owner/properties", headers=as_user("owner"), json=NEW_PROPERTY)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["city"] == "Goa"
        assert body["verification_status"] == "Pending"  # must be approved by an admin first
        assert body["average_rent"] == 12000.0
        pid = body["property_id"]
        rooms = client.get(f"/owner/properties/{pid}/rooms", headers=as_user("owner")).json()
        assert [r["room_number"] for r in rooms] == ["R1", "R2", "R3"]

    def test_missing_required_field_is_422(self, client, as_user):
        bad = {k: v for k, v in NEW_PROPERTY.items() if k != "city"}
        assert client.post("/owner/properties", headers=as_user("owner"), json=bad).status_code == 422

    def test_property_type_defaults_to_other(self, client, as_user):
        body = {k: v for k, v in NEW_PROPERTY.items() if k != "property_type"}
        assert client.post("/owner/properties", headers=as_user("owner"), json=body).json()["property_type"] == "Other"

    def test_owner_login_without_customer_profile_is_404(self, client, db, as_user):
        from sqlmodel import Session
        from app.models import UserAuth

        with Session(db.auth_engine) as s:
            s.add(UserAuth(user_id=77, email="lonely@x.com", password_hash="-", role="Owner", verification_status="Verified"))
            s.commit()
        from app.auth import create_access_token
        h = {"Authorization": "Bearer " + create_access_token({"sub": "77", "role": "Owner"})}
        assert client.post("/owner/properties", headers=h, json=NEW_PROPERTY).status_code == 404


class TestMyProperties:
    def test_owner_without_owner_record_is_403_not_500(self, client, db):
        # A user whose token says Owner, with a customer profile but no owner row.
        from sqlmodel import Session
        from app.auth import create_access_token
        from app.models import Customer, UserAuth

        with Session(db.auth_engine) as a, Session(db.rental_engine) as r:
            a.add(UserAuth(user_id=88, email="half@x.com", password_hash="-", role="Owner", verification_status="Verified"))
            a.commit()
            r.add(Customer(user_id=88, full_name="Half", email="half@x.com"))
            r.commit()
        h = {"Authorization": "Bearer " + create_access_token({"sub": "88", "role": "Owner"})}
        assert client.get("/owner/properties", headers=h).status_code == 403
        assert client.post("/owner/properties", headers=h, json=NEW_PROPERTY).status_code == 403

    def test_lists_only_my_properties(self, client, as_user, db):
        rows = client.get("/owner/properties", headers=as_user("owner")).json()
        assert [r["property_id"] for r in rows] == [db.prop_id]

    def test_availability_summary(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id)
        [row] = client.get("/owner/properties", headers=as_user("owner")).json()
        assert row["rooms_available"] == 1
        assert row["is_full"] is False
        assert row["availability_text"] == "1 rooms available"
        assert row["average_rent"] == 15000.0

    def test_fully_booked_shows_earliest_end_date(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id, end="2026-05-01")
        add_booking("bob", db.room2_id, end="2026-03-15")
        [row] = client.get("/owner/properties", headers=as_user("owner")).json()
        assert row["is_full"] is True
        assert row["next_available"] == "2026-03-15"
        assert row["availability_text"] == "Booked till 2026-03-15"


class TestRooms:
    def test_list_rooms_with_availability(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id, end="2026-04-01")
        rows = {r["room_number"]: r for r in client.get(f"/owner/properties/{db.prop_id}/rooms", headers=as_user("owner")).json()}
        assert rows["R1"]["is_booked"] is True
        assert rows["R1"]["availability_text"] == "Booked till 2026-04-01"
        assert rows["R2"]["is_booked"] is False
        assert rows["R2"]["availability_text"] == "Available"

    def test_cannot_list_rooms_of_someone_elses_property(self, client, as_user, db):
        assert client.get(f"/owner/properties/{db.prop2_id}/rooms", headers=as_user("owner")).status_code == 404

    def test_add_room_autonumbers(self, client, as_user, db):
        res = client.post(f"/owner/properties/{db.prop_id}/rooms", headers=as_user("owner"), json={"rent_per_month": 9000})
        assert res.status_code == 201
        assert res.json()["room_number"] == "R3"  # property already has R1, R2
        assert res.json()["rent_per_month"] == 9000

    def test_add_room_with_explicit_number(self, client, as_user, db):
        res = client.post(f"/owner/properties/{db.prop_id}/rooms", headers=as_user("owner"), json={"room_number": "Penthouse"})
        assert res.json()["room_number"] == "Penthouse"

    def test_cannot_add_room_to_someone_elses_property(self, client, as_user, db):
        assert client.post(f"/owner/properties/{db.prop2_id}/rooms", headers=as_user("owner"), json={}).status_code == 404

    def test_update_room(self, client, as_user, db):
        res = client.put(f"/owner/properties/{db.prop_id}/rooms/{db.room1_id}", headers=as_user("owner"),
                         json={"rent_per_month": 11000, "is_active": False})
        assert res.status_code == 200
        assert res.json()["rent_per_month"] == 11000
        assert res.json()["is_active"] is False
        assert res.json()["room_number"] == "R1"  # unchanged

    def test_cannot_update_room_of_someone_elses_property(self, client, as_user, db):
        res = client.put(f"/owner/properties/{db.prop2_id}/rooms/{db.room3_id}", headers=as_user("owner"), json={"rent_per_month": 1})
        assert res.status_code == 404

    def test_room_must_belong_to_the_property_in_the_url(self, client, as_user, db):
        # room3 belongs to prop2, not prop
        res = client.put(f"/owner/properties/{db.prop_id}/rooms/{db.room3_id}", headers=as_user("owner"), json={"rent_per_month": 1})
        assert res.status_code == 404


class TestOwnerBookings:
    def test_sees_bookings_of_own_properties_only(self, client, as_user, db, add_booking):
        mine = add_booking("alice", db.room1_id)
        add_booking("bob", db.room3_id)  # belongs to owner2
        rows = client.get("/owner/bookings", headers=as_user("owner")).json()
        assert [r["booking_id"] for r in rows] == [mine]
        assert rows[0]["customer_name"] == "Alice"

    def test_no_properties_with_bookings_gives_empty_list(self, client, as_user):
        assert client.get("/owner/bookings", headers=as_user("owner")).json() == []

    def test_active_vs_completed(self, client, as_user, db, add_booking):
        active = add_booking("alice", db.room1_id, status="Active")
        done = add_booking("bob", db.room2_id, status="Completed")
        a = client.get("/owner/bookings/active", headers=as_user("owner")).json()
        c = client.get("/owner/bookings/completed", headers=as_user("owner")).json()
        assert [b["booking_id"] for b in a] == [active]
        assert [b["booking_id"] for b in c] == [done]

    def test_bookings_of_one_property(self, client, as_user, db, add_booking):
        mine = add_booking("alice", db.room1_id)
        rows = client.get(f"/owner/properties/{db.prop_id}/bookings", headers=as_user("owner")).json()
        assert [b["booking_id"] for b in rows] == [mine]

    def test_cannot_see_bookings_of_someone_elses_property(self, client, as_user, db, add_booking):
        add_booking("bob", db.room3_id)
        assert client.get(f"/owner/properties/{db.prop2_id}/bookings", headers=as_user("owner")).status_code == 404
