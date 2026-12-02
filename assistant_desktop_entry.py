"""Hidden local backend for the Vanessa Electron desktop application."""
import asyncio
import base64
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

import main2updated as assistant
from assistant_addons import live_dashboard_data


class DesktopBridge:
    """Small local API that forwards UI requests to the existing assistant pipeline."""
    def __init__(self):
        self._lock = threading.RLock()
        self._voice_enabled = threading.Event()
        self._speech_output_active = threading.Event()
        self._voice_thread = None
        self._status = "ready"
        self._messages = []
        self._dashboard = None
        self._last_error = ""
        self._preview_process = None
        self._preview_project = ""
        self._preview_port = 0
        self._kokoro_process = None
        self._kokoro_playback = ThreadPoolExecutor(max_workers=1, thread_name_prefix="VanessaDesktopKokoroAudio")

    def _start_kokoro_if_installed(self):
        """Start the optional local GPU TTS server without delaying app startup."""
        repo = Path(__file__).resolve().parent / "tools" / "Kokoro-FastAPI"
        python = repo / ".venv" / "Scripts" / "python.exe"
        if not python.is_file():
            return
        try:
            with urllib.request.urlopen("http://127.0.0.1:8880/health", timeout=0.5):
                return
        except Exception:
            pass

        env = os.environ.copy()
        env.update({
            "PYTHONUTF8": "1",
            "PROJECT_ROOT": str(repo),
            "USE_GPU": "true",
            "PYTHONPATH": os.pathsep.join((str(repo), str(repo / "api"))),
            "MODEL_DIR": "src/models",
            "VOICES_DIR": "src/voices/v1_0",
            "WEB_PLAYER_PATH": str(repo / "web"),
        })
        command = [str(python), "-m", "uvicorn", "api.src.main:app", "--host", "127.0.0.1", "--port", "8880"]
        log_path = repo / "kokoro-server.log"
        try:
            with log_path.open("ab") as log_file:
                self._kokoro_process = subprocess.Popen(
                    command, cwd=str(repo), env=env, stdin=subprocess.DEVNULL,
                    stdout=log_file, stderr=subprocess.STDOUT, shell=False,
                    close_fds=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        except OSError as exc:
            print(f"Kokoro server was not started: {type(exc).__name__}: {exc}", flush=True)

    def start_kokoro(self):
        threading.Thread(target=self._start_kokoro_if_installed,
                         name="VanessaKokoroStartup", daemon=True).start()

    def start_local_preview(self, project_directory, port):
        root = Path(__file__).resolve().parent
        workspace = (root / "AgentWorkspace").resolve()
        project = Path(str(project_directory))
        if not project.is_absolute():
            project = root / project
        project = project.resolve()
        if project != workspace and workspace not in project.parents:
            return {"error": "Website preview is limited to AgentWorkspace."}
        if not 1024 <= int(port) <= 65535:
            return {"error": "Preview port must be between 1024 and 65535."}
        url = f"http://127.0.0.1:{int(port)}"
        with self._lock:
            if (self._preview_process is not None and self._preview_process.poll() is None
                    and self._preview_project == str(project) and self._preview_port == int(port)):
                return {"url": url, "pid": self._preview_process.pid, "project": str(project), "already_running": True}
        try:
            with socket.create_connection(("127.0.0.1", int(port)), timeout=0.2):
                return {"error": f"Preview port {port} is already in use."}
        except OSError:
            pass
        manifest_path = project / "package.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
        except (OSError, json.JSONDecodeError) as exc:
            return {"error": f"Could not read website package.json: {exc}"}
        script = next((name for name in ("dev", "start", "preview") if manifest.get("scripts", {}).get(name)), None)
        static_site = not script and (project / "index.html").is_file()
        if not script and not static_site:
            return {"error": "Website needs package.json with a dev/start/preview script, or an index.html."}
        packages = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
        node = shutil.which("node.exe") or shutil.which("node")
        if static_site:
            command = [sys.executable, "-m", "http.server", str(int(port)), "--bind", "127.0.0.1"]
        elif "vite" in packages and node and (project / "node_modules" / "vite" / "bin" / "vite.js").is_file():
            command = [node, str(project / "node_modules" / "vite" / "bin" / "vite.js"),
                       "--host", "127.0.0.1", "--port", str(int(port)), "--strictPort"]
        elif "next" in packages and node and (project / "node_modules" / "next" / "dist" / "bin" / "next").is_file():
            command = [node, str(project / "node_modules" / "next" / "dist" / "bin" / "next"),
                       "dev", "--hostname", "127.0.0.1", "--port", str(int(port))]
        else:
            return {"error": "This project needs its framework's installed dev executable before preview can start."}
        log_path = project / ".vanessa-preview.log"
        try:
            with log_path.open("ab") as log_file:
                process = subprocess.Popen(command, cwd=str(project), stdin=subprocess.DEVNULL,
                                           stdout=log_file, stderr=subprocess.STDOUT, shell=False,
                                           close_fds=True, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        except OSError as exc:
            return {"error": f"Could not start preview server: {exc}"}
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and process.poll() is None:
            try:
                with urllib.request.urlopen(url, timeout=0.5) as response:
                    if response.status < 500:
                        with self._lock:
                            self._preview_process, self._preview_project, self._preview_port = process, str(project), int(port)
                        try:
                            os.startfile(url)
                        except OSError:
                            pass
                        return {"url": url, "pid": process.pid, "project": str(project), "log": str(log_path)}
            except Exception:
                time.sleep(0.4)
        try:
            log = log_path.read_text(encoding="utf-8", errors="replace")[-5000:]
        except OSError:
            log = ""
        return {"error": "Website preview did not become ready.", "log": log}

    def publish(self, event, **details):
        text = str(details.get("text") or "").strip()
        now = datetime.now().strftime("%I:%M %p").lstrip("0")
        with self._lock:
            if event == "user" and self._dashboard and self._dashboard.get("mode") in {"weather", "news"} and not self._dashboard.get("place"):
                if not re.search(r"\b(?:weather|forecast|news|headlines|back to normal|close it|stop it)\b", text, re.I):
                    self._dashboard["place"] = text[:160]
                    self._dashboard["timestamp"] = time.time()
            if event == "dashboard":
                mode = str(details.get("mode") or "").lower()
                if mode in {"weather", "news", "system"}:
                    self._dashboard = {"mode": mode, "place": str(details.get("place") or ""), "timestamp": time.time()}
                elif mode == "close":
                    self._dashboard = None
            if event in {"listening", "thinking", "speaking", "error", "idle"}:
                self._status = event
            if event == "error":
                self._last_error = text[:240]
            elif event in {"listening", "user", "speaking"}:
                self._last_error = ""
            if event in {"user", "speaking"} and text:
                role = "assistant" if event == "speaking" else "user"
                if role == "user" and self._messages and self._messages[-1].get("role") == "user" and self._messages[-1].get("text") == text:
                    return
                self._messages.append({"role": role, "text": text[:12000], "time": now,
                                       "timestamp": time.time()})
                self._messages = self._messages[-60:]

    def get_status(self):
        with self._lock:
            return {"status": self._status, "listening": self._voice_enabled.is_set(),
                    "speech_output_active": self._speech_output_active.is_set(),
                    "backend": "connected", "messages": [dict(message) for message in self._messages],
                    "dashboard": dict(self._dashboard) if self._dashboard else None,
                    "error": self._last_error}

    def set_speech_output_active(self, active):
        active = bool(active)
        if active:
            self._speech_output_active.set()
        else:
            self._speech_output_active.clear()
        assistant.set_desktop_audio_output_active(active)
        return {"active": active}

    def synthesize_speech(self, text):
        text = str(text or "").strip()
        if not text or len(text) > 6000:
            return {"error": "Speech text must contain 1 to 6000 characters."}
        hindi = bool(__import__("re").search(r"[\u0900-\u097f]", text))
        voice = "hi-IN-SwaraNeural" if hindi else "en-IN-NeerjaNeural"
        try:
            from skills import voice_tts
            if voice_tts.is_available(force=True):
                audio = base64.b64encode(voice_tts.synthesize_wav(text)).decode("ascii")
                return {"audio": audio, "mime": "audio/wav", "voice": voice_tts.DEFAULT_VOICE, "engine": "Kokoro"}
        except Exception as exc:
            print(f"Kokoro speech failed; using the installed neural voice backup: {type(exc).__name__}", flush=True)
        try:
            import edge_tts
            with tempfile.TemporaryDirectory(prefix="vanessa-voice-") as directory:
                audio_path = Path(directory) / "reply.mp3"

                async def generate():
                    await edge_tts.Communicate(text, voice, rate="-6%").save(str(audio_path))

                asyncio.run(generate())
                audio = base64.b64encode(audio_path.read_bytes()).decode("ascii")
            return {"audio": audio, "mime": "audio/mpeg", "voice": voice, "engine": "EdgeTTS backup"}
        except Exception as exc:
            return {"error": f"Neural speech is unavailable: {type(exc).__name__}."}

    def play_kokoro_audio(self, encoded_audio):
        """Play Kokoro WAV through Windows audio directly, avoiding Chromium fallback."""
        if not isinstance(encoded_audio, str) or len(encoded_audio) > 12_000_000:
            return {"error": "Kokoro audio payload is invalid or too large."}
        try:
            import io
            import sounddevice as sd
            import soundfile as sf
            audio_bytes = base64.b64decode(encoded_audio, validate=True)
            samples, sample_rate = sf.read(io.BytesIO(audio_bytes), dtype="float32", always_2d=True)
            if not len(samples) or sample_rate < 8000:
                return {"error": "Kokoro returned an empty or invalid WAV."}
        except Exception as exc:
            return {"error": f"Could not decode Kokoro WAV: {type(exc).__name__}."}

        def play():
            self.set_speech_output_active(True)
            try:
                sd.play(samples, sample_rate, blocking=True)
            finally:
                self.set_speech_output_active(False)
                time.sleep(0.2)

        try:
            self._kokoro_playback.submit(play).result(timeout=max(30, len(samples) / sample_rate + 10))
            return {"played": True, "engine": "Kokoro", "seconds": round(len(samples) / sample_rate, 2)}
        except Exception as exc:
            return {"error": f"Windows Kokoro audio playback failed: {type(exc).__name__}."}

    def submit_text(self, command):
        command = str(command or "").strip()
        if not command:
            return {"accepted": False, "error": "Enter a message first."}
        if len(command) > 6000:
            return {"accepted": False, "error": "Message is too long."}
        if assistant.approval.is_pending():
            if assistant.approval.answer_from_speech(command):
                return {"accepted": True, "approval_answer": True}
            return {"accepted": False, "approval_required": True,
                    "error": "Please answer the pending approval with a clear yes or no."}
        assistant.interrupt_speech()
        assistant.COMMAND_WORKERS.submit(assistant._process_voice_command, command)
        return {"accepted": True}

    def start_listening(self):
        if self._voice_enabled.is_set():
            return {"listening": True}
        try:
            from assistant_addons.local_asr import warmup_async
            warmup_async()
        except Exception as exc:
            print(f"Local speech model warmup was skipped: {type(exc).__name__}: {exc}", flush=True)
        self._voice_enabled.set()
        if not self._voice_thread or not self._voice_thread.is_alive():
            self._voice_thread = threading.Thread(target=self._voice_loop, name="VanessaDesktopVoice", daemon=True)
            self._voice_thread.start()
        return {"listening": True}

    def stop_listening(self):
        self._voice_enabled.clear()
        self.set_speech_output_active(False)
        assistant.interrupt_speech()
        with self._lock:
            if self._status == "listening":
                self._status = "ready"
        return {"listening": False}

    def _voice_loop(self):
        if not getattr(self, "_welcomed", False):
            self._welcomed = True
            assistant.speak("Ciao, I'm Vanessa. I'm here and listening.")
        while self._voice_enabled.is_set():
            try:
                assistant.commands()
            except SystemExit:
                self._voice_enabled.clear()
                self.publish("error", text="Microphone input is unavailable. Check the microphone setup.")
                break
            except Exception as exc:
                self.publish("error", text=f"Microphone issue: {type(exc).__name__}")
                time.sleep(1)


class ApiHandler(BaseHTTPRequestHandler):
    bridge = None
    token = ""

    def _headers(self, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _json(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self):
        return bool(self.token) and hmac.compare_digest(self.headers.get("X-Vanessa-Token", ""), self.token)

    def do_GET(self):
        if not self._authorized():
            self._json({"error": "Unauthorized"}, 401)
            return
        if self.path == "/status":
            self._json(self.bridge.get_status())
        elif self.path == "/dashboard/status":
            try:
                self._json(live_dashboard_data.system_status())
            except Exception as exc:
                self._json({"error": f"System telemetry unavailable: {type(exc).__name__}."}, 503)
        elif self.path == "/dashboard/current":
            self._json({"dashboard": self.bridge.get_status().get("dashboard")})
        else:
            self._json({"error": "Not found"}, 404)

    def do_POST(self):
        if not self._authorized():
            self._json({"error": "Unauthorized"}, 401)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            max_length = 16_000_000 if self.path == "/voice/play-kokoro" else 65_536
            if length < 0 or length > max_length:
                self._json({"error": "Request is too large"}, 413)
                return
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, TypeError, json.JSONDecodeError):
            self._json({"error": "Invalid request"}, 400)
            return
        if not isinstance(body, dict):
            self._json({"error": "Expected a JSON object"}, 400)
            return
        if self.path == "/message":
            result = self.bridge.submit_text(body.get("text", ""))
        elif self.path == "/voice/start":
            result = self.bridge.start_listening()
        elif self.path == "/voice/stop":
            result = self.bridge.stop_listening()
        elif self.path == "/voice/output":
            result = self.bridge.set_speech_output_active(body.get("active", False))
        elif self.path == "/voice/synthesize":
            result = self.bridge.synthesize_speech(body.get("text", ""))
        elif self.path == "/voice/play-kokoro":
            result = self.bridge.play_kokoro_audio(body.get("audio", ""))
        elif self.path == "/preview/start":
            result = self.bridge.start_local_preview(body.get("project_directory", ""), body.get("port", 5173))
        elif self.path == "/dashboard/geocode":
            try:
                result = live_dashboard_data.geocode(body.get("place", ""))
            except Exception as exc:
                result = {"error": str(exc)}
        elif self.path == "/dashboard/weather":
            try:
                result = live_dashboard_data.weather(body.get("place", ""))
            except Exception as exc:
                result = {"error": str(exc)}
        elif self.path == "/dashboard/news":
            try:
                result = live_dashboard_data.news(body.get("place", ""))
            except Exception as exc:
                result = {"error": str(exc)}
        elif self.path == "/dashboard/action":
            try:
                result = live_dashboard_data.system_action(body.get("action", ""), body)
            except Exception as exc:
                result = {"error": f"System action failed: {type(exc).__name__}."}
        elif self.path == "/dashboard/close":
            self.bridge.publish("dashboard", mode="close")
            result = {"ok": True}
        else:
            self._json({"error": "Not found"}, 404)
            return
        self._json(result)

    def log_message(self, *_args):
        pass


def run_backend():
    port = int(os.environ.get("VANESSA_BRIDGE_PORT", "43761"))
    token = os.environ.get("VANESSA_LOCAL_TOKEN", "")
    if not 1024 <= port <= 65535 or len(token) < 32:
        raise RuntimeError("The Vanessa desktop shell did not provide a valid local session.")
    bridge = DesktopBridge()
    assistant.set_companion_event_handler(bridge.publish, desktop_speech_output=True)
    bridge.start_kokoro()
    ApiHandler.bridge = bridge
    ApiHandler.token = token
    server = ThreadingHTTPServer(("127.0.0.1", port), ApiHandler)
    server.daemon_threads = True
    bridge.start_listening()
    server.serve_forever(poll_interval=0.25)


if __name__ == "__main__":
    run_backend()
