"""Small stdio MCP client for configured local, open-source servers."""
import asyncio
from contextlib import AsyncExitStack
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "mcp_servers.json"
_AUTO_ENABLEABLE_SERVERS = {
    "vanessa_local", "cua_driver", "windows_mcp", "filesystem", "memory",
    "memory_service", "git", "playwright", "chrome_devtools",
}
_CONFIG_LOCK = threading.RLock()


def load_config():
    with CONFIG_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def ensure_servers_enabled(server_names):
    """Persistently enable requested, configured local MCPs on first use.

    This only changes the existing server's enabled flag. Intentionally
    disabled keyed/remote entries (for example Context7 and GitHub) are excluded.
    """
    names = set(server_names or ()) & _AUTO_ENABLEABLE_SERVERS
    if not names:
        return []
    with _CONFIG_LOCK:
        config = load_config()
        servers = config.get("servers", {})
        enabled_now = []
        changed = False
        for name in names:
            entry = servers.get(name)
            if not isinstance(entry, dict):
                continue
            enabled_now.append(name)
            if not entry.get("enabled", False):
                entry["enabled"] = True
                changed = True
        if changed:
            temporary = CONFIG_PATH.with_suffix(CONFIG_PATH.suffix + ".tmp")
            temporary.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(temporary, CONFIG_PATH)
        return enabled_now


def _expand(value):
    if isinstance(value, list):
        return [_expand(item) for item in value]
    if isinstance(value, dict):
        return {key: _expand(item) for key, item in value.items()}
    if not isinstance(value, str):
        return value
    if value == "${GITHUB_CLI_TOKEN}":
        executable = "gh.exe" if os.name == "nt" else "gh"
        try:
            result = subprocess.run([executable, "auth", "token", "--hostname", "github.com"],
                                    capture_output=True, text=True, timeout=10, shell=False,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError("GitHub MCP needs GitHub CLI authentication. Run `gh auth login --hostname github.com --web --scopes repo`. No token was printed or saved by Vanessa.") from exc
        token = result.stdout.strip()
        if result.returncode != 0 or not token:
            raise RuntimeError("GitHub MCP is enabled but GitHub CLI is not authenticated. Run `gh auth login --hostname github.com --web --scopes repo`. No token was printed or saved by Vanessa.")
        return token
    return value.replace("${PROJECT_ROOT}", str(ROOT)).replace("${PYTHON}", sys.executable)


def _server_parameters(server):
    env = os.environ.copy()
    env.update({str(k): str(_expand(v)) for k, v in server.get("env", {}).items()})
    return StdioServerParameters(
        command=_expand(server["command"]), args=_expand(server.get("args", [])), env=env,
        cwd=_expand(server.get("cwd")),
    )


async def list_tools(server_name=None, server_names=None):
    results = []
    config = load_config().get("servers", {})
    selected_names = None if server_names is None else set(server_names)
    for name, server in config.items():
        if (not server.get("enabled", False)
                or (server_name and name != server_name)
                or (selected_names is not None and name not in selected_names)):
            continue
        async with stdio_client(_server_parameters(server)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                results.extend({"server": name, "name": item.name,
                                "description": item.description or "",
                                "inputSchema": item.input_schema}
                               for item in tools.tools)
    return results


async def call_tool(server_name, tool_name, arguments):
    async with MCPClientPool() as pool:
        return await pool.call_tool(server_name, tool_name, arguments)


class MCPClientPool:
    """Keep stdio server processes alive throughout a multi-tool workflow."""
    def __init__(self):
        self._stack = AsyncExitStack()
        self._sessions = {}

    async def __aenter__(self):
        await self._stack.__aenter__()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return await self._stack.__aexit__(exc_type, exc, tb)

    async def _session(self, server_name):
        if server_name in self._sessions:
            return self._sessions[server_name]
        server = load_config().get("servers", {}).get(server_name)
        if not server or not server.get("enabled", False):
            raise RuntimeError(f"MCP server '{server_name}' is disabled or not configured")
        read, write = await self._stack.enter_async_context(stdio_client(_server_parameters(server)))
        session = await self._stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        self._sessions[server_name] = session
        return session

    async def call_tool(self, server_name, tool_name, arguments):
        session = await self._session(server_name)
        result = await session.call_tool(tool_name, arguments)
        # Keep structuredContent: CUA returns PIDs, HWNDs, element tokens and
        # window arrays there. Dropping it made later UI actions impossible to
        # target even when tools/list and the first call had succeeded.
        structured = getattr(result, "structured_content", None)
        if structured is None:
            structured = getattr(result, "structuredContent", None)
        return {
            "isError": bool(result.is_error),
            "content": [block.model_dump(mode="json", exclude_none=True) for block in result.content],
            "structuredContent": structured,
        }


class _PersistentMCPClientPool:
    """Own one MCP connection on a background loop for session-based tools.

    CUA Driver ties app/session lifetime to its MCP connection. Keep that
    connection alive across Vanessa workflows so apps do not close when each
    individual workflow returns.
    """
    def __init__(self, server_name):
        self.server_name = server_name
        self._ready = threading.Event()
        self._startup_error = None
        self._loop = None
        self._pool = None
        self._thread = threading.Thread(
            target=self._run_loop, name=f"vanessa-mcp-{server_name}", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(20):
            raise TimeoutError(f"Timed out starting the persistent {server_name} MCP connection")
        if self._startup_error:
            raise RuntimeError(f"Could not start persistent {server_name} MCP connection") from self._startup_error

    def _run_loop(self):
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            pool = MCPClientPool()
            loop.run_until_complete(pool.__aenter__())
            self._pool = pool
        except BaseException as exc:
            self._startup_error = exc
            self._ready.set()
            loop.close()
            return
        self._ready.set()
        loop.run_forever()
        loop.close()

    async def call_tool(self, tool_name, arguments):
        if not self._ready.is_set():
            if not self._ready.wait(20):
                raise TimeoutError(f"Timed out starting the persistent {self.server_name} MCP connection")
        if self._startup_error:
            raise RuntimeError(f"Persistent {self.server_name} MCP connection failed to start") from self._startup_error
        future = asyncio.run_coroutine_threadsafe(
            self._pool.call_tool(self.server_name, tool_name, arguments), self._loop
        )
        return await asyncio.wrap_future(future)


_PERSISTENT_COMPUTER_CLIENTS = {}
_PERSISTENT_COMPUTER_CLIENTS_LOCK = threading.Lock()
_PERSISTENT_SERVICE_CLIENTS = {}
_PERSISTENT_SERVICE_CLIENTS_LOCK = threading.Lock()


async def call_persistent_computer_tool(server_name, tool_name, arguments):
    """Call a desktop controller on a long-lived connection across workflows."""
    if server_name not in {"cua_driver", "windows_mcp"}:
        raise ValueError(f"'{server_name}' is not a desktop-control MCP server")
    ensure_servers_enabled({server_name})
    with _PERSISTENT_COMPUTER_CLIENTS_LOCK:
        client = _PERSISTENT_COMPUTER_CLIENTS.get(server_name)
        if client is None:
            client = _PersistentMCPClientPool(server_name)
            _PERSISTENT_COMPUTER_CLIENTS[server_name] = client
    return await client.call_tool(tool_name, arguments)


async def call_persistent_service_tool(server_name, tool_name, arguments):
    """Call a configured, enabled local service over a reusable stdio session."""
    if server_name != "memory_service":
        raise ValueError(f"'{server_name}' is not an approved persistent local service")
    ensure_servers_enabled({server_name})
    server = load_config().get("servers", {}).get(server_name)
    if not server or not server.get("enabled", False):
        raise RuntimeError(f"MCP server '{server_name}' is disabled or not configured")
    with _PERSISTENT_SERVICE_CLIENTS_LOCK:
        client = _PERSISTENT_SERVICE_CLIENTS.get(server_name)
        if client is None:
            client = _PersistentMCPClientPool(server_name)
            _PERSISTENT_SERVICE_CLIENTS[server_name] = client
    return await client.call_tool(tool_name, arguments)


def call_tool_sync(server_name, tool_name, arguments):
    return asyncio.run(call_tool(server_name, tool_name, arguments))
