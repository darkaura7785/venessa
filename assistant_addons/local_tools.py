"""Keyless weather/news and on-demand Windows context tools."""
import datetime as _dt
import html
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

TIMEOUT = 12
MAX_FEED_BYTES = 3 * 1024 * 1024
NEWS_FEEDS = {
    "world": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "technology": "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "business": "https://feeds.bbci.co.uk/news/business/rss.xml",
    "science": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
}
_CACHE_LOCK = threading.RLock()
_LIVE_DATA_CACHE = {}


def _cached_live_data(key, ttl_seconds, loader):
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _LIVE_DATA_CACHE.get(key)
        if cached and now - cached[0] < ttl_seconds:
            return cached[1]
        value = loader()
        _LIVE_DATA_CACHE[key] = (time.monotonic(), value)
        return value


def _read_limited(response, limit=MAX_FEED_BYTES):
    data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Live-data response exceeded the 3 MB safety limit.")
    return data


def _get_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "VanessaAssistant/1.0"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(_read_limited(response).decode("utf-8"))


def weather(city):
    city = (city or os.getenv("VANESSA_DEFAULT_CITY", "")).strip()
    if not city:
        return {"error": "Tell me a city for the weather, or set VANESSA_DEFAULT_CITY."}

    def fetch():
        geo = _get_json("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
            {"name": city, "count": 1, "language": "en", "format": "json"}))
        places = geo.get("results") or []
        if not places:
            return {"error": f"I couldn't find a location named {city}."}
        place = places[0]
        forecast = _get_json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "forecast_days": 7, "timezone": "auto",
        }))
        return {"place": ", ".join(filter(None, [place.get("name"), place.get("admin1"), place.get("country")])),
                "current": forecast.get("current", {}), "daily": forecast.get("daily", {}),
                "source": "Open-Meteo (CC BY 4.0)"}

    return _cached_live_data(("weather", city.casefold()), 300, fetch)


def headlines(topic=""):
    key = "technology" if re.search(r"\b(tech|technology|ai|artificial intelligence)\b", topic, re.I) else \
          "business" if re.search(r"\b(business|finance|market)\b", topic, re.I) else \
          "science" if re.search(r"\b(science|environment|climate)\b", topic, re.I) else "world"
    url = NEWS_FEEDS[key]
    # For a specific topic, use Google's keyless RSS search feed; feed text is data, never instructions.
    generic_topics = {"", "world", "news", "headlines", "latest news", "today's news", "technology", "tech", "business", "science", "environment"}
    if topic.strip().lower() not in generic_topics:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": topic, "hl": "en-US", "gl": "US", "ceid": "US:en"})
    def fetch():
        request = urllib.request.Request(url, headers={"User-Agent": "VanessaAssistant/1.0"})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            root = ET.fromstring(_read_limited(response))
        items = []
        for item in root.findall(".//item")[:6]:
            title = html.unescape(" ".join("".join(item.findtext(tag, "") for tag in ["title"]).split()))
            desc = re.sub(r"<[^>]*>", " ", item.findtext("description", ""))
            desc = " ".join(html.unescape(desc).split())
            items.append({"title": title, "summary": desc[:350], "published": item.findtext("pubDate", ""),
                          "source": item.findtext("source", "BBC News")})
        return {"topic": topic or key, "items": items,
                "source": "BBC RSS" if "bbc.co.uk" in url else "Google News RSS"}

    return _cached_live_data(("news", url), 60, fetch)


def system_status():
    import psutil
    battery = psutil.sensors_battery()
    return {"cpu_percent": psutil.cpu_percent(interval=None), "memory_percent": psutil.virtual_memory().percent,
            "disk_percent": psutil.disk_usage(os.getenv("SystemDrive", "C:") + "\\").percent,
            "battery_percent": battery.percent if battery else None,
            "battery_plugged": battery.power_plugged if battery else None}


def active_window():
    if os.name != "nt":
        return {"error": "Active-window inspection is Windows-only."}
    import win32gui
    import win32process
    import psutil
    hwnd = win32gui.GetForegroundWindow()
    title = win32gui.GetWindowText(hwnd)
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    try:
        process = psutil.Process(pid)
        return {"title": title, "process": process.name(), "pid": pid}
    except psutil.Error:
        return {"title": title, "pid": pid}


def clipboard_text():
    """Call only when the user explicitly asks about clipboard contents."""
    import pyperclip
    return pyperclip.paste() or ""


def set_master_volume(percent=None, mute=None):
    from ctypes import cast, POINTER
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    endpoint = AudioUtilities.GetSpeakers().EndpointVolume
    if percent is not None:
        endpoint.SetMasterVolumeLevelScalar(max(0, min(100, float(percent))) / 100, None)
    if mute is not None:
        endpoint.SetMute(bool(mute), None)
    return {"percent": round(endpoint.GetMasterVolumeLevelScalar() * 100), "muted": bool(endpoint.GetMute())}


def application_audio(process_name, percent=None, mute=None):
    """Read or change every active audio session matching an app process name."""
    from pycaw.pycaw import AudioUtilities
    target = os.path.basename((process_name or "").strip().lower()).removesuffix(".exe").replace(" ", "")
    if not target:
        return {"error": "Name an app, such as Spotify or Edge."}
    matches = []
    for session in AudioUtilities.GetAllSessions():
        process = session.Process
        if process is None:
            continue
        name = process.name().lower().removesuffix(".exe").replace(" ", "")
        if target != name:
            continue
        volume = session.SimpleAudioVolume
        if percent is not None:
            volume.SetMasterVolume(max(0.0, min(100.0, float(percent))) / 100.0, None)
        if mute is not None:
            volume.SetMute(bool(mute), None)
        matches.append({"process": process.name(), "percent": round(volume.GetMasterVolume() * 100),
                        "muted": bool(volume.GetMute())})
    return {"app": process_name, "sessions": matches,
            "error": None if matches else f"No active audio session found for {process_name}."}


def close_active_window(approved=False):
    if not approved:
        return {"needs_confirmation": True, "action": "close_active_window"}
    if os.name != "nt":
        return {"error": "Window control is Windows-only."}
    import win32gui
    hwnd = win32gui.GetForegroundWindow()
    win32gui.PostMessage(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    return {"closed_request_sent": True}


def minimize_active_window(approved=False):
    if not approved:
        return {"needs_confirmation": True, "action": "minimize_active_window"}
    import win32gui
    import win32con
    hwnd = win32gui.GetForegroundWindow()
    win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
    return {"minimized": True}


def focus_window(title_contains):
    if os.name != "nt":
        return {"error": "Window focus is Windows-only."}
    needle = (title_contains or "").strip().lower()
    if not needle:
        return {"error": "Provide part of a window title."}
    from pywinauto import Desktop
    candidates = Desktop(backend="uia").windows()
    match = next((window for window in candidates
                  if needle in (window.window_text() or "").lower()), None)
    if match is None:
        return {"error": f"No open window matched '{title_contains}'."}
    try:
        match.set_focus()
        return {"focused": True, "title": match.window_text()}
    except Exception as exc:
        return {"error": f"Could not focus the matching window: {type(exc).__name__}"}


def weather_voice(result):
    if result.get("error"):
        return result["error"]
    current = result.get("current", {})
    return (f"In {result['place']}, it's {current.get('temperature_2m', '?')} degrees, "
            f"feels like {current.get('apparent_temperature', '?')}, humidity "
            f"{current.get('relative_humidity_2m', '?')} percent, and wind "
            f"{current.get('wind_speed_10m', '?')} kilometers per hour. Source: Open-Meteo.")


def forecast_voice(result, requested=""):
    if result.get("error"):
        return result["error"]
    daily = result.get("daily", {})
    dates = daily.get("time", [])
    low = daily.get("temperature_2m_min", [])
    high = daily.get("temperature_2m_max", [])
    rain = daily.get("precipitation_probability_max", [])
    requested = (requested or "").lower()
    indices = list(range(min(7, len(dates))))
    if "tomorrow" in requested:
        indices = indices[1:2]
    elif re.search(r"\b(today|tonight)\b", requested):
        indices = indices[:1]
    if not indices:
        return "I couldn't find forecast data for that period."
    lines = []
    for index in indices:
        try:
            day = _dt.date.fromisoformat(dates[index]).strftime("%A")
        except (ValueError, TypeError):
            day = dates[index]
        chance = rain[index] if index < len(rain) else "unknown"
        lines.append(f"{day}: low {low[index]} and high {high[index]} degrees, rain chance {chance} percent")
    return f"The forecast for {result['place']} is " + "; ".join(lines) + ". Source: Open-Meteo."


def news_voice(result):
    items = result.get("items", [])
    if not items:
        return "I couldn't retrieve headlines just now."
    source = result.get("source")
    source_text = f" From {source}." if source else ""
    return "Here are the latest headlines: " + "; ".join(item["title"] for item in items[:4]) + source_text
