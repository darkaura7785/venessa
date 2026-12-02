"""Select configured MCP servers and installed SKILL.md guidance per request."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import threading

from assistant_addons.mcp_client import load_config, ensure_servers_enabled

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_PATH = Path(__file__).with_name("capability_settings.json")
_SKILLS_LOCK = threading.Lock()
_SKILLS = None


def _settings() -> dict:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def relevant_servers(request: str) -> list[str]:
    """Return only enabled MCPs that fit this task; never turn on disabled entries."""
    if not _settings().get("auto_select_enabled_mcps", True):
        return []
    servers = load_config().get("servers", {})
    text = str(request or "").casefold()
    chosen = set()
    if re.search(r"\b(browser|web\s?page|website|brave|chrome|edge|firefox|search|navigate|scroll|form|page)\b", text):
        chosen.update({"playwright", "chrome_devtools", "cua_driver", "windows_mcp"})
    if re.search(r"\b(desktop|screen|window|mouse|keyboard|click|type|application|app|whatsapp|telegram|vscode|vs code)\b", text):
        chosen.update({"cua_driver", "windows_mcp"})
    if re.search(r"\b(file|folder|workspace|document|code|project|read|write|create|edit|save)\b", text):
        chosen.update({"filesystem", "vanessa_local"})
    if re.search(r"\b(git|github|repository|repo|pull request|issue|commit)\b", text):
        chosen.update({"git", "github"})
    if re.search(r"\b(memory|remember|recall|preference|saved note)\b", text):
        chosen.update({"memory_service", "memory"})
    if re.search(r"\b(run|execute|terminal|command|script|install|package)\b", text):
        chosen.add("vanessa_local")
    if not chosen and re.search(r"\b(task|workflow|automation|analyze|inspect)\b", text):
        chosen.update({"vanessa_local", "filesystem"})
    selected = [name for name in servers if name in chosen]
    ensure_servers_enabled(selected)
    enabled_servers = load_config().get("servers", {})
    return [name for name in selected if enabled_servers.get(name, {}).get("enabled", False)]


def _skill_files() -> list[Path]:
    roots = [ROOT / "AgentWorkspace" / "skills"]
    codex = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".codex"
    roots.extend((codex / "skills", codex / "plugins" / "cache"))
    found = []
    for root in roots:
        if not root.is_dir():
            continue
        for current, dirs, files in os.walk(root):
            dirs[:] = [name for name in dirs if name not in {"node_modules", ".git", "__pycache__"}]
            if "SKILL.md" in files:
                found.append(Path(current) / "SKILL.md")
                if len(found) >= 512:
                    return found
    return found


def _skill_index():
    global _SKILLS
    if _SKILLS is not None:
        return _SKILLS
    with _SKILLS_LOCK:
        if _SKILLS is not None:
            return _SKILLS
        indexed = []
        for path in _skill_files():
            try:
                body = path.read_text(encoding="utf-8", errors="replace")[:12000]
            except OSError:
                continue
            name = path.parent.name.replace("-", " ").replace("_", " ")
            description = ""
            match = re.search(r"(?im)^description\s*:\s*(.+)$", body[:2500])
            if match:
                description = match.group(1).strip(" '\"")
            indexed.append({"name": name, "description": description, "path": path, "body": body})
        _SKILLS = indexed
        return indexed


def matching_skill_guidance(request: str) -> str:
    settings = _settings()
    if not settings.get("auto_select_installed_skills", True):
        return ""
    tokens = set(re.findall(r"[a-z0-9+#.]{3,}", str(request or "").casefold()))
    if not tokens:
        return ""
    ranked = []
    for skill in _skill_index():
        signature = f"{skill['name']} {skill['description']}".casefold()
        words = set(re.findall(r"[a-z0-9+#.]{3,}", signature))
        overlap = len(tokens & words)
        # Small task-specific synonyms help match semantic UI requests.
        if re.search(r"\b(browser|webpage|website|scroll|click|form|ui|desktop|screen)\b", request, re.I) and re.search(r"\b(computer|gui|browser|automation|desktop)\b", signature):
            overlap += 3
        if overlap:
            ranked.append((overlap, skill))
    ranked.sort(key=lambda item: (-item[0], item[1]["name"]))
    max_items = max(1, min(5, int(settings.get("skill_guidance_max_items", 3))))
    max_chars = max(500, min(5000, int(settings.get("skill_guidance_max_chars", 3000))))
    chunks = []
    for _score, skill in ranked[:max_items]:
        content = skill["body"].strip()
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) == 3:
                content = parts[2].strip()
        chunks.append(f"SKILL {skill['name']} ({skill['path']}):\n{content[:max_chars]}")
    return "\n\n".join(chunks)[:max_chars * max_items]
