from app.services.observability.metrics import metrics


def test_health_and_metrics_endpoints(client):
    metrics.reset()
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    m = client.get("/metrics")
    assert m.status_code == 200
    body = m.json()
    assert body["request_count"] >= 1  # includes prior health request; current /metrics request is recorded after response
    assert "avg_latency_ms" in body
    assert "by_status" in body
    assert "chat" in body
    assert "tools" in body
    assert "llm" in body
    assert body["llm"]["calls"] >= 0
