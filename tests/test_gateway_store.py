import json

import pytest

from tooly.gateway.store import AuditEntry, GatewayStore, gateway_store


@pytest.fixture
def store(tmp_path):
    return GatewayStore(tmp_path / "gateway.db")


def test_bucket_allows_capacity_then_refuses_with_retry_after(store):
    assert [store.take("k", 3, 1000.0) for _ in range(3)] == [None, None, None]
    assert store.take("k", 3, 1000.0) == pytest.approx(20.0, abs=0.01)   # 3 a minute: one every 20 s


def test_bucket_refills_linearly(store):
    for _ in range(3):
        store.take("k", 3, 1000.0)
    assert store.take("k", 3, 1010.0) == pytest.approx(10.0, abs=0.01)   # half a token back after 10 s
    assert store.take("k", 3, 1020.0) is None                            # a whole token after 20 s
    assert store.take("k", 3, 1020.0) == pytest.approx(20.0, abs=0.01)


def test_bucket_never_holds_more_than_capacity(store):
    store.take("k", 3, 0.0)
    for _ in range(3):
        assert store.take("k", 3, 100_000.0) is None
    assert store.take("k", 3, 100_000.0) is not None


def test_buckets_are_independent_per_key(store):
    assert store.take("a", 1, 1000.0) is None
    assert store.take("b", 1, 1000.0) is None
    assert store.take("a", 1, 1000.0) is not None


def test_audit_round_trip_and_truncates_arguments(store):
    store.record(AuditEntry(1.0, "ana", "storefront", "inventory.search", json.dumps({"text": "x" * 900}),
                            "ok", 3.5, 120, "abc"))
    store.record(AuditEntry(2.0, "sam", "support", "orders.issue_refund", "{}", "input_required", 9.0, 0, "def"))
    newest, older = store.recent()
    assert (newest.subject, newest.outcome) == ("sam", "input_required")
    assert len(older.arguments) == 500 and older.trace_id == "abc"


def test_gateway_store_lives_under_tooly_var(monkeypatch, tmp_path):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    gateway_store().record(AuditEntry(1.0, "a", "t", "x.y", "{}", "ok", 1.0, 0, ""))
    assert (tmp_path / "gateway.db").exists()
