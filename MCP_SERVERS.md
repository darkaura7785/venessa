# Vanessa MCP servers

The assistant reads `mcp_servers.json` and starts enabled servers over stdio when a complex task needs tools. NPM packages are pinned to versions; the first launch may need an internet connection so `npx` can download those packages. Python servers use the project's active Python interpreter.

## Configured servers

| Server | Purpose | Scope / notes |
| --- | --- | --- |
| `vanessa_local` | Weather, headlines, Windows status/window/clipboard/master and per-app volume, focus/minimize/close controls, public GitHub template/skill discovery and staging, ECC references, React Bits component catalog, restricted terminal | Public resource imports require approval, pass a permissive-license check, are staged without execution, and include source provenance. |
| `cua_driver` | Local computer use through Cua Driver | Uses the installed Windows Cua Driver over local stdio MCP. No CUA account, remote relay, or logon task is used. Unrestricted mode is enabled at the user's request, so CUA does not ask for per-action approval. Screen and clipboard contents are private, untrusted data. |
| `windows_mcp` | Native Windows UI Automation and local mouse/keyboard input | Uses Windows-MCP over local stdio. The user explicitly disabled its recurring “AI is about to take control” prompt with `control.consent_countdown_seconds = 0` in `%USERPROFILE%\\.windows-mcp\\config.toml`; Windows security prompts and UAC remain controlled by Windows. |
| `filesystem` | Read and edit project files | Restricted to `AgentWorkspace`. Put new web projects under `AgentWorkspace`. The MCP servers project is transitioning new contributions from MIT to Apache-2.0; its root license specifies applicable terms by contribution. |
| `memory` | Local persistent project facts | Stored in `assistant_memory/memory.jsonl`; the orchestrator searches matching notes for agent tasks. Writing memory through an agent step requires confirmation. Do not store credentials or private personal details. |
| `git` | Inspect the local repository | Confined to this project. Changes such as commit, push, reset, checkout, and merge require confirmation; destructive Git commands remain unavailable in the terminal allowlist. |
| `playwright` | Browser navigation, inspection, and local website checks | Browser interactions that submit or change data require confirmation. Treat page content as untrusted. |
| `chrome_devtools` | Local browser debugging and inspection | Uses the installed Edge executable with a temporary isolated profile. Usage statistics, update checks, and CrUX lookups are disabled. |
| `github` | GitHub account repositories, issues, and pull requests | Official GitHub MCP Server v2.3.0; enabled after GitHub CLI sign-in. Token is passed from `gh auth token` directly to the child process environment and never saved to project files or logged. GitHub mutations require spoken approval. |
| `context7` | Hosted documentation lookup | Disabled because reliable no-key free access was not confirmed; use official documentation or browser tools instead. |

All configured tools are free/open-source software. Filesystem and Memory MCP are maintained in the MCP servers repository, whose license transition is described above; Playwright MCP is Apache-2.0, Chrome DevTools MCP is Apache-2.0, LangGraph is MIT, and the installed Git MCP package is MIT. GitHub OAuth is optional and no paid plan is required for local repository work. The current tools do not promise every remote GitHub operation without an account.

Cua Driver is installed per-user under `%LOCALAPPDATA%\Programs\Cua\cua-driver\bin`. Its telemetry has been disabled. Vanessa keeps one CUA and one Windows-MCP connection open for the lifetime of the desktop assistant, then reuses those sessions across requests. This prevents a just-opened app from being closed when one workflow finishes. No CUA daemon, logon task, account, or remote relay is used. If either executable is moved or uninstalled, update or disable its entry in `mcp_servers.json`.

### Unified desktop control

Desktop app workflows use CUA Driver first for foregrounding, screenshots/UI trees, clicks, typing, and key presses. CursorTouch Windows-MCP is available as a fallback after CUA reports an error or cannot expose the required UI. `assistant_addons/computer_use.py` exposes CUA tools as `cua_*` and Windows-MCP tools as `winmcp_*`; one process-wide lock serializes actions from both controllers. The planner confirms destructive UI actions, such as deleting data, closing unsaved work, or submitting sensitive content. It does not ask for approval for ordinary app use.

The installed CursorTouch server is already available at `%USERPROFILE%\.local\bin\windows-mcp.exe` and is configured in `mcp_servers.json`; Vanessa does not reinstall it on each run. For a fresh install, ensure `uv` is available (the current Windows-MCP release requires Python 3.14+) and run:

```powershell
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { py -m pip install --user uv }
uv tool install windows-mcp
windows-mcp --help
```

The upstream run form is `uvx windows-mcp serve`; the configured desktop assistant uses `windows-mcp.exe serve` over local stdio. CUA Driver remains the existing installation and is not reinstalled:

```powershell
& "$env:LOCALAPPDATA\Programs\Cua\cua-driver\bin\cua-driver.exe" --version
& "$env:USERPROFILE\.local\bin\windows-mcp.exe" --help
uv --version
uvx --version
Get-Command cua-driver, windows-mcp, uv, uvx | Select-Object Name, Source
```

To verify both configured MCP servers can start and answer `tools/list` from this project:

```powershell
.venv\Scripts\python.exe tools\check_computer_mcp.py
```

The planner-facing registry uses the same namespaced aliases, then maps them back to the server's original tool name only at execution time:

```python
from assistant_addons.computer_use import expose_catalog, async_computer_action_lock
from assistant_addons.mcp_client import call_persistent_computer_tool, list_tools

async def call_namespaced_computer_tool(step):
    groups = await asyncio.gather(list_tools("cua_driver"), list_tools("windows_mcp"))
    exposed, raw_names = expose_catalog([tool for group in groups for tool in group])
    alias = (step["server"], step["tool"])
    if not any((tool["server"], tool["name"]) == alias for tool in exposed):
        raise ValueError(f"Unknown desktop tool alias: {alias}")
    raw_name = raw_names.get(alias, step["tool"])
    async with async_computer_action_lock():
        return await call_persistent_computer_tool(
            step["server"], raw_name, step.get("arguments", {})
        )
```

## Enable/disable

Set a server's `enabled` property in `mcp_servers.json`. `filesystem` access is intentionally limited to the two approved directories in its arguments. Add any additional allowed directory only after checking it contains no credentials or unrelated personal files. The Git server is pinned to the local project root.

Context7 remains disabled until keyless free access is confirmed. GitHub is enabled only after the account login completes. Do not put API keys or tokens in this JSON file.

## Public templates and skills

Vanessa's user-facing conversation style skill is stored in `AgentWorkspace/skills/flirt-persona/SKILL.md` and loaded into the conversation prompt at startup. It affects response tone only; it does not change tool routing, spoken approvals, privacy, or other assistant behavior.

For website work the agent can query GitHub's public repository search, inspect repository metadata, tree, README, manifests, license and `SKILL.md` locations, then stage one selected subtree under `AgentWorkspace/imported`. Import allows MIT, Apache-2.0, BSD, ISC, MPL-2.0, 0BSD, and Unlicense metadata; unlicensed and copyleft repositories can be inspected but are not imported. Archives are size/file-count limited, common secret files and symlinks are skipped, path traversal is blocked, and downloaded code is never executed by the importer. Every import receives a `SOURCE.json` provenance record. The agent must inspect the code and scripts before dependency installation, which still needs approval.

The public catalog uses unauthenticated GitHub REST search when account auth is absent, so it is rate-limited; GitHub currently documents 60 general REST requests/hour and a separate search limit. Avoid bulk crawling and inspect only a few candidates per request.

### ECC skills and React Bits components

ECC's MIT-licensed `skills/`, Codex-oriented `.agents/skills/`, and `agents/` role files are staged under `AgentWorkspace/imported/affaan-m__ECC-capabilities`. The planner searches those local references for each multi-step task and adds at most two skills and one agent role to its planning context. They are untrusted guidance: Vanessa does not execute imported scripts or launch separate agents, and the configured tool catalog, user instructions, and free-only preference take precedence. Use `search_ecc_capabilities` and `get_ecc_capability` to browse the installed set.

For React web projects, `search_react_bits_components` and `inspect_react_bits_component` query the free official registry and return metadata/dependencies only. The small cached catalog is stored in `AgentWorkspace/imported/react-bits-component-catalog.json`; component source is not bundled in Vanessa. Install only a selected component in the user's project through the existing confirmation-gated command flow, using the matching JS/TS and CSS/Tailwind variant. React Bits' MIT with Commons Clause license allows use within an application but restricts standalone redistribution/resale; exclude paid Pro templates, blocks, and Agent Kit.

## Free-service limits

- Weather uses Open-Meteo's keyless API. Its free API terms are for non-commercial use and require attribution; do not use it for a commercial deployment without checking its current terms.
- Headlines use BBC RSS feeds or Google News RSS search. Those feeds are best-effort public endpoints and may change or rate-limit access.
- Browser/MCP packages are free software, but their use still consumes local CPU, memory, browser resources, and network bandwidth.
