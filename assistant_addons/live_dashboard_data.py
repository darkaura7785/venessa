"""Data providers for Vanessa's embedded location and device dashboards."""
from __future__ import annotations

import datetime as _dt
import html
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import threading
import time
import subprocess

_rate_lock = threading.Lock()
_last_io = None


def _get_json(url: str, timeout: float = 8.0):
    request = urllib.request.Request(url, headers={"User-Agent": "VanessaDesktop/1.0 (local assistant)"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def geocode(place: str):
    place = " ".join(str(place or "").split())[:160]
    if not place:
        raise ValueError("Enter a city, town, or country.")
    query = urllib.parse.urlencode({"name": place, "count": 8, "language": "en", "format": "json"})
    data = _get_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
    results = data.get("results") or []
    requested_name = place.split(",", 1)[0].strip().casefold()
    exact = [row for row in results if str(row.get("name", "")).casefold() == requested_name]
    context = ",".join(place.split(",")[1:]).strip().casefold()
    if context:
        exact.sort(key=lambda row: context not in ", ".join(str(row.get(k) or "") for k in ("admin1", "country", "country_code")).casefold())
        if exact and context not in ", ".join(str(exact[0].get(k) or "") for k in ("admin1", "country", "country_code")).casefold():
            exact = []
    item = exact[0] if exact else (results[0] if results else None)
    # Some gazetteer entries partially match a famous place (e.g. Bangalore
    # Town in Pakistan for a query of Bangalore). Use Nominatim when the match
    # is not the requested locality name, then rank exact names first.
    if item is None or not exact:
        query = urllib.parse.urlencode({"q": place, "format": "jsonv2", "addressdetails": 1, "limit": 5})
        try:
            nominatim = _get_json(f"https://nominatim.openstreetmap.org/search?{query}")
            if nominatim:
                nominatim.sort(key=lambda row: (
                    str(row.get("name", "")).casefold() != requested_name,
                    not str(row.get("display_name", "")).casefold().startswith(requested_name),
                    len(str(row.get("display_name", "")))))
                best = nominatim[0]
                address = best.get("address") or {}
                item = {"name": best.get("name") or place, "latitude": best.get("lat"),
                        "longitude": best.get("lon"), "country": address.get("country"),
                        "admin1": address.get("state") or address.get("region"),
                        "display_name": best.get("display_name")}
        except Exception:
            if item is None:
                raise
    if item is None:
        raise LookupError(f"No matching place found for {place}.")
    display_name = item.get("display_name") or ", ".join(filter(None, [item.get("name", place), item.get("admin1"), item.get("country")]))
    return {"name": item.get("name", place), "admin1": item.get("admin1"), "country": item.get("country"),
            "display_name": display_name, "latitude": float(item["latitude"]), "longitude": float(item["longitude"])}


def weather(place: str):
    location = geocode(place)
    query = urllib.parse.urlencode({"latitude": location["latitude"], "longitude": location["longitude"],
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,weather_code,wind_speed_10m",
        "hourly": "temperature_2m,precipitation_probability,weather_code", "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max",
        "forecast_days": 7, "timezone": "auto"})
    return {"location": location, "forecast": _get_json(f"https://api.open-meteo.com/v1/forecast?{query}")}


def news(place: str):
    place = " ".join(str(place or "").split())[:160]
    query = urllib.parse.urlencode({"q": place, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    request = urllib.request.Request(f"https://news.google.com/rss/search?{query}", headers={"User-Agent": "VanessaDesktop/1.0"})
    with urllib.request.urlopen(request, timeout=10) as response:
        root = ET.fromstring(response.read())
    stories = []
    for item in root.findall("./channel/item")[:10]:
        title = html.unescape(item.findtext("title") or "").strip()
        source = item.findtext("source") or "Google News"
        description = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
        stories.append({"title": title, "source": source, "url": item.findtext("link"),
                        "published": item.findtext("pubDate"), "summary": " ".join(html.unescape(description).split())[:360]})
    return {"place": place, "stories": stories}


def system_status():
    global _last_io
    import psutil
    now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    tick = time.monotonic()
    net = psutil.net_io_counters()
    disk_io = psutil.disk_io_counters()
    with _rate_lock:
        previous = _last_io
        _last_io = (tick, net.bytes_recv, net.bytes_sent,
                    disk_io.read_bytes if disk_io else 0, disk_io.write_bytes if disk_io else 0)
    elapsed = max(.1, tick - previous[0]) if previous else 1.0
    rates = {"download_bytes_per_sec": max(0, net.bytes_recv - previous[1]) / elapsed if previous else 0,
             "upload_bytes_per_sec": max(0, net.bytes_sent - previous[2]) / elapsed if previous else 0,
             "read_bytes_per_sec": max(0, disk_io.read_bytes - previous[3]) / elapsed if previous and disk_io else 0,
             "write_bytes_per_sec": max(0, disk_io.write_bytes - previous[4]) / elapsed if previous and disk_io else 0}
    try:
        battery = psutil.sensors_battery()
        battery_data = None if battery is None else {"percent": battery.percent, "plugged": battery.power_plugged}
    except Exception:
        battery_data = None
    try:
        temps = psutil.sensors_temperatures() or {}
        temperature = next((entry.current for rows in temps.values() for entry in rows if entry.current is not None), None)
    except Exception:
        temperature = None
    drives = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            drives.append({"mount": part.mountpoint, "total": usage.total, "used": usage.used, "percent": usage.percent})
        except (PermissionError, OSError):
            continue
    protected_names = {"system", "system idle process", "registry", "smss.exe", "csrss.exe", "wininit.exe",
                       "services.exe", "lsass.exe", "winlogon.exe", "explorer.exe", "vanessa.exe"}
    processes = [{"pid": p.info["pid"], "name": p.info["name"], "cpu": p.info["cpu_percent"],
                  "memory": p.info["memory_info"].rss,
                  "protected": p.info["pid"] <= 4 or p.info["pid"] == psutil.Process().pid or
                               str(p.info["name"] or "").casefold() in protected_names}
                 for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"])
                 if p.info.get("memory_info") and p.info.get("pid", 0) > 4 and
                 str(p.info.get("name") or "").casefold() not in protected_names]
    processes.sort(key=lambda p: p["cpu"], reverse=True)
    try:
        from assistant_addons import local_tools
        volume = local_tools.set_master_volume()
    except Exception:
        volume = None
    gpu = None
    try:
        probe = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=1.5, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if probe.returncode == 0 and probe.stdout.strip():
            fields = [part.strip() for part in probe.stdout.splitlines()[0].split(",")]
            gpu = {"name": fields[0], "utilization": float(fields[1]), "memory_used_mb": float(fields[2]),
                   "memory_total_mb": float(fields[3]), "temperature_c": float(fields[4])}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {"time": now, "cpu": psutil.cpu_percent(interval=None), "cores": psutil.cpu_percent(interval=None, percpu=True),
        "frequency_mhz": getattr(psutil.cpu_freq(), "current", None), "temperature_c": temperature,
        "ram": {"total": psutil.virtual_memory().total, "used": psutil.virtual_memory().used, "percent": psutil.virtual_memory().percent},
        "disks": drives, "disk_io": rates, "network": {**net._asdict(), **rates, "connected": any(s.isup for s in psutil.net_if_stats().values())},
        "battery": battery_data, "gpu": gpu, "volume": volume, "processes": processes[:8]}


def system_action(action: str, payload: dict):
    """Allow only explicit dashboard actions; destructive actions require UI confirmation."""
    import ctypes
    action = str(action or "").lower()
    if action in {"volume_up", "volume_down", "mute", "unmute", "media_play_pause", "media_next"}:
        from assistant_addons import local_tools
        if action in {"mute", "unmute"}:
            return local_tools.set_master_volume(mute=action == "mute")
        if action in {"volume_up", "volume_down"}:
            current = local_tools.set_master_volume()
            percent = int(current.get("percent", 50)) + (5 if action == "volume_up" else -5)
            return local_tools.set_master_volume(percent=max(0, min(100, percent)))
        key = 0xB3 if action == "media_play_pause" else 0xB0
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)
        return {"ok": True}
    if action in {"lock", "sleep", "kill_process"} and payload.get("confirmed") is not True:
        return {"error": "Confirm this action in Vanessa before continuing."}
    if action == "lock":
        return {"ok": bool(ctypes.windll.user32.LockWorkStation())}
    if action == "sleep":
        return {"ok": bool(ctypes.windll.powrprof.SetSuspendState(False, True, False))}
    if action == "kill_process":
        import psutil
        pid = int(payload.get("pid", 0))
        if pid <= 4 or pid == psutil.Process().pid:
            return {"error": "This process cannot be stopped from the dashboard."}
        proc = psutil.Process(pid)
        name = proc.name().casefold()
        if name in {"system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "services.exe", "lsass.exe", "winlogon.exe", "explorer.exe"}:
            return {"error": "Windows protects this critical process."}
        name = proc.name()
        proc.terminate()
        return {"ok": True, "pid": pid, "name": name}
    if action == "wifi":
        if payload.get("confirmed") is not True:
            return {"error": "Confirm this action in Vanessa before continuing."}
        try:
            listing = subprocess.run(["netsh", "interface", "show", "interface"], capture_output=True, text=True, timeout=5, check=False,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            line = next((row for row in listing.stdout.splitlines() if re.search(r"\bwi[- ]?fi\b", row, re.I)), None)
            if not line:
                return {"error": "No Wi-Fi adapter was found."}
            parts = line.split()
            name = " ".join(parts[3:])
            if not name:
                return {"error": "Could not identify the Wi-Fi adapter name."}
            enabled = bool(re.search(r"\bEnabled\b", line, re.I))
            desired = "disabled" if enabled else "enabled"
            result = subprocess.run(["netsh", "interface", "set", "interface", f"name={name}", f"admin={desired}"],
                                    capture_output=True, text=True, timeout=8, check=False,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if result.returncode:
                return {"error": "Windows denied changing Wi-Fi adapter state. Vanessa may need administrator access."}
            return {"ok": True, "enabled": not enabled}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"error": f"Wi-Fi toggle failed: {type(exc).__name__}."}
    if action == "bluetooth":
        if payload.get("confirmed") is not True:
            return {"error": "Confirm this action in Vanessa before continuing."}
        command = ("$d=Get-PnpDevice -Class Bluetooth | Where-Object { $_.InstanceId -match '^(USB|PCI)\\\\' -and $_.FriendlyName -match 'Bluetooth|Wireless' } | Select-Object -First 1; "
                   "if(-not $d){throw 'No Bluetooth radio found'}; "
                   "if($d.Status -eq 'OK'){Disable-PnpDevice -InstanceId $d.InstanceId -Confirm:$false -ErrorAction Stop; 'OFF'} "
                   "else{Enable-PnpDevice -InstanceId $d.InstanceId -Confirm:$false -ErrorAction Stop; 'ON'}")
        try:
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                    capture_output=True, text=True, timeout=10, check=False,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if result.returncode:
                detail = result.stderr.strip()
                if "No Bluetooth radio found" in detail:
                    return {"error": "No controllable Bluetooth radio was found."}
                return {"error": "Windows denied Bluetooth control. This action may require Vanessa to run with administrator access."}
            enabled = result.stdout.strip().endswith("ON")
            return {"ok": True, "enabled": enabled}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"error": f"Bluetooth toggle failed: {type(exc).__name__}."}
    return {"error": "Unsupported system action."}
