def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def _create_escalated_conversation(client):
    csrf_c = login(client, "customer@example.com", "CustomerPass123!")
    r = client.post("/chat", json={"message": "I need to talk to a human agent please"}, headers={"X-CSRF-Token": csrf_c})
    assert r.status_code == 200, r.text
    return r.json()["conversation"]["id"], csrf_c


def test_customer_cannot_access_support_endpoints(client):
    conv_id, csrf = _create_escalated_conversation(client)
    # still logged in as customer
    assert client.get("/support/queue").status_code == 403
    assert client.get(f"/support/conversations/{conv_id}").status_code == 403
    assert client.post(f"/support/conversations/{conv_id}/claim", headers={"X-CSRF-Token": csrf}).status_code == 403
    assert client.post(f"/support/conversations/{conv_id}/reply", json={"message": "hi"}, headers={"X-CSRF-Token": csrf}).status_code == 403
    assert client.post(f"/support/conversations/{conv_id}/resolve", json={"resolution_note": "x"}, headers={"X-CSRF-Token": csrf}).status_code == 403


def test_unauthenticated_support_access_rejected(client):
    r = client.get("/support/queue")
    assert r.status_code == 401


def test_support_endpoints_require_csrf_for_unsafe_methods(client):
    conv_id, _ = _create_escalated_conversation(client)
    login(client, "agent@example.com", "AgentPass123!")
    assert client.post(f"/support/conversations/{conv_id}/claim").status_code == 403
    assert client.post(f"/support/conversations/{conv_id}/reply", json={"message": "hi"}).status_code == 403
    assert client.post(f"/support/conversations/{conv_id}/resolve", json={"resolution_note": "x"}).status_code == 403


def test_agent_cannot_reply_before_claim_and_other_agent_cannot_claim_active(client):
    conv_id, _ = _create_escalated_conversation(client)
    csrf_a = login(client, "agent@example.com", "AgentPass123!")
    # reply before claim
    r = client.post(f"/support/conversations/{conv_id}/reply", json={"message": "hi"}, headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 403

    # claim as agent
    r = client.post(f"/support/conversations/{conv_id}/claim", headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 200

    # admin (different user) cannot take over an already-claimed active conversation
    csrf_admin = login(client, "admin@example.com", "AdminPass123!")
    r = client.post(f"/support/conversations/{conv_id}/claim", headers={"X-CSRF-Token": csrf_admin})
    assert r.status_code == 409


def test_admin_can_view_queue_and_detail(client):
    conv_id, _ = _create_escalated_conversation(client)
    login(client, "admin@example.com", "AdminPass123!")
    r = client.get("/support/queue")
    assert r.status_code == 200
    assert any(i["id"] == conv_id for i in r.json()["items"])
    r = client.get(f"/support/conversations/{conv_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == conv_id
    assert len(body["messages"]) >= 1
    assert body["control_mode"] in {"human_pending", "human_active", "escalated", "ai"}
