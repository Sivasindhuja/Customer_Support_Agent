def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def test_support_can_list_and_manage_tickets(client):
    # customer creates ticket
    csrf_c = login(client, "customer@example.com", "CustomerPass123!")
    r = client.post("/chat", json={"message": "I need to create a support ticket. My package is delayed and I need help."}, headers={"X-CSRF-Token": csrf_c})
    assert r.status_code == 200
    ticket_id = r.json()["assistant_message"]["metadata"]["tool_refs"]["ticket_id"]

    csrf_a = login(client, "agent@example.com", "AgentPass123!")
    r = client.get("/support/tickets")
    assert r.status_code == 200
    ids = [t["id"] for t in r.json()["items"]]
    assert ticket_id in ids

    r = client.post(f"/support/tickets/{ticket_id}/resolve", json={"resolution_note": "done"}, headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 200
    assert r.json()["status"] == "resolved"

    r = client.post(f"/support/tickets/{ticket_id}/reopen", json={"reason": "customer replied"}, headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 200
    assert r.json()["status"] == "open"


def test_customer_cannot_manage_tickets(client):
    csrf = login(client, "customer@example.com", "CustomerPass123!")
    assert client.get("/support/tickets").status_code == 403
    assert client.post("/support/tickets/some/resolve", json={}, headers={"X-CSRF-Token": csrf}).status_code == 403


def test_stale_resolve_rejected(client):
    csrf_c = login(client, "customer@example.com", "CustomerPass123!")
    r = client.post("/chat", json={"message": "I need to talk to a human agent please"}, headers={"X-CSRF-Token": csrf_c})
    conv_id = r.json()["conversation"]["id"]

    csrf_a = login(client, "agent@example.com", "AgentPass123!")
    detail = client.get(f"/support/conversations/{conv_id}")
    assert detail.status_code == 200
    stale = "2000-01-01T00:00:00+00:00"
    r = client.post(f"/support/conversations/{conv_id}/resolve", json={"resolution_note": "x", "return_to_ai": True, "expected_updated_at": stale}, headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 409
