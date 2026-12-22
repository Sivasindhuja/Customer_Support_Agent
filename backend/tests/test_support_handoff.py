from sqlalchemy import select

from app.models.entities import Conversation, Escalation


def login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def test_human_takeover_pauses_ai_and_support_can_reply(client, db_session):
    # customer escalates
    csrf_c = login(client, "customer@example.com", "CustomerPass123!")
    r1 = client.post("/chat", json={"message": "I need to talk to a human agent please"}, headers={"X-CSRF-Token": csrf_c})
    assert r1.status_code == 200, r1.text
    conv_id = r1.json()["conversation"]["id"]
    assert r1.json()["assistant_message"]["metadata"]["tool"] == "escalate_to_human"

    # while human pending, AI should not auto-answer
    r2 = client.post("/chat", json={"message": "Any update?", "conversation_id": conv_id}, headers={"X-CSRF-Token": csrf_c})
    assert r2.status_code == 200
    meta = r2.json()["assistant_message"]["metadata"]
    assert meta.get("orchestrator_action") == "human_handoff_active"
    assert "human support agent" in r2.json()["assistant_message"]["content"].lower()

    # agent claims and replies
    csrf_a = login(client, "agent@example.com", "AgentPass123!")
    q = client.get("/support/queue")
    assert q.status_code == 200
    ids = [i["id"] for i in q.json()["items"]]
    assert conv_id in ids

    claim = client.post(f"/support/conversations/{conv_id}/claim", headers={"X-CSRF-Token": csrf_a})
    assert claim.status_code == 200, claim.text
    assert claim.json()["control_mode"] == "human_active"

    reply = client.post(f"/support/conversations/{conv_id}/reply", json={"message": "Hi, I'm a human agent and I can help."}, headers={"X-CSRF-Token": csrf_a})
    assert reply.status_code == 200, reply.text
    assert reply.json()["role"] == "human_agent"

    # resolve / return to AI
    res = client.post(f"/support/conversations/{conv_id}/resolve", json={"resolution_note": "Handled", "return_to_ai": True}, headers={"X-CSRF-Token": csrf_a})
    assert res.status_code == 200
    assert res.json()["control_mode"] == "ai"
    assert res.json()["status"] == "open"

    # after return-to-ai, normal chat works again (use tool path to avoid LLM dependency)
    csrf_c2 = login(client, "customer@example.com", "CustomerPass123!")
    r3 = client.post("/chat", json={"message": "Can you check order ORD-10001 status?", "conversation_id": conv_id}, headers={"X-CSRF-Token": csrf_c2})
    assert r3.status_code == 200
    assert r3.json()["assistant_message"]["metadata"].get("tool") == "lookup_order"


def test_repeat_escalation_prevention(client, db_session):
    csrf = login(client, "customer@example.com", "CustomerPass123!")
    r1 = client.post("/chat", json={"message": "Please escalate to human"}, headers={"X-CSRF-Token": csrf})
    conv_id = r1.json()["conversation"]["id"]
    r2 = client.post("/chat", json={"message": "escalate this again", "conversation_id": conv_id}, headers={"X-CSRF-Token": csrf})
    assert r2.status_code == 200
    meta = r2.json()["assistant_message"]["metadata"]
    assert meta.get("tool_state") in {"escalation_exists", "escalated"}
    escs = db_session.execute(select(Escalation).where(Escalation.conversation_id == conv_id)).scalars().all()
    assert len(escs) == 1
