def _login(client, email, password):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_login_success_and_me(client):
    r = _login(client, "customer@example.com", "CustomerPass123!")
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["email"] == "customer@example.com"
    assert data["user"]["role"] == "customer"
    assert data["user"]["customer_id"]
    assert data["csrf_token"]
    # session cookie set
    assert "support_session" in r.cookies or any("support_session" in c for c in r.headers.get_list("set-cookie"))

    r2 = client.get("/auth/me")
    assert r2.status_code == 200
    assert r2.json()["user"]["email"] == "customer@example.com"


def test_login_invalid_credentials(client):
    r = _login(client, "customer@example.com", "wrong-password")
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid credentials"


def test_logout_requires_csrf_and_revokes_session(client):
    r = _login(client, "customer@example.com", "CustomerPass123!")
    assert r.status_code == 200
    csrf = r.json()["csrf_token"]

    # missing csrf
    r_bad = client.post("/auth/logout")
    assert r_bad.status_code == 403

    r_ok = client.post("/auth/logout", headers={"X-CSRF-Token": csrf})
    assert r_ok.status_code == 200
    assert r_ok.json()["detail"] == "Logged out"

    # session revoked
    r_me = client.get("/auth/me")
    assert r_me.status_code == 401


def test_unauthenticated_me(client):
    # fresh client has no cookie
    r = client.get("/auth/me")
    assert r.status_code == 401


def test_roles_present_for_seed_users(client):
    cases = [
        ("admin@example.com", "AdminPass123!", "admin"),
        ("agent@example.com", "AgentPass123!", "support_agent"),
        ("bob@example.com", "CustomerPass123!", "customer"),
    ]
    for email, pwd, role in cases:
        r = _login(client, email, pwd)
        assert r.status_code == 200
        assert r.json()["user"]["role"] == role
        # logout to avoid session carryover confusion
        csrf = r.json()["csrf_token"]
        client.post("/auth/logout", headers={"X-CSRF-Token": csrf})
