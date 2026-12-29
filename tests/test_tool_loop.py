"""Tests for the Phase 02 multi-step workspace tool-calling loop."""

from __future__ import annotations

import json
from typing import Any

from agent.api.workspaces import WorkspaceApprovalStore
from agent.audit import AuditLog, AuditOutcome
from agent.tool_loop import run_workspace_tool_loop


def test_tool_loop_list_read_propose_write_without_touching_disk(tmp_path) -> None:
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    target_file = project_dir / "app.py"
    target_file.write_text("print('v1')\n", encoding="utf-8")

    store = WorkspaceApprovalStore()
    audit_log = AuditLog()
    responses: list[dict[str, Any]] = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "list_files", "arguments": json.dumps({})},
                }
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_2",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": json.dumps({"path": "app.py"}),
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_3",
                    "type": "function",
                    "function": {
                        "name": "propose_write",
                        "arguments": json.dumps({"path": "app.py", "content": "print('v2')\n"}),
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": "I queued a diff proposal to update app.py.",
        },
    ]
    call_idx = 0

    def fake_chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal call_idx
        assert len(tools) == 4
        msg = responses[call_idx]
        call_idx += 1
        return msg

    result = run_workspace_tool_loop(
        prompt="Update app.py to print v2",
        workspace_id="ws-1",
        workspace_name="proj",
        root_path=project_dir,
        approval_store=store,
        chat_with_tools=fake_chat,
        audit_log=audit_log,
    )

    assert result.truncated is False
    assert result.iterations == 4
    assert result.text == "I queued a diff proposal to update app.py."
    assert [s.tool for s in result.steps] == ["list_files", "read_file", "propose_write"]
    assert all(s.ok for s in result.steps)
    assert len(result.approval_ids) == 1
    # Crucial security check: disk file MUST NOT be modified before human approval
    assert target_file.read_text(encoding="utf-8") == "print('v1')\n"
    queued = store.get(result.approval_ids[0])
    assert queued is not None
    assert queued.status == "pending"
    assert "-print('v1')" in queued.diff
    assert "+print('v2')" in queued.diff


def test_tool_loop_blocks_sensitive_and_traversal_paths(tmp_path) -> None:
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("nope\n", encoding="utf-8")

    store = WorkspaceApprovalStore()
    audit_log = AuditLog()
    seen_tool_messages: list[str] = []
    responses: list[dict[str, Any]] = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": json.dumps({"path": ".env"})},
                },
                {
                    "id": "c2",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": json.dumps({"path": "../outside.txt"}),
                    },
                },
            ],
        },
        {
            "role": "assistant",
            "content": "Access to those files was denied.",
        },
    ]
    idx = 0

    def fake_chat(messages: list[dict[str, Any]], _tools: list[dict[str, Any]]) -> dict[str, Any]:
        nonlocal idx
        for m in messages:
            if m.get("role") == "tool":
                seen_tool_messages.append(m["content"])
        msg = responses[idx]
        idx += 1
        return msg

    result = run_workspace_tool_loop(
        prompt="Read secrets",
        workspace_id="ws-1",
        workspace_name="proj",
        root_path=project_dir,
        approval_store=store,
        chat_with_tools=fake_chat,
        audit_log=audit_log,
    )

    assert result.truncated is False
    assert all(not s.ok for s in result.steps)
    assert any("path_denied" in m for m in seen_tool_messages)
    assert any(ev.outcome == AuditOutcome.DENIED for ev in audit_log.events())


def test_tool_loop_respects_max_steps(tmp_path) -> None:
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    store = WorkspaceApprovalStore()

    def infinite_tool_chat(
        _messages: list[dict[str, Any]],
        _tools: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "loop",
                    "type": "function",
                    "function": {"name": "list_files", "arguments": "{}"},
                }
            ],
        }

    result = run_workspace_tool_loop(
        prompt="Loop forever",
        workspace_id="ws-1",
        workspace_name="proj",
        root_path=project_dir,
        approval_store=store,
        chat_with_tools=infinite_tool_chat,
        max_steps=3,
    )

    assert result.truncated is True
    assert result.iterations == 3
    assert len(result.steps) == 3
