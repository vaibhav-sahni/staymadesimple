"""API tests: real FastAPI routes, with the database replaced by a fake session."""


def test_health(make_client):
    res = make_client().get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


class TestLogin:
    def test_valid_credentials_return_a_token(self, make_client, alice):
        res = make_client(alice).post(
            "/login", json={"email": "alice@example.com", "password": "correct-password"}
        )
        assert res.status_code == 200
        body = res.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"]

    def test_token_identifies_the_user_and_role(self, make_client, alice):
        from app.auth import decode_access_token

        res = make_client(alice).post(
            "/login", json={"email": "alice@example.com", "password": "correct-password"}
        )
        payload = decode_access_token(res.json()["access_token"])
        assert payload["sub"] == "1002"
        assert payload["role"] == "User"

    def test_wrong_password_is_401(self, make_client, alice):
        res = make_client(alice).post(
            "/login", json={"email": "alice@example.com", "password": "nope"}
        )
        assert res.status_code == 401
        assert res.json()["detail"] == "Incorrect email or password"

    def test_unknown_user_is_401_with_the_same_message(self, make_client):
        # Same message as a wrong password, so attackers cannot learn which emails exist.
        res = make_client(None).post(
            "/login", json={"email": "ghost@example.com", "password": "whatever"}
        )
        assert res.status_code == 401
        assert res.json()["detail"] == "Incorrect email or password"

    def test_missing_fields_are_422(self, make_client):
        assert make_client().post("/login", json={"email": "a@b.c"}).status_code == 422


class TestProtectedRoutes:
    def test_me_without_token_is_401(self, make_client):
        assert make_client().get("/me").status_code == 401

    def test_me_with_garbage_token_is_401(self, make_client):
        res = make_client().get("/me", headers={"Authorization": "Bearer garbage"})
        assert res.status_code == 401


class TestSignupValidation:
    def test_invalid_role_is_rejected_before_touching_the_database(self, make_client):
        res = make_client().post(
            "/signup",
            json={"email": "x@y.z", "password": "pw", "full_name": "X", "role": "Hacker"},
        )
        assert res.status_code == 400
        assert res.json()["detail"] == "Invalid role"

    def test_missing_full_name_is_422(self, make_client):
        res = make_client().post(
            "/signup", json={"email": "x@y.z", "password": "pw", "role": "User"}
        )
        assert res.status_code == 422
