import json
import threading
from datetime import UTC, datetime, timedelta

import pytest

from agent.audit import (
    GENESIS_HASH,
    AuditError,
    AuditEvent,
    AuditEventType,
    AuditLog,
    AuditLogFullError,
    AuditOutcome,
    AuditVerification,
    load_jsonl,
    verify_events,
)
from agent.secrets import REDACTED, clear_known_secrets, register_known_secret

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
ACTOR = "owner-a"
AGENT = "agent-a"


def _append(log: AuditLog, **overrides: object) -> AuditEvent:
    values: dict[str, object] = {
        "event_type": AuditEventType.PERMISSION_DENIAL,
        "occurred_at": NOW,
        "actor_id": ACTOR,
        "action": "filesystem.write",
        "outcome": AuditOutcome.DENIED,
        "reason": "grant_missing",
        "agent_id": AGENT,
        "resource": "workspace/project-alpha",
        "details": {"tool_id": "core.filesystem.write", "tool_version": 1},
    }
    values.update(overrides)
    return log.append(**values)  # type: ignore[arg-type]


def _tampered(event: AuditEvent, **changes: object) -> AuditEvent:
    clone = object.__new__(AuditEvent)
    for field in AuditEvent.__dataclass_fields__:
        object.__setattr__(clone, field, changes.get(field, getattr(event, field)))
    return clone


@pytest.fixture(autouse=True)
def _clear_secrets() -> None:
    clear_known_secrets()


# ---------------------------------------------------------------------------
# Recording and chaining
# ---------------------------------------------------------------------------


def test_append_records_hash_chained_events() -> None:
    log = AuditLog()
    first = _append(log)
    second = _append(log, event_type=AuditEventType.APPROVAL_OUTCOME, outcome=AuditOutcome.ALLOWED)
    assert first.sequence == 1
    assert first.event_id == "evt-00000001"
    assert first.previous_hash == GENESIS_HASH
    assert len(first.entry_hash) == 64
    assert second.sequence == 2
    assert second.previous_hash == first.entry_hash
    assert second.entry_hash != first.entry_hash
    assert log.head_hash == second.entry_hash
    assert len(log) == 2
    assert log.verify() == AuditVerification(True, 2)


def test_empty_log_verifies_with_genesis_head() -> None:
    log = AuditLog()
    assert log.head_hash == GENESIS_HASH
    assert log.events() == ()
    assert log.verify() == AuditVerification(True, 0)
    assert log.to_jsonl() == ""


def test_events_snapshot_is_immutable_and_ordered() -> None:
    log = AuditLog()
    _append(log)
    _append(log)
    snapshot = log.events()
    assert isinstance(snapshot, tuple)
    assert [event.sequence for event in snapshot] == [1, 2]
    with pytest.raises((AttributeError, TypeError)):
        snapshot[0].action = "changed"  # type: ignore[misc]


def test_event_is_immutable_and_exposes_details() -> None:
    log = AuditLog()
    event = _append(log, details={"tool_id": "core.filesystem.write", "attempt": 2})
    assert event.detail("tool_id") == "core.filesystem.write"
    assert event.detail("attempt") == 2
    assert event.detail("missing") is None
    with pytest.raises((AttributeError, TypeError)):
        event.action = "changed"  # type: ignore[misc]
    document = event.to_dict()
    assert document["event_type"] == "permission.denial"
    assert document["outcome"] == "denied"
    assert document["details"] == {"attempt": 2, "tool_id": "core.filesystem.write"}


def test_concurrent_appends_produce_a_valid_chain() -> None:
    log = AuditLog()
    barrier = threading.Barrier(8)

    def worker() -> None:
        barrier.wait()
        for _ in range(10):
            _append(log)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    events = log.events()
    assert len(events) == 80
    assert [event.sequence for event in events] == list(range(1, 81))
    assert log.verify().valid is True


def test_capacity_is_a_hard_limit() -> None:
    log = AuditLog(max_events=2)
    _append(log)
    _append(log)
    with pytest.raises(AuditLogFullError):
        _append(log)
    assert len(log) == 2
    assert log.verify().valid is True


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------


def test_sensitive_values_are_redacted_before_storage() -> None:
    register_known_secret("super-secret-token-value")
    log = AuditLog()
    event = _append(
        log,
        action="secret.read super-secret-token-value",
        reason="Authorization: Bearer abc123def456",
        resource="https://user:pass@example.test/path?token=super-secret-token-value",
        details={
            "api_key": "sk-live-1234567890",
            "note": "token super-secret-token-value",
            "attempt": 1,
        },
    )
    assert "super-secret-token-value" not in event.action
    assert REDACTED in event.action
    assert "abc123def456" not in event.reason
    assert "super-secret-token-value" not in (event.resource or "")
    assert event.detail("api_key") == REDACTED
    assert "super-secret-token-value" not in str(event.detail("note"))
    assert event.detail("attempt") == 1
    exported = log.to_jsonl()
    assert "super-secret-token-value" not in exported
    assert "sk-live-1234567890" not in exported
    assert log.verify().valid is True


def test_redacted_event_still_verifies() -> None:
    log = AuditLog()
    event = _append(log, reason="token=ghp_abcdefghijklmnopqrstuvwxyz0123456789")
    assert "ghp_" not in event.reason
    assert log.verify().valid is True


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"event_type": "permission.denial"},
        {"outcome": "denied"},
        {"occurred_at": datetime(2026, 12, 26, 12, 0)},
        {"actor_id": ""},
        {"actor_id": "actor with space"},
        {"action": ""},
        {"action": " padded "},
        {"action": "line\nbreak"},
        {"action": "x" * 501},
        {"reason": ""},
        {"agent_id": "bad agent"},
        {"resource": "x" * 501},
        {"details": "not-a-mapping"},
        {"details": {"BadKey": "value"}},
        {"details": {"value": object()}},
        {"details": {"value": float("nan")}},
        {"details": {"value": float("inf")}},
        {"details": {"value": "x" * 1001}},
        {"details": {"value": "line\nbreak"}},
        {"details": {f"key{index}": 1 for index in range(33)}},
    ],
)
def test_append_rejects_invalid_values(overrides: dict[str, object]) -> None:
    log = AuditLog()
    with pytest.raises(AuditError):
        _append(log, **overrides)
    assert len(log) == 0


def test_append_rejects_non_string_fields() -> None:
    log = AuditLog()
    with pytest.raises(AuditError):
        _append(log, action=123)
    with pytest.raises(AuditError):
        _append(log, actor_id=123)
    with pytest.raises(AuditError):
        _append(log, agent_id=123)
    with pytest.raises(AuditError):
        _append(log, resource=123)
    assert len(log) == 0


def test_log_rejects_invalid_capacity() -> None:
    with pytest.raises(AuditError):
        AuditLog(max_events=0)
    with pytest.raises(AuditError):
        AuditLog(max_events=True)


def test_event_rejects_inconsistent_values() -> None:
    event = _append(AuditLog())
    with pytest.raises(AuditError):
        AuditEvent(
            sequence=event.sequence,
            event_id=event.event_id,
            event_type=event.event_type,
            occurred_at=event.occurred_at,
            actor_id=event.actor_id,
            action=event.action,
            outcome=event.outcome,
            reason=event.reason,
            agent_id=event.agent_id,
            resource=event.resource,
            details=event.details,
            previous_hash=event.previous_hash,
            entry_hash="0" * 64,
        )
    with pytest.raises(AuditError):
        AuditEvent(
            sequence=0,
            event_id="evt-00000000",
            event_type=AuditEventType.PERMISSION_DENIAL,
            occurred_at=NOW,
            actor_id=ACTOR,
            action="filesystem.write",
            outcome=AuditOutcome.DENIED,
            reason="grant_missing",
            agent_id=None,
            resource=None,
            details=(),
            previous_hash=GENESIS_HASH,
            entry_hash="0" * 64,
        )


def test_verification_value_validation() -> None:
    assert AuditVerification(True, 0).reason == "ok"
    with pytest.raises(AuditError):
        AuditVerification(True, 0, 1, "bad")
    with pytest.raises(AuditError):
        AuditVerification(False, 1)
    with pytest.raises(AuditError):
        AuditVerification(False, -1, 1, "bad")
    with pytest.raises(AuditError):
        AuditVerification("yes", 0)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Tamper detection
# ---------------------------------------------------------------------------


def test_verify_detects_modified_content() -> None:
    log = AuditLog()
    first = _append(log)
    second = _append(log)
    tampered = _tampered(second, action="filesystem.delete")
    result = verify_events((first, tampered))
    assert result.valid is False
    assert result.first_invalid_sequence == 2
    assert result.reason == "entry_hash_mismatch"


def test_verify_detects_removed_event() -> None:
    log = AuditLog()
    first = _append(log)
    _append(log)
    third = _append(log)
    result = verify_events((first, third))
    assert result.valid is False
    assert result.first_invalid_sequence == 2
    assert result.reason == "sequence_mismatch"


def test_verify_detects_reordered_events() -> None:
    log = AuditLog()
    first = _append(log)
    second = _append(log)
    result = verify_events((second, first))
    assert result.valid is False
    assert result.first_invalid_sequence == 1
    assert result.reason == "sequence_mismatch"


def test_verify_detects_broken_previous_hash_link() -> None:
    log = AuditLog()
    first = _append(log)
    second = _append(log)
    tampered = _tampered(second, previous_hash="f" * 64)
    result = verify_events((first, tampered))
    assert result.valid is False
    assert result.first_invalid_sequence == 2
    assert result.reason == "previous_hash_mismatch"


def test_verify_rejects_non_event_entries() -> None:
    log = AuditLog()
    first = _append(log)
    result = verify_events((first, "not-an-event"))  # type: ignore[arg-type]
    assert result.valid is False
    assert result.first_invalid_sequence == 2
    assert result.reason == "invalid_event"


# ---------------------------------------------------------------------------
# Export and reload
# ---------------------------------------------------------------------------


def test_jsonl_round_trip_preserves_chain() -> None:
    log = AuditLog()
    _append(log)
    _append(log, event_type=AuditEventType.APPROVAL_OUTCOME, outcome=AuditOutcome.ALLOWED)
    exported = log.to_jsonl()
    assert exported.count("\n") == 2
    loaded = load_jsonl(exported)
    assert loaded == log.events()
    assert verify_events(loaded).valid is True


def test_load_jsonl_rejects_tampered_export() -> None:
    log = AuditLog()
    _append(log)
    _append(log)
    lines = log.to_jsonl().splitlines()
    document = json.loads(lines[1])
    document["reason"] = "tampered"
    lines[1] = json.dumps(document)
    with pytest.raises(AuditError):
        load_jsonl("\n".join(lines))


def test_load_jsonl_rejects_malformed_input() -> None:
    log = AuditLog()
    _append(log)
    valid_line = log.to_jsonl().strip()
    with pytest.raises(AuditError):
        load_jsonl("{not json")
    with pytest.raises(AuditError):
        load_jsonl("[1, 2, 3]")
    with pytest.raises(AuditError):
        load_jsonl(json.dumps({"sequence": 1}))
    with pytest.raises(AuditError):
        load_jsonl(123)  # type: ignore[arg-type]
    document = json.loads(valid_line)
    document["event_type"] = "unknown.event"
    with pytest.raises(AuditError):
        load_jsonl(json.dumps(document))
    document = json.loads(valid_line)
    document["details"] = {"value": {"nested": True}}
    with pytest.raises(AuditError):
        load_jsonl(json.dumps(document))


def test_load_jsonl_rejects_unredacted_content() -> None:
    log = AuditLog()
    event = _append(log)
    document = event.to_dict()
    document["reason"] = "token=ghp_abcdefghijklmnopqrstuvwxyz0123456789"
    with pytest.raises(AuditError):
        load_jsonl(json.dumps(document))


def test_load_jsonl_ignores_blank_lines() -> None:
    log = AuditLog()
    _append(log)
    exported = "\n\n" + log.to_jsonl() + "\n\n"
    assert load_jsonl(exported) == log.events()


def test_events_keep_timezone_information() -> None:
    log = AuditLog()
    occurred_at = NOW + timedelta(hours=1)
    event = _append(log, occurred_at=occurred_at)
    assert event.occurred_at == occurred_at
    assert event.occurred_at.tzinfo is not None
    loaded = load_jsonl(log.to_jsonl())
    assert loaded[0].occurred_at == occurred_at


def test_load_jsonl_rejects_unknown_fields() -> None:
    log = AuditLog()
    event = _append(log)
    document = event.to_dict()
    document["extra_field"] = "unexpected"
    with pytest.raises(AuditError, match="unknown fields"):
        load_jsonl(json.dumps(document))


def test_load_jsonl_rejects_unredacted_resource_actor_and_details() -> None:
    secret = "super-secret-export-value"
    register_known_secret(secret)
    log = AuditLog()
    event = _append(log)

    for field, value in (
        ("resource", f"https://example.test/?token={secret}"),
        ("actor_id", secret),
        ("agent_id", secret),
    ):
        document = event.to_dict()
        document[field] = value
        with pytest.raises(AuditError, match="unredacted"):
            load_jsonl(json.dumps(document))

    document = event.to_dict()
    document["details"] = {"api_key": "sk-live-1234567890"}
    with pytest.raises(AuditError, match="unredacted"):
        load_jsonl(json.dumps(document))


def test_event_rejects_invalid_or_unsorted_details() -> None:
    event = _append(AuditLog())
    for bad_details in (
        (("b", 1), ("a", 2)),
        (("a", 1), ("a", 2)),
        (("nested", {"k": "v"}),),
        (("bad", float("nan")),),
        (("ctrl", "line\nbreak"),),
        (("long", "x" * 1001),),
        (tuple((f"k{i}", i) for i in range(33))),
    ):
        with pytest.raises(AuditError):
            AuditEvent(
                sequence=event.sequence,
                event_id=event.event_id,
                event_type=event.event_type,
                occurred_at=event.occurred_at,
                actor_id=event.actor_id,
                action=event.action,
                outcome=event.outcome,
                reason=event.reason,
                agent_id=event.agent_id,
                resource=event.resource,
                details=bad_details,  # type: ignore[arg-type]
                previous_hash=event.previous_hash,
                entry_hash=event.entry_hash,
            )
