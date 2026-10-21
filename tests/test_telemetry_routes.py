"""
test_telemetry_routes.py - Integration tests for telemetry API & Admin View
"""

import fakeredis
import pytest
from config import Config
from app import create_app
import app.routes as routes_module
from app.services.telemetry_service import TelemetryService


@pytest.fixture
def telemetry_client(monkeypatch):
    fake_r = fakeredis.FakeStrictRedis(decode_responses=True)
    telemetry = TelemetryService(redis_client=fake_r)

    monkeypatch.setattr(Config, "RATELIMIT_ENABLED", False, raising=False)
    monkeypatch.setattr(Config, "TESTING", True, raising=False)
    monkeypatch.setattr(Config, "WTF_CSRF_ENABLED", False, raising=False)
    monkeypatch.setattr(routes_module, "telemetry_service", telemetry)
    monkeypatch.setattr(routes_module.redis_service, "redis_client", fake_r)

    app = create_app()
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        yield client, telemetry, fake_r


def test_telemetry_stats_endpoint(telemetry_client):
    """Verify GET /api/v1/telemetry/stats returns aggregate stats and recent runs."""
    client, telemetry, _ = telemetry_client

    # Seed 1 run
    telemetry.run_serverless_audit("probe-test", 1024, is_warm=False, simulate=True)

    resp = client.get("/api/v1/telemetry/stats")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "success"
    assert "aggregates" in data
    assert "recent_runs" in data
    assert data["aggregates"]["total_runs"] >= 1


def test_telemetry_benchmark_endpoint(telemetry_client):
    """Verify POST /api/v1/telemetry/benchmark executes benchmark and returns comparison."""
    client, _, _ = telemetry_client

    payload = {
        "token": "api-benchmark-probe",
        "payload_size_bytes": 20480,
        "warm_iterations": 2,
    }
    resp = client.post("/api/v1/telemetry/benchmark", json=payload)
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "success"
    assert "benchmark" in data
    bench = data["benchmark"]
    assert "cold_run" in bench
    assert len(bench["warm_runs"]) == 2
    assert "summary" in bench
    assert bench["summary"]["cold_start_latency_ms"] > 0


def test_admin_telemetry_view_unauthenticated(telemetry_client):
    """Verify GET /admin/telemetry redirects when unauthenticated."""
    client, _, _ = telemetry_client

    resp = client.get("/admin/telemetry")
    # Should redirect to admin login
    assert resp.status_code in (302, 401)
