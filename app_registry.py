"""Local inventory and explicit launcher for Windows desktop applications."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
REGISTRY_PATH = ROOT / "installed_apps.json"
MAX_SCAN_SECONDS = 12
MAX_EXE_SCAN_SECONDS = 7
MAX_EXE_SCAN_DEPTH = 4
SKIP_DIRS = {"node_modules", ".git", "cache", "caches", "temp", "tmp", "packages", "windowsapps"}


def _add(apps: dict, name: str, command: str, category: str = "application") -> None:
    name, command = str(name or "").strip(), str(command or "").strip()
    if name and command:
        apps.setdefault(name.casefold(), {"name": name, "command": command, "category": category})


def _scan_executables(root: Path, apps: dict, deadline: float) -> None:
    """Index app executables without recursively crawling caches or user data."""
    if not root.is_dir():
        return
    root_depth = len(root.parts)
    for current, directories, filenames in os.walk(root, topdown=True):
        if time.monotonic() >= deadline:
            return
        depth = len(Path(current).parts) - root_depth
        directories[:] = [name for name in directories
                          if name.casefold() not in SKIP_DIRS and depth < MAX_EXE_SCAN_DEPTH]
        for filename in filenames:
            if filename.casefold().endswith(".exe"):
                path = Path(current) / filename
                _add(apps, path.stem, str(path), "executable")


def scan_installed_apps() -> list[dict]:
    apps: dict[str, dict] = {}
    if os.name != "nt":
        return []

    # Start Menu shortcuts include packaged/UWP apps and remain a lightweight,
    # user-visible source of launchable programs.
    start_menu_dirs = [
        Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
        Path(os.environ.get("ProgramData", "")) / r"Microsoft\Windows\Start Menu\Programs",
    ]
    for root in start_menu_dirs:
        if not root.is_dir():
            continue
        try:
            for shortcut in root.rglob("*.lnk"):
                _add(apps, shortcut.stem, str(shortcut), "start-menu")
        except OSError:
            continue

    # Add a bounded executable pass for portable apps and applications without
    # uninstall metadata. Start Menu and registry entries retain priority.
    roots = [Path(os.environ.get(key, "")) for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    roots.append(Path(os.environ.get("APPDATA", "")))
    deadline = time.monotonic() + MAX_EXE_SCAN_SECONDS
    for root in roots:
        _scan_executables(root, apps, deadline)
        if time.monotonic() >= deadline:
            break

    try:
        import winreg
        locations = (
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        )
        for hive, key_path in locations:
            try:
                with winreg.OpenKey(hive, key_path) as parent:
                    for index in range(winreg.QueryInfoKey(parent)[0]):
                        try:
                            with winreg.OpenKey(parent, winreg.EnumKey(parent, index)) as key:
                                name = winreg.QueryValueEx(key, "DisplayName")[0]
                                command = winreg.QueryValueEx(key, "DisplayIcon")[0]
                                command = str(command).split(",", 1)[0].strip().strip('"')
                                if command and Path(command).is_file():
                                    _add(apps, name, command, "installed")
                        except OSError:
                            continue
            except OSError:
                continue
    except ImportError:
        pass

    powershell = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32\WindowsPowerShell\v1.0\powershell.exe"
    script = "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
    try:
        result = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", script],
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=MAX_SCAN_SECONDS, shell=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode == 0 and result.stdout.strip():
            entries = json.loads(result.stdout)
            for item in entries if isinstance(entries, list) else [entries]:
                if isinstance(item, dict):
                    _add(apps, item.get("Name"), "shell:AppsFolder\\" + str(item.get("AppID", "")), "store")
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pass

    records = sorted(apps.values(), key=lambda item: item["name"].casefold())
    REGISTRY_PATH.write_text(json.dumps({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                         "apps": records}, indent=2, ensure_ascii=False), encoding="utf-8")
    return records


def list_installed_apps(refresh: bool = False) -> list[dict]:
    if refresh or not REGISTRY_PATH.is_file():
        return scan_installed_apps()
    try:
        return json.loads(REGISTRY_PATH.read_text(encoding="utf-8")).get("apps", [])
    except (OSError, json.JSONDecodeError):
        return scan_installed_apps()


def launch_installed_app(name: str) -> dict:
    match = next((app for app in list_installed_apps()
                  if app["name"].casefold() == name.strip().casefold()), None)
    if not match:
        return {"error": f"No installed app exactly named {name!r} was found. Refresh the app list first."}
    command = match["command"]
    try:
        if command.startswith("shell:AppsFolder\\"):
            os.startfile(command)
        elif command.lower().endswith(".lnk"):
            os.startfile(command)
        else:
            subprocess.Popen([command], close_fds=True, shell=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {"launched": match["name"], "category": match["category"]}
    except (OSError, ValueError) as error:
        return {"error": f"Could not launch {match['name']}: {error}"}


if __name__ == "__main__":
    print(json.dumps(scan_installed_apps(), indent=2, ensure_ascii=False))
