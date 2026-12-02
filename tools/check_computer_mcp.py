"""Start both configured desktop MCP servers and check their tool registries."""
import asyncio
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from assistant_addons.mcp_client import list_tools


REQUIRED = {
    "cua_driver": {"launch_app", "list_windows", "bring_to_front", "get_window_state", "click", "type_text"},
    "windows_mcp": {"App", "Snapshot", "Click", "Type", "Shortcut"},
}


async def main():
    failed = False
    for server, expected in REQUIRED.items():
        try:
            tools = await list_tools(server)
            available = {tool["name"] for tool in tools}
            missing = sorted(expected - available)
            if missing:
                failed = True
                print(f"{server}: responded with {len(available)} tools; missing {', '.join(missing)}")
            else:
                print(f"{server}: healthy ({len(available)} tools; required controls present)")
        except Exception as exc:
            failed = True
            print(f"{server}: FAILED ({type(exc).__name__}: {exc})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
