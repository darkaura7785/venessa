"""Local Kokoro speech synthesis helpers for Vanessa."""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
import io
import os
import re
import threading
import time
from typing import Callable

import httpx


KOKORO_BASE_URL = os.getenv("VANESSA_KOKORO_URL", "http://127.0.0.1:8880").rstrip("/")
DEFAULT_VOICE = os.getenv("VANESSA_KOKORO_VOICE", "af_bella(2)+af_nicole(1)")
DEFAULT_SPEED = float(os.getenv("VANESSA_KOKORO_SPEED", "0.90"))
POST_SPEECH_COOLDOWN = 0.2

is_speaking = threading.Event()
_state_lock = threading.RLock()
_generation = 0
_last_health_check = 0.0
_health_ok = False
_health_client = httpx.Client(timeout=httpx.Timeout(0.6))
_synthesis_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="VanessaKokoroRender")
_playback_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="VanessaKokoroPlayback")


def sanitize_text(text: str) -> str:
    """Remove markup and code before speaking while keeping expressive punctuation."""
    value = str(text or "")
    value = re.sub(r"```[^\n]*\n.*?```", " ", value, flags=re.S)
    value = re.sub(r"~~~[^\n]*\n.*?~~~", " ", value, flags=re.S)
    value = re.sub(r"!?\[[^\]]*\]\([^)]*\)", lambda m: re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", m.group(0)), value)
    def remove_url(match):
        token = match.group(0)
        trailing = re.search(r"[.,!?;:)\]]+$", token)
        return " " + trailing.group(0) if trailing else " "

    value = re.sub(r"(?<!\w)(?:https?://|www\.)\S+", remove_url, value, flags=re.I)
    value = re.sub(r"`([^`]+)`", r"\1", value)
    value = re.sub(r"\*\*|__|~~|(?<!\*)\*(?!\*)|(?<!_)_(?!_)", "", value)
    value = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", value)
    value = re.sub(r"(?m)^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", value)
    value = re.sub(r"(?m)^\s*>\s?", "", value)
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def split_sentences(text: str) -> list[str]:
    clean = sanitize_text(text)
    if not clean:
        return []
    parts = re.split(r"(?<=[.!?…])\s+(?=[A-Z0-9\"'‘“(])|(?<=—)\s+", clean)
    return [part.strip() for part in parts if part.strip()]


def is_available(force: bool = False) -> bool:
    global _last_health_check, _health_ok
    now = time.monotonic()
    with _state_lock:
        if not force and now - _last_health_check < 2.0:
            return _health_ok
        _last_health_check = now
    try:
        response = _health_client.get(f"{KOKORO_BASE_URL}/health")
        ok = response.is_success
    except httpx.HTTPError:
        ok = False
    with _state_lock:
        _health_ok = ok
    return ok


def _request_audio(text: str, response_format: str = "wav") -> bytes:
    response = httpx.post(
        f"{KOKORO_BASE_URL}/v1/audio/speech",
        json={
            "model": "kokoro",
            "input": sanitize_text(text),
            "voice": DEFAULT_VOICE,
            "response_format": response_format,
            "speed": DEFAULT_SPEED,
        },
        timeout=httpx.Timeout(connect=2.0, read=90.0, write=10.0, pool=2.0),
    )
    response.raise_for_status()
    return response.content


def synthesize_wav(text: str) -> bytes:
    """Return Kokoro-generated WAV bytes for the desktop audio player."""
    clean = sanitize_text(text)
    if not clean:
        raise ValueError("There is no speech text after removing markup.")
    return _request_audio(clean, "wav")


def _render_sentence(text: str):
    import soundfile as sf

    audio_bytes = _request_audio(text, "wav")
    samples, sample_rate = sf.read(io.BytesIO(audio_bytes), dtype="float32", always_2d=True)
    return samples, sample_rate


def _notify(callback: Callable[[bool], None] | None, active: bool):
    is_speaking.set() if active else is_speaking.clear()
    if callback:
        try:
            callback(active)
        except Exception:
            pass


def _play_sentences(sentences: list[str], callback: Callable[[bool], None] | None, token: int):
    import sounddevice as sd

    _notify(callback, True)
    try:
        next_audio: Future | None = _synthesis_pool.submit(_render_sentence, sentences[0])
        for index, sentence in enumerate(sentences):
            with _state_lock:
                if token != _generation:
                    return
            samples, sample_rate = next_audio.result()
            next_audio = (
                _synthesis_pool.submit(_render_sentence, sentences[index + 1])
                if index + 1 < len(sentences)
                else None
            )
            sd.play(samples, sample_rate, blocking=True)
    finally:
        time.sleep(POST_SPEECH_COOLDOWN)
        _notify(callback, False)


def speak_response(text: str, on_state: Callable[[bool], None] | None = None) -> Future | None:
    """Queue nonblocking playback, synthesizing the next sentence during playback."""
    sentences = split_sentences(text)
    if not sentences:
        return None
    with _state_lock:
        global _generation
        _generation += 1
        token = _generation
    return _playback_pool.submit(_play_sentences, sentences, on_state, token)


def stop():
    global _generation
    with _state_lock:
        _generation += 1
    if is_speaking.is_set():
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass
        is_speaking.clear()

