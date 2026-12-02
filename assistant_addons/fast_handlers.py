"""Small, local handlers for actions that do not need an LLM or MCP planner."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import time
from urllib.parse import quote_plus

_LAST_OUTLOOK_MESSAGES = []
_LAST_OUTLOOK_MESSAGES_AT = 0.0


def has_recent_outlook_message_list():
    return bool(_LAST_OUTLOOK_MESSAGES) and time.monotonic() - _LAST_OUTLOOK_MESSAGES_AT < 180


def _brave_executable() -> str | None:
    found = shutil.which("brave.exe") or shutil.which("brave")
    if found and Path(found).is_file():
        return found
    registry_path = Path(__file__).resolve().parents[1] / "installed_apps.json"
    if registry_path.is_file():
        try:
            import json
            apps = json.loads(registry_path.read_text(encoding="utf-8")).get("apps", [])
            app = next((item for item in apps
                        if "brave" in str(item.get("name", "")).casefold()), None)
            command = str((app or {}).get("command", ""))
            if command.lower().endswith("brave.exe") and Path(command).is_file():
                return command
        except (OSError, ValueError, TypeError):
            pass
    roots = (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
             os.environ.get("LOCALAPPDATA"))
    for root in filter(None, roots):
        candidate = Path(root) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"
        if candidate.is_file():
            return str(candidate)
    if os.name == "nt":
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                    try:
                        with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\brave.exe",
                                            0, winreg.KEY_READ | view) as key:
                            value, _ = winreg.QueryValueEx(key, None)
                        if value and Path(value).is_file():
                            return value
                    except OSError:
                        continue
        except ImportError:
            pass
    return None


def _launch(args: list[str]) -> None:
    subprocess.Popen(args, shell=False, close_fds=True,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def launch_brave_search(query: str) -> str:
    query = str(query or "").strip()
    if not query:
        raise ValueError("Search text is empty")
    executable = _brave_executable()
    if not executable:
        raise FileNotFoundError("Brave Browser was not found")
    url = "https://search.brave.com/search?q=" + quote_plus(query)
    _launch([executable, url])
    return f"Opened the Brave search for {query}."


def search_microsoft_store(query: str) -> str:
    """Use the Store's native search URI instead of slow, fragile UI clicks."""
    query = str(query or "").strip()
    if not query:
        raise ValueError("Store search text is empty")
    if os.name != "nt":
        raise OSError("Microsoft Store search is available only on Windows")
    os.startfile("ms-windows-store://search/?query=" + quote_plus(query))
    return f"Searching Microsoft Store for {query}."


def open_url_in_brave(url: str) -> str:
    url = str(url or "").strip()
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError("Only an explicit HTTP or HTTPS URL can be opened")
    executable = _brave_executable()
    if not executable:
        raise FileNotFoundError("Brave Browser was not found")
    _launch([executable, url])
    return f"Opened {url} in Brave."


def launch_app(name: str) -> str:
    """Launch an exact cached app entry or an executable resolved from PATH."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("App name is empty")
    aliases = {
        "brave": "Brave Browser", "brave browser": "Brave Browser",
        "vs code": "Visual Studio Code", "vscode": "Visual Studio Code",
        "visual studio code": "Visual Studio Code",
    }
    canonical = aliases.get(name.casefold(), name)
    registry_path = Path(__file__).resolve().parents[1] / "installed_apps.json"
    if registry_path.is_file():
        try:
            import json
            apps = json.loads(registry_path.read_text(encoding="utf-8")).get("apps", [])
            match = next((item for item in apps
                          if str(item.get("name", "")).casefold() == canonical.casefold()), None)
        except (OSError, ValueError, TypeError):
            match = None
        if match:
            command = str(match.get("command", ""))
            if command.startswith("shell:AppsFolder\\") or command.lower().endswith(".lnk"):
                os.startfile(command)
            else:
                _launch([command])
            return f"Opened {match.get('name', canonical)}."
    executable = shutil.which(name) or shutil.which(name + ".exe")
    if executable:
        _launch([executable])
        return f"Opened {name}."
    if canonical.casefold() in {"brave", "brave browser"}:
        executable = _brave_executable()
        if executable:
            _launch([executable])
            return "Opened Brave Browser."
    raise FileNotFoundError(f"No cached or PATH app matched {name!r}")


def open_vscode_path(path: str) -> str:
    """Open a user-specified folder/file with the VS Code CLI, without editing it."""
    target = Path(path).expanduser()
    code = shutil.which("code.cmd") or shutil.which("code")
    if not code:
        raise FileNotFoundError("The VS Code command-line launcher is not on PATH")
    if not target.exists():
        raise FileNotFoundError(str(target))
    _launch([code, str(target.resolve())])
    return f"Opened {target} in Visual Studio Code."


def control_media(action: str) -> str:
    keys = {"play_pause": "play/pause media", "next": "next track", "previous": "previous track"}
    if action not in keys:
        raise ValueError("Unsupported media action")
    try:
        import keyboard
        keyboard.send(keys[action])
    except Exception:
        # Native virtual-key fallback keeps media control available if the
        # keyboard package cannot access the global input hook.
        import ctypes
        virtual_keys = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}
        if os.name != "nt":
            raise
        key = virtual_keys[action]
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key, 0, 0x0002, 0)
    return {"play_pause": "Toggled media playback.", "next": "Skipped to the next track.",
            "previous": "Went to the previous track."}[action]


def lock_screen() -> str:
    if os.name != "nt":
        raise OSError("Windows lock is only available on Windows")
    import ctypes
    if not ctypes.windll.user32.LockWorkStation():
        raise OSError("Windows could not lock the workstation")
    return "Locked the Windows screen."


def _outlook_session():
    if os.name != "nt":
        raise OSError("Outlook COM automation is only available on Windows")
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        app = win32com.client.Dispatch("Outlook.Application")
        return pythoncom, app.GetNamespace("MAPI")
    except Exception:
        pythoncom.CoUninitialize()
        raise


def read_outlook_mail(unread_only=False, limit=5):
    """Return recent Inbox messages, using COM for classic Outlook and UIA for new Outlook."""
    global _LAST_OUTLOOK_MESSAGES, _LAST_OUTLOOK_MESSAGES_AT
    requested = max(1, min(int(limit), 10))
    try:
        from assistant_addons.outlook_ui import new_outlook_is_open, list_messages
        if new_outlook_is_open():
            if requested == 1 and not unread_only:
                from assistant_addons.outlook_ui import read_latest_message
                latest = read_latest_message()
                results = [latest] if latest else []
            else:
                results = list_messages(requested)
            _LAST_OUTLOOK_MESSAGES = results
            _LAST_OUTLOOK_MESSAGES_AT = time.monotonic()
            return [{key: value for key, value in item.items() if not key.startswith("_")} for item in results]
    except Exception as error:
        print(f"New Outlook UIA read path was unavailable: {type(error).__name__}: {error}", flush=True)
    try:
        pythoncom, namespace = _outlook_session()
        try:
            inbox = namespace.GetDefaultFolder(6)  # olFolderInbox
            items = inbox.Items
            items.Sort("[ReceivedTime]", True)
            results = []
            for index in range(1, min(int(items.Count), 100) + 1):
                item = items.Item(index)
                if unread_only and not bool(getattr(item, "UnRead", False)):
                    continue
                results.append({
                    "sender": str(getattr(item, "SenderName", "") or "Unknown sender"),
                    "subject": str(getattr(item, "Subject", "") or "(no subject)"),
                    "received": str(getattr(item, "ReceivedTime", "") or ""),
                    "body": str(getattr(item, "Body", "") or "").strip()[:1800],
                    "_entry_id": str(getattr(item, "EntryID", "") or ""),
                    "_store_id": str(getattr(getattr(item, "Parent", None), "StoreID", "") or ""),
                })
                if len(results) >= requested:
                    break
            _LAST_OUTLOOK_MESSAGES = results
            _LAST_OUTLOOK_MESSAGES_AT = time.monotonic()
            return [{key: value for key, value in item.items() if not key.startswith("_")} for item in results]
        finally:
            del namespace
            pythoncom.CoUninitialize()
    except Exception as error:
        print(f"Classic Outlook COM path unavailable; trying New Outlook UIA: {type(error).__name__}: {error}", flush=True)
        from assistant_addons.outlook_ui import list_messages
        results = list_messages(requested)
        _LAST_OUTLOOK_MESSAGES = results
        _LAST_OUTLOOK_MESSAGES_AT = time.monotonic()
        return [{key: value for key, value in item.items() if not key.startswith("_")} for item in results]


def delete_outlook_mail_by_number(number):
    """Delete only a message from the last numbered Outlook list."""
    global _LAST_OUTLOOK_MESSAGES, _LAST_OUTLOOK_MESSAGES_AT
    number = int(number)
    if number < 1 or number > 10:
        raise ValueError("Choose an Outlook message number from 1 to 10.")
    if not has_recent_outlook_message_list() or number > len(_LAST_OUTLOOK_MESSAGES):
        return {"needs_list": True, "messages": read_outlook_mail(limit=5)}
    expected = _LAST_OUTLOOK_MESSAGES[number - 1]
    entry_id = expected.get("_entry_id")
    store_id = expected.get("_store_id")
    if entry_id and store_id:
        pythoncom, namespace = _outlook_session()
        try:
            item = namespace.GetItemFromID(entry_id, store_id)
            if (str(getattr(item, "SenderName", "") or "") != expected["sender"] or
                    str(getattr(item, "Subject", "") or "(no subject)") != expected["subject"]):
                return {"stale": True, "messages": read_outlook_mail(limit=5)}
            item.Delete()  # Moves this one item to Outlook's Deleted Items.
            _LAST_OUTLOOK_MESSAGES = []
            _LAST_OUTLOOK_MESSAGES_AT = 0.0
            return {"deleted": True, "sender": expected["sender"], "subject": expected["subject"]}
        except Exception as error:
            print(f"Outlook COM delete unavailable; trying the selected New Outlook row: {type(error).__name__}: {error}", flush=True)
        finally:
            del namespace
            pythoncom.CoUninitialize()
    try:
        from assistant_addons.outlook_ui import delete_numbered_message
        result = delete_numbered_message(number)
        if result.get("deleted"):
            _LAST_OUTLOOK_MESSAGES = []
            _LAST_OUTLOOK_MESSAGES_AT = 0.0
        return result
    except Exception as error:
        raise RuntimeError(f"Could not delete the selected Outlook message: {type(error).__name__}: {error}") from error


def outlook_compose(recipient, subject, body, *, send=False, confirm=None):
    """Create an Outlook draft, or send after the caller handles its preview."""
    if not str(recipient or "").strip() or not str(body or "").strip():
        raise ValueError("An Outlook recipient and message body are required")
    pythoncom, namespace = _outlook_session()
    try:
        item = namespace.Application.CreateItem(0)  # olMailItem
        item.To = str(recipient).strip()
        item.Subject = str(subject or "")
        item.Body = str(body)
        if send:
            preview = str(body)[:500] + ("…" if len(str(body)) > 500 else "")
            if not confirm or not confirm(f"send Outlook email to {recipient}; subject {subject}; message: {preview}"):
                return {"sent": False, "cancelled": True}
            try:
                item.Send()
            except Exception:
                if not bool(getattr(item, "Sent", False)):
                    raise
            return {"sent": True, "recipient": str(recipient), "subject": str(subject or "")}
        item.Save()
        return {"draft_saved": True, "recipient": str(recipient), "subject": str(subject or "")}
    finally:
        del namespace
        pythoncom.CoUninitialize()


def forward_outlook_mail(query, recipient, *, send=False, confirm=None):
    """Forward the newest Inbox item matching the given sender/subject text."""
    query = str(query or "").strip().casefold()
    if not query or not str(recipient or "").strip():
        raise ValueError("Provide a sender/subject search and a recipient")
    pythoncom, namespace = _outlook_session()
    try:
        items = namespace.GetDefaultFolder(6).Items
        items.Sort("[ReceivedTime]", True)
        source = None
        for index in range(1, min(int(items.Count), 200) + 1):
            candidate = items.Item(index)
            haystack = f"{getattr(candidate, 'Subject', '')} {getattr(candidate, 'SenderName', '')} {getattr(candidate, 'SenderEmailAddress', '')}".casefold()
            if query in haystack:
                source = candidate
                break
        if source is None:
            return {"forwarded": False, "not_found": True}
        forward = source.Forward()
        forward.To = str(recipient).strip()
        if send:
            preview = str(getattr(source, "Body", "") or "")[:400]
            if not confirm or not confirm(f"forward Outlook email '{getattr(source, 'Subject', '')}' to {recipient}; preview: {preview}"):
                return {"forwarded": False, "cancelled": True}
            forward.Send()
            return {"forwarded": True, "subject": str(getattr(source, "Subject", "") or "")}
        forward.Save()
        return {"draft_saved": True, "subject": str(getattr(source, "Subject", "") or "")}
    finally:
        del namespace
        pythoncom.CoUninitialize()


def move_outlook_mail_to_junk(query, *, confirm=None):
    query = str(query or "").strip().casefold()
    if not query:
        raise ValueError("Provide a sender or subject to find the Outlook message")
    pythoncom, namespace = _outlook_session()
    try:
        inbox = namespace.GetDefaultFolder(6)
        items = inbox.Items
        items.Sort("[ReceivedTime]", True)
        target = None
        for index in range(1, min(int(items.Count), 200) + 1):
            candidate = items.Item(index)
            if query in f"{getattr(candidate, 'Subject', '')} {getattr(candidate, 'SenderName', '')}".casefold():
                target = candidate
                break
        if target is None:
            return {"moved": False, "not_found": True}
        description = f"move Outlook email '{getattr(target, 'Subject', '')}' from {getattr(target, 'SenderName', '')} to Junk"
        if not confirm or not confirm(description):
            return {"moved": False, "cancelled": True}
        target.Move(namespace.GetDefaultFolder(23))  # olFolderJunk
        return {"moved": True, "subject": str(getattr(target, "Subject", "") or "")}
    finally:
        del namespace
        pythoncom.CoUninitialize()


def empty_outlook_deleted_items(*, confirm=None):
    pythoncom, namespace = _outlook_session()
    try:
        folder = namespace.GetDefaultFolder(3)  # olFolderDeletedItems
        count = int(folder.Items.Count)
        if not count:
            return {"deleted": 0}
        if not confirm or not confirm(f"permanently empty {count} items from Outlook Deleted Items"):
            return {"deleted": 0, "cancelled": True}
        removed = 0
        while int(folder.Items.Count) > 0:
            folder.Items.Item(1).Delete()
            removed += 1
        return {"deleted": removed}
    finally:
        del namespace
        pythoncom.CoUninitialize()
