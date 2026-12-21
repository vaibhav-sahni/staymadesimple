"""/properties: public browsing (no login), plus booking and reviewing (login needed)."""
import pytest


class TestSearch:
    def test_is_public_and_lists_everything(self, client, db):
        res = client.get("/properties")
        assert res.status_code == 200
        assert {p["property_id"] for p in res.json()} == {db.prop_id, db.prop2_id}

    def test_filter_by_city(self, client, db):
        rows = client.get("/properties?city=Pune").json()
        assert [p["property_id"] for p in rows] == [db.prop2_id]

    def test_text_search_is_case_insensitive(self, client, db):
        rows = client.get("/properties?q=SUNNY").json()
        assert [p["property_id"] for p in rows] == [db.prop_id]

    def test_filter_by_property_type(self, client, db):
        rows = client.get("/properties?property_type=Boys PG").json()
        assert [p["property_id"] for p in rows] == [db.prop2_id]

    def test_invalid_property_type_is_400(self, client):
        res = client.get("/properties?property_type=Castle")
        assert res.status_code == 400
        assert "Guest House" in res.json()["detail"]  # tells the caller what IS allowed

    def test_filter_by_min_rating(self, client, db):
        rows = client.get("/properties?min_rating=4").json()
        assert [p["property_id"] for p in rows] == [db.prop_id]

    def test_min_rating_zero_includes_unrated(self, client, db):
        assert len(client.get("/properties?min_rating=0").json()) == 2

    def test_filter_by_price_uses_average_rent(self, client, db):
        # prop averages 15000, prop2 averages 5000
        assert [p["property_id"] for p in client.get("/properties?max_price=6000").json()] == [db.prop2_id]
        assert [p["property_id"] for p in client.get("/properties?min_price=10000").json()] == [db.prop_id]

    def test_available_now_filter(self, client, db):
        assert len(client.get("/properties?available=true").json()) == 2

    def test_sort_by_city(self, client, db):
        rows = client.get("/properties?sort=city_asc").json()
        assert [p["city"] for p in rows] == ["Mumbai", "Pune"]
        rows = client.get("/properties?sort=city_desc").json()
        assert [p["city"] for p in rows] == ["Pune", "Mumbai"]

    def test_unknown_sort_is_ignored(self, client):
        assert client.get("/properties?sort=DROP TABLE").status_code == 200

    def test_pagination(self, client):
        assert len(client.get("/properties?limit=1").json()) == 1
        assert len(client.get("/properties?limit=1&offset=1").json()) == 1
        assert client.get("/properties?limit=1&offset=5").json() == []

    def test_date_range_needs_both_dates(self, client):
        # Rejected before any Postgres-only SQL is built, so it is testable on SQLite.
        assert client.get("/properties?available_from=2026-01-01").status_code == 400

    def test_availability_summary_counts_rooms(self, client, db, add_booking):
        add_booking("alice", db.room1_id)
        row = next(p for p in client.get("/properties").json() if p["property_id"] == db.prop_id)
        assert row["rooms_available"] == 1
        assert row["is_full"] is False
        assert row["average_rent"] == 15000.0


class TestDetail:
    def test_property_detail_with_rooms(self, client, db):
        res = client.get(f"/properties/{db.prop_id}")
        assert res.status_code == 200
        body = res.json()
        assert body["city"] == "Mumbai"
        assert [r["room_number"] for r in body["rooms"]] == ["R1", "R2"]
        assert body["rooms_available"] == 2
        assert body["reviews"] == []

    def test_fully_booked_detail(self, client, db, add_booking):
        add_booking("alice", db.room1_id, end="2026-06-01")
        add_booking("bob", db.room2_id, end="2026-04-01")
        body = client.get(f"/properties/{db.prop_id}").json()
        assert body["is_full"] is True
        assert body["availability_text"] == "Booked till 2026-04-01"

    def test_property_without_rooms(self, client, db):
        from sqlmodel import Session
        from app.models import Room

        with Session(db.rental_engine) as s:
            s.delete(s.get(Room, db.room3_id))
            s.commit()
        assert client.get(f"/properties/{db.prop2_id}").json()["availability_text"] == "No rooms"

    def test_missing_property_is_404(self, client):
        assert client.get("/properties/9999").status_code == 404

    def test_non_numeric_id_is_422(self, client):
        assert client.get("/properties/abc").status_code == 422

    def test_rooms_endpoint(self, client, db, add_booking):
        add_booking("alice", db.room1_id, end="2026-04-01")
        rows = {r["room_number"]: r for r in client.get(f"/properties/{db.prop_id}/rooms").json()}
        assert rows["R1"]["is_booked"] is True
        assert rows["R2"]["is_booked"] is False


class TestBooking:
    BODY = lambda self, room: {"room_id": room, "start_date": "2026-09-01", "end_date": "2026-10-01"}

    def test_book_a_room(self, client, as_user, db):
        res = client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=self.BODY(db.room1_id))
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["booking_status"] == "Active"
        assert body["customer_name"] == "Alice"
        assert body["room_number"] == "R1"
        # and it shows up in the customer's own list
        assert len(client.get("/customer/mybookings", headers=as_user("alice")).json()) == 1

    def test_cannot_book_unverified_property(self, client, as_user, db):
        res = client.post(f"/properties/{db.prop2_id}/bookings", headers=as_user("alice"), json=self.BODY(db.room3_id))
        assert res.status_code == 403
        assert "not verified" in res.json()["detail"]

    def test_room_must_belong_to_the_property(self, client, as_user, db):
        res = client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=self.BODY(db.room3_id))
        assert res.status_code == 404

    def test_missing_property_is_404(self, client, as_user, db):
        res = client.post("/properties/9999/bookings", headers=as_user("alice"), json=self.BODY(db.room1_id))
        assert res.status_code == 404

    def test_missing_dates_is_422(self, client, as_user, db):
        res = client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json={"room_id": db.room1_id})
        assert res.status_code == 422

    def test_cannot_double_book_a_room(self, client, as_user, db):
        url = f"/properties/{db.prop_id}/bookings"
        assert client.post(url, headers=as_user("alice"), json=self.BODY(db.room1_id)).status_code == 201
        assert client.post(url, headers=as_user("bob"), json=self.BODY(db.room1_id)).status_code == 409

    def test_end_before_start_is_rejected(self, client, as_user, db):
        body = {"room_id": db.room1_id, "start_date": "2026-10-01", "end_date": "2026-09-01"}
        assert client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=body).status_code == 422

    def test_zero_night_stay_is_rejected(self, client, as_user, db):
        body = {"room_id": db.room1_id, "start_date": "2026-10-01", "end_date": "2026-10-01"}
        assert client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=body).status_code == 422

    def test_malformed_date_is_rejected(self, client, as_user, db):
        body = {"room_id": db.room1_id, "start_date": "tomorrow", "end_date": "2026-10-01"}
        assert client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=body).status_code == 422

    def test_overlapping_stay_is_a_conflict(self, client, as_user, db, add_booking):
        add_booking("bob", db.room1_id, start="2026-09-10", end="2026-09-20")
        for start, end in [("2026-09-01", "2026-09-11"), ("2026-09-19", "2026-09-30"),
                           ("2026-09-12", "2026-09-15"), ("2026-09-01", "2026-09-30")]:
            body = {"room_id": db.room1_id, "start_date": start, "end_date": end}
            res = client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=body)
            assert res.status_code == 409, (start, end)

    def test_back_to_back_stays_are_allowed(self, client, as_user, db, add_booking):
        # Checking out on the 20th and checking in on the 20th is fine (end date is exclusive).
        add_booking("bob", db.room1_id, start="2026-09-10", end="2026-09-20")
        for start, end in [("2026-09-01", "2026-09-10"), ("2026-09-20", "2026-09-30")]:
            body = {"room_id": db.room1_id, "start_date": start, "end_date": end}
            assert client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=body).status_code == 201

    def test_same_dates_in_a_different_room_are_fine(self, client, as_user, db, add_booking):
        add_booking("bob", db.room1_id, start="2026-09-10", end="2026-09-20")
        body = {"room_id": db.room2_id, "start_date": "2026-09-10", "end_date": "2026-09-20"}
        assert client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=body).status_code == 201

    def test_cancelled_booking_does_not_block_the_dates(self, client, as_user, db, add_booking):
        add_booking("bob", db.room1_id, start="2026-09-10", end="2026-09-20", status="Cancelled")
        body = {"room_id": db.room1_id, "start_date": "2026-09-10", "end_date": "2026-09-20"}
        assert client.post(f"/properties/{db.prop_id}/bookings", headers=as_user("alice"), json=body).status_code == 201


class TestReviews:
    def test_reviews_are_public(self, client, db):
        assert client.get(f"/properties/{db.prop_id}/reviews").json() == []

    def test_cannot_review_without_a_stay(self, client, as_user, db):
        res = client.post(f"/properties/{db.prop_id}/reviews", headers=as_user("alice"), json={"rating": 5})
        assert res.status_code == 403

    def test_cannot_review_with_only_a_future_booking(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id, start="2999-01-01", end="2999-02-01")
        res = client.post(f"/properties/{db.prop_id}/reviews", headers=as_user("alice"), json={"rating": 5})
        assert res.status_code == 403

    def test_cancelled_stay_does_not_count(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id, status="Cancelled")
        res = client.post(f"/properties/{db.prop_id}/reviews", headers=as_user("alice"), json={"rating": 5})
        assert res.status_code == 403

    def test_owners_cannot_review(self, client, as_user, db):
        res = client.post(f"/properties/{db.prop_id}/reviews", headers=as_user("owner"), json={"rating": 5})
        assert res.status_code == 403

    def test_review_missing_property_is_404(self, client, as_user):
        assert client.post("/properties/9999/reviews", headers=as_user("alice"), json={"rating": 5}).status_code == 404

    def test_past_stay_allows_review_and_it_appears(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id, start="2020-01-01", end="2020-02-01")
        res = client.post(f"/properties/{db.prop_id}/reviews", headers=as_user("alice"),
                          json={"rating": 4, "review_text": "Lovely"})
        assert res.status_code == 201, res.text
        assert res.json()["rating"] == 4
        listed = client.get(f"/properties/{db.prop_id}/reviews").json()
        assert [r["review_text"] for r in listed] == ["Lovely"]
        detail = client.get(f"/properties/{db.prop_id}").json()
        assert detail["reviews"][0]["reviewer_name"] == "Alice"

    def test_rating_must_be_between_1_and_5(self, client, as_user, db, add_booking):
        add_booking("alice", db.room1_id, start="2020-01-01", end="2020-02-01")
        res = client.post(f"/properties/{db.prop_id}/reviews", headers=as_user("alice"), json={"rating": 99})
        assert res.status_code == 422

    @pytest.mark.parametrize("rating", [0, -1, 6])
    def test_out_of_range_ratings_are_rejected(self, client, as_user, db, rating):
        res = client.post(f"/properties/{db.prop_id}/reviews", headers=as_user("alice"), json={"rating": rating})
        assert res.status_code == 422

    @pytest.mark.parametrize("rating", [1, 5])
    def test_boundary_ratings_are_accepted(self, client, as_user, db, add_booking, rating):
        add_booking("alice", db.room1_id, start="2020-01-01", end="2020-02-01")
        res = client.post(f"/properties/{db.prop_id}/reviews", headers=as_user("alice"), json={"rating": rating})
        assert res.status_code == 201
