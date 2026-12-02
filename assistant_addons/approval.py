"""Voice confirmation gate for operations that change files, apps, or settings."""
import re
import threading

_condition = threading.Condition()
_pending = None
_answer = None


def is_pending():
    with _condition:
        return _pending is not None


def pending_prompt():
    with _condition:
        return _pending


def answer_from_speech(text):
    global _answer
    text = (text or "").strip().lower()
    yes = re.fullmatch(
        r"(?:yes|yeah|yep|approve|confirm|go ahead|do it|okay|ok|हाँ|हां|जी हाँ|जी हां|"
        r"ठीक है|करो|कर दीजिए|haan|han|ji haan|theek hai)(?: please)?[.! ]*", text
    )
    no = re.fullmatch(
        r"(?:no|nope|deny|cancel|stop|don't|do not|नहीं|ना|मत करो|रद्द करो|"
        r"nahi|nahin|mat karo|cancel karo)(?: please)?[.! ]*", text
    )
    if not (yes or no):
        return False
    with _condition:
        if _pending is None:
            return False
        _answer = bool(yes)
        _condition.notify_all()
    return True


def request_confirmation(description, speak, timeout=30):
    global _pending, _answer
    with _condition:
        if _pending is not None:
            return False
        _pending = description
        _answer = None
    try:
        speak(f"This needs your approval: {description}. Say yes to continue or no to cancel.")
        with _condition:
            _condition.wait_for(lambda: _answer is not None, timeout=max(1, timeout))
            return bool(_answer)
    finally:
        with _condition:
            _pending = None
            _answer = None
