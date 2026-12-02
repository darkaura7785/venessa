"""Local multilingual Whisper fallback for Vanessa's microphone recognition."""
from __future__ import annotations

import os
import threading

_model = None
_model_lock = threading.Lock()
_warmup_started = False


def _load_model():
    global _model
    if _model is not None:
        return _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel

            cache_root = os.path.join(
                os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                "Vanessa",
                "speech-models",
            )
            os.makedirs(cache_root, exist_ok=True)
            cpu_count = os.cpu_count() or 4
            _model = WhisperModel(
                os.environ.get("VANESSA_WHISPER_MODEL", "small"),
                device="cpu",
                compute_type="int8",
                cpu_threads=max(2, min(6, cpu_count)),
                num_workers=1,
                download_root=cache_root,
            )
    return _model


def warmup_async():
    """Load/download the fallback off the listening thread."""
    global _warmup_started
    with _model_lock:
        if _warmup_started or _model is not None:
            return
        _warmup_started = True

    def warm():
        try:
            _load_model()
        except Exception as error:
            print(f"Local speech model is not ready: {type(error).__name__}: {error}", flush=True)

    threading.Thread(target=warm, name="VanessaWhisperWarmup", daemon=True).start()


def transcribe(audio_data):
    """Return a conservative English transcript, or None for unclear audio."""
    import numpy as np

    model = _load_model()
    raw = audio_data.get_raw_data(convert_rate=16000, convert_width=2)
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if samples.size < 6400:
        return None

    segments, _info = model.transcribe(
        samples,
        beam_size=3,
        language="en",
        vad_filter=True,
        condition_on_previous_text=False,
        no_speech_threshold=0.62,
        log_prob_threshold=-1.3,
    )
    accepted = []
    confidence_scores = []
    for segment in segments:
        text = segment.text.strip()
        if not text or segment.no_speech_prob >= 0.62 or segment.avg_logprob < -1.3:
            continue
        accepted.append(text)
        confidence_scores.append(max(0.0, min(1.0, 1.0 + float(segment.avg_logprob) / 1.5)))

    transcript = " ".join(accepted).strip()
    if not transcript:
        return None
    confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0.0
    return {"transcript": transcript, "confidence": confidence, "source": "local-whisper"}
