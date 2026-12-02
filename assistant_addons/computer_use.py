"""Shared policy helpers for CUA Driver and CursorTouch Windows-MCP."""
from __future__ import annotations

import re
import threading
import asyncio
from contextlib import asynccontextmanager


# UI input is global machine state. Keep only one backend sending input at once,
# including when two assistant requests happen to run on different event loops.
_COMPUTER_ACTION_LOCK = threading.Lock()


def _snake_case(name: str) -> str:
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    name = re.sub(r"[^A-Za-z0-9]+", "_", name)
    return name.strip("_").lower()


def namespaced_name(server: str, tool: str) -> str:
    """Return a collision-free name for a tool exposed to the planner."""
    if server == "cua_driver":
        return "cua_" + _snake_case(tool)
    if server == "windows_mcp":
        return "winmcp_" + _snake_case(tool)
    return tool


def expose_catalog(catalog: list[dict]) -> tuple[list[dict], dict[tuple[str, str], str]]:
    """Namespace computer tools and return exposed-tool -> actual-tool mapping."""
    exposed = []
    raw_names = {}
    for tool in catalog:
        item = dict(tool)
        server = item["server"]
        raw_name = item["name"]
        if server in {"cua_driver", "windows_mcp"}:
            item["name"] = namespaced_name(server, raw_name)
            raw_names[(server, item["name"])] = raw_name
        exposed.append(item)
    return exposed, raw_names


def computer_action_lock():
    """Context manager used around one backend input/control call."""
    return _COMPUTER_ACTION_LOCK


@asynccontextmanager
async def async_computer_action_lock():
    """Serialize desktop input across event loops without blocking their loop."""
    await asyncio.to_thread(_COMPUTER_ACTION_LOCK.acquire)
    try:
        yield
    finally:
        _COMPUTER_ACTION_LOCK.release()


def result_is_error(value) -> bool:
    """Treat MCP errors and structured {error: ...} payloads as failures."""
    if not isinstance(value, dict):
        return False
    if value.get("isError"):
        return True
    structured = value.get("structuredContent")
    if isinstance(structured, dict) and (structured.get("error") or structured.get("isError")):
        return True
    for block in value.get("content", []):
        text = block.get("text") if isinstance(block, dict) else None
        if not text:
            continue
        candidate = text.strip()
        if candidate.startswith("{"):
            try:
                import json
                parsed = json.loads(candidate)
            except (ValueError, TypeError):
                continue
            if isinstance(parsed, dict) and (parsed.get("error") or parsed.get("isError")):
                return True
    return False


_DESTRUCTIVE = re.compile(
    r"\b(delete|deleting|remove|removing|erase|erasing|trash|uninstall|format|wipe|destroy|discard)\b|"
    r"\bclose\b.{0,30}\bunsaved\b|\bunsaved\b.{0,30}\bclose\b|"
    r"\b(send|publish|post|share|purchase|buy|transfer)\b",
    re.I,
)
_SENSITIVE_SUBMIT = re.compile(
    r"\bsubmit\b.{0,80}\b(form|payment|purchase|account|password|credential|token|personal|medical|financial|sensitive)\b|"
    r"\b(form|payment|purchase|account|password|credential|token|personal|medical|financial|sensitive)\b.{0,80}\bsubmit\b",
    re.I,
)


def destructive_computer_action(step: dict) -> bool:
    """Require approval only when a computer step is destructive or submits data."""
    if step.get("server") not in {"cua_driver", "windows_mcp"}:
        return False
    arguments = step.get("arguments", {})
    purpose = str(step.get("purpose", ""))
    text = " ".join((purpose, str(step.get("tool", "")), str(arguments)))
    if _SENSITIVE_SUBMIT.search(text):
        return True
    if not _DESTRUCTIVE.search(text):
        return False
    return True
