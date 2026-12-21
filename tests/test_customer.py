"""/customer/mybookings: a customer may only see and change their OWN bookings."""
import pytest


class TestListAndGet:
    def test_lists_only_my_bookings(self, client, as_user, db, add_booking):
        mine = add_booking("alice", db.room1_id)
        add_booking("bob", db.room2_id)
        rows = client.get("/customer/mybookings", headers=as_user("alice")).json()
        assert [r["booking_id"] for r in rows] == [mine]

    def test_booking_has_room_and_customer_details(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id)
        [row] = client.get("/customer/mybookings", headers=as_user("alice")).json()
        assert row["room_number"] == "R1"
        assert row["property_id"] == db.prop_id
        assert row["customer_name"] == "Alice"
        assert row["booking_status"] == "Active"

    def test_filter_by_status(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id, status="Active")
        done = add_booking("alice", db.room2_id, status="Completed")
        rows = client.get("/customer/mybookings?status=Completed", headers=as_user("alice")).json()
        assert [r["booking_id"] for r in rows] == [done]

    def test_no_bookings_gives_empty_list(self, client, as_user):
        assert client.get("/customer/mybookings", headers=as_user("alice")).json() == []

    def test_get_one_of_mine(self, client, as_user, db, add_booking):
        bid = add_booking("alice", db.room1_id)
        res = client.get(f"/customer/mybookings/{bid}", headers=as_user("alice"))
        assert res.status_code == 200
        assert res.json()["booking_id"] == bid

    def test_cannot_see_someone_elses_booking(self, client, as_user, db, add_booking):
        bobs = add_booking("bob", db.room1_id)
        assert client.get(f"/customer/mybookings/{bobs}", headers=as_user("alice")).status_code == 404

    def test_missing_booking_is_404(self, client, as_user):
        assert client.get("/customer/mybookings/9999", headers=as_user("alice")).status_code == 404

    def test_user_without_customer_profile_is_404(self, client, as_user, db):
        # The admin has a login but no customer row in the rental DB.
        assert client.get("/customer/mybookings", headers=as_user("admin")).status_code == 404


class TestUpdate:
    def test_update_dates(self, client, as_user, db, add_booking):
        bid = add_booking("alice", db.room1_id)
        res = client.put(f"/customer/mybookings/{bid}", headers=as_user("alice"),
                         json={"end_date": "2026-03-01"})
        assert res.status_code == 200
        assert res.json()["end_date"] == "2026-03-01"
        assert res.json()["start_date"] == "2026-01-01"  # untouched

    def test_end_before_start_is_rejected(self, client, as_user, db, add_booking):
        bid = add_booking("alice", db.room1_id)
        res = client.put(f"/customer/mybookings/{bid}", headers=as_user("alice"), json={"end_date": "2025-12-01"})
        assert res.status_code == 422

    def test_cannot_extend_into_another_guests_stay(self, client, as_user, db, add_booking):
        bid = add_booking("alice", db.room1_id, start="2026-01-01", end="2026-02-01")
        add_booking("bob", db.room1_id, start="2026-02-10", end="2026-03-01")
        res = client.put(f"/customer/mybookings/{bid}", headers=as_user("alice"), json={"end_date": "2026-02-15"})
        assert res.status_code == 409

    def test_can_shorten_own_stay(self, client, as_user, db, add_booking):
        bid = add_booking("alice", db.room1_id, start="2026-01-01", end="2026-02-01")
        res = client.put(f"/customer/mybookings/{bid}", headers=as_user("alice"), json={"end_date": "2026-01-20"})
        assert res.status_code == 200  # a booking never conflicts with itself

    def test_cannot_update_someone_elses_booking(self, client, as_user, db, add_booking):
        bobs = add_booking("bob", db.room1_id)
        res = client.put(f"/customer/mybookings/{bobs}", headers=as_user("alice"), json={"end_date": "2030-01-01"})
        assert res.status_code == 404
        assert client.get(f"/customer/mybookings/{bobs}", headers=as_user("bob")).json()["end_date"] == "2026-02-01"


class TestCancel:
    def test_cancel_my_booking(self, client, as_user, db, add_booking):
        bid = add_booking("alice", db.room1_id)
        assert client.delete(f"/customer/mybookings/{bid}", headers=as_user("alice")).status_code == 204
        got = client.get(f"/customer/mybookings/{bid}", headers=as_user("alice")).json()
        assert got["booking_status"] == "Cancelled"

    def test_cannot_cancel_someone_elses_booking(self, client, as_user, db, add_booking):
        bobs = add_booking("bob", db.room1_id)
        assert client.delete(f"/customer/mybookings/{bobs}", headers=as_user("alice")).status_code == 404
        # and it was left untouched
        assert client.get(f"/customer/mybookings/{bobs}", headers=as_user("bob")).json()["booking_status"] == "Active"

    def test_cancelled_booking_frees_up_the_room(self, client, as_user, db, add_booking):
        bid = add_booking("alice", db.room1_id)
        client.delete(f"/customer/mybookings/{bid}", headers=as_user("alice"))
        rooms = {r["room_number"]: r for r in client.get(f"/properties/{db.prop_id}/rooms").json()}
        assert rooms["R1"]["is_booked"] is False

    def test_cancel_missing_booking_is_404(self, client, as_user):
        assert client.delete("/customer/mybookings/9999", headers=as_user("alice")).status_code == 404
