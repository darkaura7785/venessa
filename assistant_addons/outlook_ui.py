"""Outlook New UI Automation fallback for the WebView-based Windows client."""
from __future__ import annotations

import os
import re
import time

_LAST_ROWS = []


def new_outlook_is_open():
    """Detect the WebView-based Outlook window that has no COM object model."""
    try:
        from pywinauto import Desktop
        import psutil
        for window in Desktop(backend="uia").windows():
            if "outlook" not in str(window.window_text() or "").casefold() or not window.is_visible():
                continue
            try:
                process_name = psutil.Process(window.process_id()).name().casefold()
            except Exception:
                process_name = ""
            if process_name in {"olk.exe", "outlooknew.exe"} or "new outlook" in window.window_text().casefold():
                return True
    except Exception:
        return False
    return False


def _text(control):
    values = []
    try:
        values.append(str(control.element_info.name or ""))
    except Exception:
        pass
    try:
        values.append(str(control.window_text() or ""))
    except Exception:
        pass
    try:
        for child in control.descendants(control_type="Text"):
            label = str(child.element_info.name or child.window_text() or "").strip()
            if label:
                values.append(label)
    except Exception:
        pass
    return "\n".join(dict.fromkeys(value.strip() for value in values if value.strip()))


def _window(open_if_missing=True):
    from pywinauto import Desktop

    desktop = Desktop(backend="uia")
    candidates = []
    for item in desktop.windows():
        title = str(item.window_text() or "")
        if "outlook" not in title.casefold() or not item.is_visible():
            continue
        try:
            rect = item.rectangle()
            area = rect.width() * rect.height()
        except Exception:
            area = 0
        candidates.append((area, item))
    if candidates:
        window = max(candidates, key=lambda pair: pair[0])[1]
        window.set_focus()
        return window
    if not open_if_missing or os.name != "nt":
        raise RuntimeError("The Outlook window is not open.")
    os.startfile("outlook:")
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        time.sleep(0.35)
        try:
            return _window(open_if_missing=False)
        except Exception:
            continue
    raise RuntimeError("New Outlook did not open or expose its window controls.")


def _mail_rows(window, limit=10):
    bounds = window.rectangle()
    width, height = bounds.width(), bounds.height()
    rows = []
    # New Outlook exposes each inbox row as a UI Automation list item/data item.
    # Keep candidates in the center message-list column shown in the supplied UI.
    for control_type in ("DataItem", "ListItem", "Group"):
        try:
            controls = window.descendants(control_type=control_type)
        except Exception:
            controls = []
        for control in controls:
            try:
                rect = control.rectangle()
                x = rect.left - bounds.left
                y = rect.top - bounds.top
                if not (width * .18 <= x <= width * .60 and
                        height * .18 <= y <= height * .98 and 24 <= rect.height() <= 180):
                    continue
                label = _text(control)
                if not label or len(label) < 4:
                    continue
                # Outlook may inject sponsored placements above Inbox mail;
                # they are not messages and must not affect numbered actions.
                if any(line.strip().casefold() in {"ad", "sponsored", "sponsored content"}
                       for line in label.splitlines()):
                    continue
                if any(abs(rect.top - prior[0]) <= 5 for prior in rows):
                    continue
                rows.append((rect.top, control, label, rect))
            except Exception:
                continue
        if rows:
            break
    rows.sort(key=lambda row: row[0])
    return rows[:max(1, min(int(limit), 10))]


def _open_inbox(window):
    bounds = window.rectangle()
    try:
        controls = window.descendants()
    except Exception:
        return
    inbox = None
    for control in controls:
        try:
            label = _text(control).splitlines()[0].strip().casefold()
            rect = control.rectangle()
            if (label == "inbox" or label.startswith("inbox ")) and rect.left < bounds.left + bounds.width() * .28:
                inbox = control
                break
        except Exception:
            continue
    if inbox:
        try:
            inbox.click_input()
            time.sleep(0.25)
        except Exception:
            pass


def _parse_row(label, number):
    lines = [re.sub(r"\s+", " ", line).strip() for line in label.splitlines() if line.strip()]
    # Flatten repeated UIA names from nested controls while retaining sender,
    # subject and preview in the order presented in Outlook's message list.
    lines = list(dict.fromkeys(lines))
    sender = lines[0] if lines else "Unknown sender"
    subject = lines[1] if len(lines) > 1 else "(subject not exposed by Outlook UI)"
    received_match = re.search(r"\b\d{1,2}:\d{2}(?:\s?[ap]m)?\b", " ".join(lines), re.I)
    preview = " ".join(lines[2:])[:350]
    return {"number": number, "sender": sender[:120], "subject": subject[:220],
            "received": received_match.group(0) if received_match else "", "body": preview,
            "_ui_label": label[:1600]}


def list_messages(limit=5):
    global _LAST_ROWS
    window = _window()
    _open_inbox(window)
    rows = _mail_rows(window, limit)
    _LAST_ROWS = rows
    return [_parse_row(row[2], number) for number, row in enumerate(rows, 1)]


def read_latest_message():
    global _LAST_ROWS
    window = _window()
    _open_inbox(window)
    rows = _mail_rows(window, 1)
    if not rows:
        return None
    _LAST_ROWS = rows
    row = rows[0]
    parsed = _parse_row(row[2], 1)
    row[1].double_click_input()
    time.sleep(0.7)
    # Some Outlook builds open the message in a separate inspector window.
    try:
        from pywinauto import Desktop
        inspectors = [candidate for candidate in Desktop(backend="uia").windows()
                      if candidate.is_visible() and candidate.handle != window.handle
                      and "outlook" in str(candidate.window_text() or "").casefold()]
        if inspectors:
            inspector = max(inspectors, key=lambda item: item.rectangle().width() * item.rectangle().height())
            opened_text = _text(inspector)
            if opened_text:
                parsed["body"] = opened_text[:2200]
            try:
                inspector.close()
            except Exception:
                pass
    except Exception:
        pass
    # The selected message is displayed in Outlook's right-hand reading pane.
    try:
        bounds = window.rectangle()
        text_controls = window.descendants(control_type="Text")
        body_parts = []
        for control in text_controls:
            try:
                rect = control.rectangle()
                if rect.left < bounds.left + bounds.width() * .55:
                    continue
                value = str(control.element_info.name or control.window_text() or "").strip()
                if value and value.casefold() not in {"reply", "forward", "delete", "archive"}:
                    body_parts.append(value)
            except Exception:
                continue
        body = "\n".join(dict.fromkeys(body_parts))
        if body:
            parsed["body"] = body[:2200]
    except Exception:
        pass
    return parsed


def delete_numbered_message(number):
    number = int(number)
    if number < 1 or number > 10:
        raise ValueError("Choose a message number from 1 to 10.")
    if not _LAST_ROWS or number > len(_LAST_ROWS):
        return {"needs_list": True, "messages": list_messages(5)}
    expected = _parse_row(_LAST_ROWS[number - 1][2], number)
    window = _window()
    _open_inbox(window)
    fresh = _mail_rows(window, max(5, number))
    if number > len(fresh):
        return {"stale": True}
    current = _parse_row(fresh[number - 1][2], number)
    if current["sender"] != expected["sender"] or current["subject"] != expected["subject"]:
        return {"stale": True, "messages": list_messages(5)}
    fresh[number - 1][1].click_input()
    time.sleep(0.2)
    window.type_keys("{DELETE}")
    time.sleep(0.5)
    after = _mail_rows(window, 10)
    still_present = any(
        _parse_row(row[2], index + 1)["sender"] == expected["sender"] and
        _parse_row(row[2], index + 1)["subject"] == expected["subject"]
        for index, row in enumerate(after)
    )
    return {"deleted": not still_present, "sender": expected["sender"], "subject": expected["subject"]}


def compose_email(recipient, subject, body, *, send=False):
    window = _window()
    try:
        buttons = window.descendants(control_type="Button")
    except Exception:
        buttons = []
    new_mail = next((button for button in buttons
                     if re.search(r"new\s+(?:mail|message)", _text(button), re.I)), None)
    if new_mail:
        new_mail.click_input()
        time.sleep(0.4)
    else:
        window.type_keys("^n")
        time.sleep(0.4)

    window.set_focus()
    time.sleep(0.25)
    fields = []
    for kind in ("Edit", "Document"):
        try:
            fields.extend(window.descendants(control_type=kind))
        except Exception:
            continue
    def field_match(pattern):
        return next((control for control in fields
                     if re.search(pattern, _text(control), re.I)), None)
    to_field = field_match(r"\b(to|recipient)\b")
    subject_field = field_match(r"subject")
    body_field = field_match(r"message body|body|message")
    if to_field and subject_field and body_field:
        for field, value in ((to_field, recipient), (subject_field, subject), (body_field, body)):
            field.click_input()
            field.type_keys(str(value), with_spaces=True, pause=0.002)
    else:
        # Fallback for Outlook builds that expose the compose area as one WebView.
        window.type_keys(str(recipient), with_spaces=True)
        window.type_keys("{TAB}")
        window.type_keys(str(subject), with_spaces=True)
        window.type_keys("{TAB}")
        window.type_keys(str(body), with_spaces=True, pause=0.002)
    if not send:
        window.type_keys("^s")
        return {"draft_saved": True}

    try:
        send_button = next((button for button in window.descendants(control_type="Button")
                            if str(button.element_info.name or button.window_text() or "").strip().casefold() == "send"), None)
    except Exception:
        send_button = None
    if send_button is None:
        raise RuntimeError("Outlook compose opened, but its Send button was not found; the message was left unsent.")
    send_button.click_input()
    time.sleep(0.4)
    return {"sent": True}
