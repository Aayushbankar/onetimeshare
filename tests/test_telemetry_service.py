"""
test_telemetry_service.py - Unit & Integration Tests for Serverless Telemetry Monitor
Grounded in GTU Sem-5 CDCT Practicals 8, 9, 10.
"""

import fakeredis
import pytest
from app.services.telemetry_service import TelemetryService


@pytest.fixture
def fake_redis():
    return fakeredis.FakeStrictRedis(decode_responses=True)


@pytest.fixture
def telemetry_service(fake_redis):
    # Initialize with fake redis and simulation mode
    return TelemetryService(redis_client=fake_redis)


def test_telemetry_health_check(telemetry_service):
    """Verify health check returns cgroup and docker status."""
    health = telemetry_service.check_health()
    assert "docker_available" in health
    assert "cgroup_version" in health
    assert health["cgroup_version"] in (0, 1, 2)


def test_host_cgroup_memory_inspection(telemetry_service):
    """Verify host cgroup memory reading succeeds or falls back cleanly."""
    cgroup_stats = telemetry_service.read_host_cgroup_memory()
    assert "current_bytes" in cgroup_stats
    assert "peak_bytes" in cgroup_stats
    assert "source" in cgroup_stats
    assert isinstance(cgroup_stats["current_bytes"], int)


def test_cold_start_audit_simulation(telemetry_service):
    """Verify cold start audit records initialization latency and memory metrics."""
    res = telemetry_service.run_serverless_audit(
        token="test-token-123",
        payload_size_bytes=64 * 1024,
        is_warm=False,
        simulate=True,
    )

    assert res["status"] == "completed"
    assert res["execution_type"] == "cold"
    assert res["init_latency_ms"] > 0
    assert res["exec_latency_ms"] > 0
    assert res["total_latency_ms"] >= res["init_latency_ms"]

    mem = res["memory_metrics"]
    assert mem["peak_memory_kb"] > mem["post_reclaim_memory_kb"]
    assert mem["memory_reclaimed_kb"] > 0
    assert 0 < mem["reclamation_efficiency_pct"] <= 100


def test_warm_start_audit_simulation(telemetry_service):
    """Verify warm start eliminates initialization latency (0 ms init)."""
    res = telemetry_service.run_serverless_audit(
        token="test-token-warm",
        payload_size_bytes=32 * 1024,
        is_warm=True,
        simulate=True,
    )

    assert res["status"] == "completed"
    assert res["execution_type"] == "warm"
    assert res["init_latency_ms"] == 0.0
    assert res["exec_latency_ms"] > 0


def test_comparative_benchmark(telemetry_service):
    """Verify cold vs warm comparative benchmark produces overhead metrics."""
    bench = telemetry_service.run_comparative_benchmark(
        token="probe-bench",
        payload_size_bytes=16 * 1024,
        warm_iterations=3,
    )

    assert "cold_run" in bench
    assert len(bench["warm_runs"]) == 3
    summary = bench["summary"]
    assert summary["cold_start_latency_ms"] > 0
    assert summary["mean_warm_latency_ms"] > 0
    assert "overhead_multiplier" in summary
    assert summary["reclamation_efficiency_pct"] > 0


def test_telemetry_history_and_aggregates(telemetry_service, fake_redis):
    """Verify runs are cached in Redis ring buffer and aggregate stats compute properly."""
    # Execute 2 cold runs and 2 warm runs
    telemetry_service.run_serverless_audit("c1", 1024, is_warm=False, simulate=True)
    telemetry_service.run_serverless_audit("c2", 2048, is_warm=False, simulate=True)
    telemetry_service.run_serverless_audit("w1", 1024, is_warm=True, simulate=True)
    telemetry_service.run_serverless_audit("w2", 2048, is_warm=True, simulate=True)

    history = telemetry_service.get_telemetry_history(limit=10)
    assert len(history) == 4

    stats = telemetry_service.get_aggregate_stats()
    assert stats["total_runs"] == 4
    assert stats["cold_runs"] == 2
    assert stats["warm_runs"] == 2
    assert stats["mean_cold_latency_ms"] > 0
    assert stats["mean_warm_latency_ms"] > 0
    assert stats["total_memory_reclaimed_mb"] >= 0
    assert stats["avg_reclamation_efficiency_pct"] > 0
