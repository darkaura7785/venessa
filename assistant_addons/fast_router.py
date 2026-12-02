"""Deterministic first-pass routing for common Vanessa commands.

This module does not call an LLM. Clear local/web actions skip planning latency;
ambiguous requests continue through Vanessa's existing provider and MCP paths.
"""
import re


_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
_NEGATED = re.compile(r"\b(?:don't|do not|never|without)\b", re.I)


def _route(tier, action, **params):
    return {"tier": tier, "action": action, "params": params}


def _requested_browser(text):
    return next((name for name in ("Brave", "Chrome", "Edge", "Firefox")
                 if re.search(rf"\b{name.casefold()}\b", text.casefold())), "Brave")


def classify_command(command, recent_turns=None):
    text = " ".join(str(command or "").strip().split())
    if not text:
        return _route("default", "default")
    lower = text.casefold()
    if _NEGATED.search(lower):
        return _route("default", "default")

    # Messaging through desktop apps is an end-to-end UI workflow; hand it to
    # Hermes with Vanessa's Windows UI MCP tools instead of the legacy planner.
    if re.search(r"\b(snapchat|whats\s*app)\b", lower) and re.search(
        r"\b(send|message|text|tell|reply)\b", lower
    ):
        return _route("hermes", "delegate", task=text)

    if re.search(
        r"\bgo back\b|\b(?:back|go|return|switch) to (?:the )?(?:normal|idle|home|main|assistant)(?: mode| screen)?\b|"
        r"\b(?:close|exit|dismiss|hide) (?:it|this view|(?:the )?(?:dashboard|globe|weather(?: view| dashboard)?|news(?: view| dashboard)?))\b|"
        r"\bstop (?:it|this view|the dashboard|the globe)\b",
        lower,
    ):
        return _route("fast", "close_dashboard")
    weather = re.search(r"\b(?:weather|forecast)\b(?:\s+(?:in|for|at))?\s*(.*)$", text, re.I)
    news = re.search(r"\b(?:news|headlines)\b(?:\s+(?:about|on|for|in|from))?\s*(.*)$", text, re.I)
    if weather or news:
        place = (weather or news).group(1).strip(" ?.! ,")
        place = re.sub(r"^(?:(?:like|there|in|for|about|on|today'?s?|right now|please)\s+)+", "", place, flags=re.I)
        place = re.sub(r"^(?:what(?:'s| is)|tell me|show me|check)\s+", "", place, flags=re.I)
        if place.casefold() in {"", "there", "today", "now", "currently", "the latest"}:
            place = ""
        return _route("fast", "location_dashboard", mode="weather" if weather else "news", place=place)

    if "outlook" in lower and re.search(r"\b(empty|clear)\b.{0,45}\b(deleted items|deleted folder|trash|bin)\b", lower):
        return _route("fast", "outlook_empty_deleted")
    if "outlook" in lower and re.search(r"\b(move|mark|put)\b.{0,70}\b(junk|spam)\b", lower):
        query = re.sub(r"\b(?:in|on)\s+outlook\b", "", text, flags=re.I)
        sender = re.search(r"\b(?:from|by)\s+(.+?)(?:\s+to\s+(?:the\s+)?(?:junk|spam))?[?.!]*$", query, re.I)
        if sender:
            query = sender.group(1)
        else:
            query = "spam"
        query = re.sub(r"\b(?:please|move|mark|put|this|that|email|message|as|to|the|junk|spam)\b", " ", query, flags=re.I)
        return _route("fast", "outlook_junk", query=" ".join(query.split()) or "spam")
    outlook_context = bool(re.search(r"\b(outlook|inbox|emails?|mail)\b", lower))
    ordinal_words = {
        "first": 1, "1st": 1, "one": 1, "second": 2, "2nd": 2, "two": 2,
        "third": 3, "3rd": 3, "three": 3, "fourth": 4, "4th": 4, "four": 4,
        "fifth": 5, "5th": 5, "five": 5, "sixth": 6, "6th": 6,
        "seventh": 7, "7th": 7, "eighth": 8, "8th": 8, "ninth": 9, "9th": 9,
        "tenth": 10, "10th": 10,
    }
    ordinal_match = re.search(
        r"\b(?:the\s+)?(\d{1,2}(?:st|nd|rd|th)?|first|one|second|two|third|three|fourth|four|fifth|five|sixth|seventh|eighth|ninth|tenth)\b",
        lower,
    )
    ordinal = None
    if ordinal_match:
        token = ordinal_match.group(1)
        ordinal = ordinal_words.get(token)
        if ordinal is None:
            digits = re.match(r"\d+", token)
            ordinal = int(digits.group(0)) if digits else None
    message_context = bool(re.search(r"\b(email|mail|message|messages|one)\b", lower))
    if re.search(r"\b(delete|remove|trash)\b", lower) and (outlook_context or message_context):
        if ordinal:
            return _route("fast", "outlook_delete", ordinal=ordinal)
        return _route("fast", "outlook_delete_choices")
    if re.search(r"\b(read|show|check|open|list|get)\b.{0,60}\b(email|emails|inbox|messages?)\b|\b(unread|latest|recent)\b.{0,45}\b(email|emails|messages?)\b", lower) and (outlook_context or "email" in lower):
        unread_only = bool(re.search(r"\bunread\b", lower))
        latest_only = bool(re.search(r"\b(latest|newest|most recent)\b", lower)) and not bool(re.search(r"\b(emails|messages)\b", lower))
        return _route("fast", "outlook_read", unread_only=unread_only, limit=1 if latest_only else 5)

    store_search = re.search(
        r"\b(?:open|launch|start)\s+(?:the\s+)?microsoft\s+store\b"
        r".{0,50}\b(?:and\s+)?(?:then\s+)?(?:search|find)\s+(?:for\s+)?(.+?)[?.!]*$",
        text, re.I,
    )
    if store_search and store_search.group(1).strip():
        return _route("fast", "store_search", query=store_search.group(1).strip())

    # Compound native-app workflows must go straight to Hermes. Do not let the
    # generic planner split “open Store and search …” into an app-open shortcut.
    compound_app_task = re.search(
        r"\b(?:open|launch|start)\s+(?:the\s+)?(?P<app>microsoft\s+store|settings|file\s+explorer|notepad)\b"
        r".{0,70}\b(?:and\s+)?(?:then\s+)?(?P<verb>search|find|look\s+up|install|download)\s+(?P<query>.+?)[?.!]*$",
        text, re.I,
    )
    if compound_app_task:
        return _route("hermes", "delegate", task=text)

    # Clear requests about the currently open page need a live UI read, not an
    # LLM guess about a nonexistent "local tool".
    if re.search(r"\b(?:read|say|speak)\b.{0,60}\b(?:page|web\s?page|website|article)\b|"
                 r"\bread\s+(?:it|this)\s+out(?:\s+(?:loud|aloud))?\b", lower):
        return _route("mcp", "read_page", browser=_requested_browser(lower))
    if re.search(r"\bscroll\b", lower):
        direction = next((name for name in ("down", "up", "left", "right")
                          if re.search(rf"\b{name}\b", lower)), "down")
        count = re.search(r"\b(\d{1,2})\s*(?:pages?|screens?)\b", lower)
        pages = max(1, min(5, int(count.group(1)))) if count else 1
        return _route("mcp", "scroll_page", browser=_requested_browser(lower), direction=direction, pages=pages)

    if re.search(r"\b(lock|lock\s+up)\b.{0,30}\b(screen|computer|pc|workstation)\b|\block\s+screen\b", lower):
        return _route("fast", "lock_screen")
    if re.search(r"\b(cpu|ram|memory usage|disk space|battery status|system status|system resources|device status|pc status|desktop status|status of (?:my )?(?:device|pc|computer))\b", lower):
        return _route("fast", "system_status")
    if re.search(r"\b(volume|mute|unmute)\b", lower) or re.search(
        r"\b(louder|quieter)\b.{0,30}\b(spotify|edge|chrome|firefox|discord|teams|zoom)\b", lower
    ):
        return _route("fast", "volume")
    spotify_transport = bool(re.search(r"\bspotify\b", lower) and re.search(r"\b(play|pause|resume)\b", lower))
    if not spotify_transport:
        if re.search(r"\b(next\s+track|skip\s+(?:this\s+)?track|previous\s+track|last\s+track)\b", lower):
            return _route("fast", "media_control", media_action="next" if re.search(r"\b(next|skip)\b", lower) else "previous")
        if re.search(r"\b(play|pause|resume|toggle)\b.{0,20}\b(media|music|playback)\b|\b(media|music|playback)\b.{0,20}\b(play|pause|resume|toggle)\b", lower):
            return _route("fast", "media_control", media_action="play_pause")

    # Search phrasing with an explicit Brave/browser target is a direct URL
    # launch; no address-bar clicks or repeated UI snapshots are needed.
    search = re.search(
        r"\b(?:search|look\s+up|find)\s+(?:for\s+)?(.+?)\s+(?:in|on|using|with)\s+(?:the\s+)?(?:brave(?:\s+search|\s+browser)?|browser)\s*[?.!]*$",
        text, re.I,
    )
    if not search:
        search = re.search(
            r"\b(?:search|look\s+up|find)\s+(?:brave(?:\s+browser)?\s+for\s+)(.+?)[?.!]*$",
            text, re.I,
        )
    if not search:
        search = re.search(r"\bbrave(?:\s+browser)?\s+search(?:\s+for)?\s+(.+?)[?.!]*$", text, re.I)
    if search:
        query = search.group(1).strip(" \t\r\n\"'")
        if query:
            return _route("fast", "search_brave", query=query)
    search = re.search(
        r"\b(?:search|look\s+up|find)\s+(?:on|in|using|with)\s+(?:the\s+)?brave(?:\s+browser)?\s+(?:for\s+)?(.+?)[?.!]*$",
        text, re.I,
    )
    if search and search.group(1).strip():
        return _route("fast", "search_brave", query=search.group(1).strip())

    online_search = re.search(
        r"\b(?:search|look\s+up|find)\s+(?:the\s+)?(?:web|internet|online)\s+(?:for\s+)?(.+?)[?.!]*$|"
        r"\b(?:search|look\s+up|find)\s+(.+?)\s+(?:online|on\s+the\s+web|on\s+the\s+internet)[?.!]*$",
        text, re.I,
    )
    if online_search:
        query = next((group for group in online_search.groups() if group), "").strip()
        if query:
            return _route("fast", "search_brave", query=query)

    # Opening an explicit URL or bare domain is also a direct Brave launch.
    url = _URL_RE.search(text)
    if url and re.search(r"\b(?:open|visit|go\s+to|navigate\s+to)\b", lower):
        return _route("fast", "open_url", url=url.group(0).rstrip(".,!?;"))
    domain = re.search(r"\b(?:open|visit|go\s+to)\s+(?:the\s+)?((?:www\.)?[a-z0-9-]+\.(?:com|org|net|io|dev|edu|gov|co|in)(?:/[^\s]*)?)\b", text, re.I)
    if domain:
        value = domain.group(1).rstrip(".,!?;")
        return _route("fast", "open_url", url="https://" + value)

    app = re.fullmatch(r"(?:please\s+)?(?:open|launch|start)\s+(?:the\s+)?(.+?)[?.!]*", text, re.I)
    if app and not re.search(r"\b(?:website|web\s?page|result|link|code|file|folder|search)\b", app.group(1), re.I):
        name = app.group(1).strip()
        if name:
            return _route("fast", "launch_app", name=name)

    # Explicit page/app interaction stays on the visible MCP path.
    if re.search(r"\b(?:browser|web\s?page|website|desktop|screen|window|app)\b", lower) and re.search(
        r"\b(?:click|type|fill|submit|scroll|read|inspect|interact|navigate|open|switch)\b", lower
    ):
        return _route("mcp", "desktop_task", task=text)
    return _route("default", "default")
