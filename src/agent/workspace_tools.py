"""Safe, workspace-scoped file tools with path confinement, sensitive-file blocking, and diffs."""

from __future__ import annotations

import difflib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

_MAX_READ_BYTES = 100_000
_MAX_SEARCH_FILES = 500
_MAX_SEARCH_RESULTS = 50
_SKIP_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", "node_modules", ".ruff_cache"})
_SENSITIVE_FILENAMES = frozenset(
    {
        ".env",
        "id_rsa",
        "id_ed25519",
        "credentials.json",
        "secrets.json",
    }
)
_SENSITIVE_SUFFIXES = frozenset({".pem", ".key", ".pfx", ".p12", ".db", ".sqlite", ".sqlite3"})


class WorkspaceToolError(ValueError):
    """Base error for workspace-scoped file tool operations."""


class WorkspacePathDeniedError(WorkspaceToolError):
    """Raised when a path escapes the workspace or targets a sensitive/blocked file."""


def _is_sensitive_path(rel_path: Path) -> bool:
    for part in rel_path.parts:
        low = part.lower()
        if low == ".git" or low == ".env" or low.startswith(".env."):
            return True
    name_low = rel_path.name.lower()
    if name_low in _SENSITIVE_FILENAMES:
        return True
    if name_low == ".env.example":
        return False
    return rel_path.suffix.lower() in _SENSITIVE_SUFFIXES


def resolve_safe_path(workspace_root: Path, rel_path: str) -> Path:
    """Resolve a relative path within workspace_root, blocking escapes and sensitive files."""
    if not isinstance(rel_path, str):
        raise WorkspacePathDeniedError("Path must be a string.")
    cleaned = rel_path.strip().replace("\\", "/")
    if "\x00" in cleaned:
        raise WorkspacePathDeniedError("Path contains null bytes.")
    raw = Path(cleaned) if cleaned else Path(".")
    if raw.is_absolute():
        raise WorkspacePathDeniedError("Absolute paths are not allowed inside a workspace.")
    if ".." in raw.parts:
        raise WorkspacePathDeniedError("Parent directory traversal ('..') is not allowed.")

    root_resolved = workspace_root.resolve()
    if not root_resolved.exists() or not root_resolved.is_dir():
        raise WorkspaceToolError("Workspace directory does not exist.")

    candidate = (root_resolved / raw).resolve()
    try:
        rel_resolved = candidate.relative_to(root_resolved)
    except ValueError:
        raise WorkspacePathDeniedError("Path escapes the configured workspace root.") from None

    if rel_resolved.parts and _is_sensitive_path(rel_resolved):
        raise WorkspacePathDeniedError(f"Access to sensitive file '{rel_resolved}' is blocked.")

    return candidate


def list_files(workspace_root: Path, rel_path: str = "", *, max_entries: int = 200) -> list[dict]:
    """List files and directories under a safe workspace path."""
    target = resolve_safe_path(workspace_root, rel_path)
    root_resolved = workspace_root.resolve()
    if not target.exists():
        raise WorkspaceToolError("Target path does not exist.")
    if not target.is_dir():
        raise WorkspaceToolError("Target path is not a directory.")

    items: list[dict] = []
    for entry in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if len(items) >= max_entries:
            break
        if entry.name in _SKIP_DIRS:
            continue
        rel = entry.resolve().relative_to(root_resolved)
        if _is_sensitive_path(rel):
            continue
        items.append(
            {
                "path": rel.as_posix(),
                "is_dir": entry.is_dir(),
                "size_bytes": 0 if entry.is_dir() else entry.stat().st_size,
            }
        )
    return items


def read_file(
    workspace_root: Path,
    rel_path: str,
    *,
    max_bytes: int = _MAX_READ_BYTES,
) -> dict:
    """Read a UTF-8 text file safely inside the workspace root."""
    if not rel_path.strip():
        raise WorkspacePathDeniedError("A file path is required.")
    target = resolve_safe_path(workspace_root, rel_path)
    if not target.exists() or not target.is_file():
        raise WorkspaceToolError("File not found.")
    size = target.stat().st_size
    if size > max_bytes:
        raise WorkspaceToolError(f"File exceeds maximum allowed size ({max_bytes} bytes).")
    content = target.read_text(encoding="utf-8", errors="replace")
    rel = target.resolve().relative_to(workspace_root.resolve())
    return {
        "path": rel.as_posix(),
        "size_bytes": size,
        "content": content,
    }


def search_files(
    workspace_root: Path,
    query: str,
    *,
    max_results: int = _MAX_SEARCH_RESULTS,
) -> list[dict]:
    """Case-insensitive literal search inside non-sensitive text files of the workspace."""
    needle = query.strip()
    if not needle:
        raise WorkspaceToolError("Search query must not be empty.")
    needle_low = needle.lower()
    root_resolved = workspace_root.resolve()
    matches: list[dict] = []
    scanned = 0

    for dirpath, dirnames, filenames in os.walk(root_resolved):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for fname in sorted(filenames):
            if scanned >= _MAX_SEARCH_FILES or len(matches) >= max_results:
                return matches
            full_path = Path(dirpath) / fname
            try:
                rel = full_path.resolve().relative_to(root_resolved)
            except ValueError:
                continue
            if _is_sensitive_path(rel):
                continue
            try:
                if full_path.stat().st_size > _MAX_READ_BYTES:
                    continue
                text = full_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            scanned += 1
            for lineno, line in enumerate(text.splitlines(), start=1):
                if needle_low in line.lower():
                    matches.append(
                        {
                            "path": rel.as_posix(),
                            "line": lineno,
                            "snippet": line[:240],
                        }
                    )
                    if len(matches) >= max_results:
                        return matches
    return matches


@dataclass(frozen=True, slots=True)
class WriteProposal:
    """Preview of a proposed file modification awaiting human approval."""

    path: str
    existed: bool
    diff: str
    new_content: str


def build_write_proposal(workspace_root: Path, rel_path: str, new_content: str) -> WriteProposal:
    """Generate a unified diff preview for a proposed write without touching disk."""
    if not rel_path.strip():
        raise WorkspacePathDeniedError("A file path is required.")
    target = resolve_safe_path(workspace_root, rel_path)
    rel = target.relative_to(workspace_root.resolve()).as_posix()
    existed = target.exists() and target.is_file()
    old_text = target.read_text(encoding="utf-8", errors="replace") if existed else ""
    diff_lines = difflib.unified_diff(
        old_text.splitlines(keepends=True),
        new_content.splitlines(keepends=True),
        fromfile=f"a/{rel}",
        tofile=f"b/{rel}",
    )
    return WriteProposal(
        path=rel,
        existed=existed,
        diff="".join(diff_lines),
        new_content=new_content,
    )


def apply_write_with_backup(workspace_root: Path, rel_path: str, new_content: str) -> dict:
    """Write a file safely inside the workspace, saving a .agent.bak copy when overwriting."""
    target = resolve_safe_path(workspace_root, rel_path)
    root_resolved = workspace_root.resolve()
    rel = target.relative_to(root_resolved).as_posix()
    backup_rel: str | None = None
    if target.exists() and target.is_file():
        backup_path = target.with_name(f"{target.name}.agent.bak")
        shutil.copy2(target, backup_path)
        backup_rel = backup_path.relative_to(root_resolved).as_posix()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_content, encoding="utf-8")
    return {
        "path": rel,
        "backup_path": backup_rel,
        "size_bytes": len(new_content.encode("utf-8")),
    }
