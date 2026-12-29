"""Multi-step OpenAI-compatible tool-calling loop bound to an approved workspace."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from agent.api.workspaces import PendingWriteApproval, WorkspaceApprovalStore
from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.workspace_tools import (
    WorkspacePathDeniedError,
    WorkspaceToolError,
    build_write_proposal,
    list_files,
    read_file,
    search_files,
)

WORKSPACE_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files and directories inside the approved workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Optional relative subdirectory path (empty for root).",
                    },
                    "max_entries": {
                        "type": "integer",
                        "description": "Maximum number of entries to return (1-200).",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file inside the approved workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path of the file to read.",
                    }
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Search for a text query inside files of the approved workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Text to search for.",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum number of matches (1-50).",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_write",
            "description": (
                "Propose creating or modifying a file inside the approved workspace. "
                "Does NOT write to disk directly; queues a unified diff for human approval."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative file path inside the workspace.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Proposed full file content.",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
]


@dataclass(slots=True)
class ToolLoopStep:
    """Compact trace record of a single tool invocation executed during a loop."""

    tool: str
    arguments: dict[str, Any]
    ok: bool
    summary: str


@dataclass(slots=True)
class ToolLoopResult:
    """Final outcome of a multi-step workspace tool-calling run."""

    text: str
    steps: list[ToolLoopStep] = field(default_factory=list)
    approval_ids: list[str] = field(default_factory=list)
    iterations: int = 0
    truncated: bool = False


ChatWithToolsFn = Callable[[list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]]


def _record_audit(
    audit_log: AuditLog | None,
    *,
    actor_id: str,
    action: str,
    outcome: AuditOutcome,
    target: str,
    reason: str = "",
) -> None:
    if audit_log is None:
        return
    try:
        audit_log.append(
            event_type=AuditEventType.FILESYSTEM_ACCESS,
            occurred_at=datetime.now(UTC),
            actor_id=actor_id,
            action=action,
            outcome=outcome,
            resource=target,
            reason=reason or action,
        )
    except Exception:
        return


def _execute_tool(
    *,
    name: str,
    args: dict[str, Any],
    workspace_id: str,
    workspace_name: str,
    root_path: Path,
    approval_store: WorkspaceApprovalStore,
    audit_log: AuditLog | None,
    actor_id: str,
) -> tuple[dict[str, Any], bool, str, str | None]:
    """Execute one workspace tool safely and return (payload, ok, summary, approval_id)."""
    try:
        if name == "list_files":
            rel = str(args.get("path") or "")
            max_entries = max(1, min(int(args.get("max_entries") or 100), 200))
            items = list_files(root_path, rel, max_entries=max_entries)
            _record_audit(
                audit_log,
                actor_id=actor_id,
                action="tool.list_files",
                outcome=AuditOutcome.ALLOWED,
                target=f"{workspace_name}:{rel or '.'}",
            )
            return {"items": items, "total": len(items)}, True, f"{len(items)} entries", None

        if name == "read_file":
            rel = str(args.get("path") or "")
            data = read_file(root_path, rel)
            _record_audit(
                audit_log,
                actor_id=actor_id,
                action="tool.read_file",
                outcome=AuditOutcome.ALLOWED,
                target=f"{workspace_name}:{data['path']}",
            )
            return data, True, f"read {data['path']}", None

        if name == "search_files":
            query = str(args.get("query") or "")
            max_results = max(1, min(int(args.get("max_results") or 30), 50))
            matches = search_files(root_path, query, max_results=max_results)
            _record_audit(
                audit_log,
                actor_id=actor_id,
                action="tool.search_files",
                outcome=AuditOutcome.ALLOWED,
                target=f"{workspace_name}:{query}",
            )
            return (
                {"matches": matches, "total": len(matches)},
                True,
                f"{len(matches)} matches",
                None,
            )

        if name == "propose_write":
            rel = str(args.get("path") or "")
            content = str(args.get("content") or "")
            proposal = build_write_proposal(root_path, rel, content)
            approval_id = str(uuid4())
            approval_store.add(
                PendingWriteApproval(
                    approval_id=approval_id,
                    workspace_id=workspace_id,
                    workspace_name=workspace_name,
                    root_path=str(root_path),
                    rel_path=proposal.path,
                    existed=proposal.existed,
                    diff=proposal.diff,
                    new_content=proposal.new_content,
                    status="pending",
                    created_at=datetime.now(UTC),
                )
            )
            _record_audit(
                audit_log,
                actor_id=actor_id,
                action="tool.propose_write",
                outcome=AuditOutcome.ALLOWED,
                target=f"{workspace_name}:{proposal.path}",
            )
            return (
                {
                    "status": "pending_approval",
                    "approval_id": approval_id,
                    "path": proposal.path,
                    "existed": proposal.existed,
                    "diff": proposal.diff,
                },
                True,
                f"queued approval for {proposal.path}",
                approval_id,
            )

        return {"error": f"Unknown tool '{name}'."}, False, "unknown tool", None

    except WorkspacePathDeniedError as exc:
        _record_audit(
            audit_log,
            actor_id=actor_id,
            action=f"tool.{name}",
            outcome=AuditOutcome.DENIED,
            target=str(args.get("path") or ""),
            reason=str(exc),
        )
        return {"error": str(exc), "code": "path_denied"}, False, str(exc), None
    except WorkspaceToolError as exc:
        return {"error": str(exc), "code": "workspace_error"}, False, str(exc), None
    except Exception as exc:
        return {"error": f"Tool execution error: {exc}"}, False, str(exc), None


def run_workspace_tool_loop(
    *,
    prompt: str,
    workspace_id: str,
    workspace_name: str,
    root_path: Path,
    approval_store: WorkspaceApprovalStore,
    chat_with_tools: ChatWithToolsFn,
    system_prompt: str | None = None,
    audit_log: AuditLog | None = None,
    actor_id: str = "agent",
    max_steps: int = 6,
) -> ToolLoopResult:
    """Run a bounded multi-step tool-calling loop over safe workspace tools.

    `chat_with_tools(messages, tools)` must return an OpenAI-compatible assistant
    message dict containing `content` and optional `tool_calls`.
    """
    messages: list[dict[str, Any]] = []
    if system_prompt and system_prompt.strip():
        messages.append({"role": "system", "content": system_prompt.strip()})
    messages.append({"role": "user", "content": prompt})

    steps: list[ToolLoopStep] = []
    approval_ids: list[str] = []
    bounded_max = max(1, min(max_steps, 12))

    for iteration in range(1, bounded_max + 1):
        assistant_msg = chat_with_tools(messages, WORKSPACE_TOOLS_SCHEMA)
        raw_content = assistant_msg.get("content") or ""
        tool_calls = assistant_msg.get("tool_calls") or []

        if not tool_calls:
            return ToolLoopResult(
                text=str(raw_content),
                steps=steps,
                approval_ids=approval_ids,
                iterations=iteration,
                truncated=False,
            )

        messages.append(
            {
                "role": "assistant",
                "content": raw_content or None,
                "tool_calls": tool_calls,
            }
        )

        for call in tool_calls:
            call_id = str(call.get("id") or uuid4())
            fn = call.get("function") or {}
            tool_name = str(fn.get("name") or "")
            raw_args = fn.get("arguments")
            if isinstance(raw_args, str):
                try:
                    parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                except json.JSONDecodeError:
                    parsed_args = {}
            elif isinstance(raw_args, dict):
                parsed_args = raw_args
            else:
                parsed_args = {}

            payload, ok, summary, approval_id = _execute_tool(
                name=tool_name,
                args=parsed_args,
                workspace_id=workspace_id,
                workspace_name=workspace_name,
                root_path=root_path,
                approval_store=approval_store,
                audit_log=audit_log,
                actor_id=actor_id,
            )
            steps.append(
                ToolLoopStep(
                    tool=tool_name,
                    arguments=parsed_args,
                    ok=ok,
                    summary=summary,
                )
            )
            if approval_id is not None:
                approval_ids.append(approval_id)

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": json.dumps(payload, ensure_ascii=False),
                }
            )

    return ToolLoopResult(
        text="Reached maximum tool-calling iterations without a final response.",
        steps=steps,
        approval_ids=approval_ids,
        iterations=bounded_max,
        truncated=True,
    )
