"""Persistent async client for the local Hermes Agent API gateway."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
import threading
from concurrent.futures import Future
from typing import Callable

import httpx


class HermesBridge:
    def __init__(self):
        self.base_url = self._setting("HERMES_BASE_URL", "http://127.0.0.1:8642").rstrip("/")
        self.api_key = self._setting("HERMES_API_KEY", "")
        self.model = self._setting("HERMES_MODEL", "hermes-agent")
        self._loop = None
        self._thread = None
        self._client = None
        self._ready = threading.Event()

    @staticmethod
    def _setting(name, default=""):
        value = os.getenv(name)
        if value:
            return value
        env_path = Path(__file__).resolve().parents[1] / ".env"
        try:
            for line in env_path.read_text(encoding="utf-8-sig").splitlines():
                key, separator, value = line.partition("=")
                if separator and key.strip() == name:
                    return value.strip().strip("\"'")
        except OSError:
            pass
        return default

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._serve_loop, name="HermesBridge", daemon=True)
        self._thread.start()
        self._ready.wait(2.5)

    def _serve_loop(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._initialize())
        self._ready.set()
        self._loop.run_forever()

    async def _initialize(self):
        self.api_key = self._setting("HERMES_API_KEY", self.api_key)
        timeout = httpx.Timeout(connect=2.0, read=300.0, write=10.0, pool=2.0)
        limits = httpx.Limits(max_connections=8, max_keepalive_connections=4, keepalive_expiry=60.0)
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        self._client = httpx.AsyncClient(base_url=self.base_url, headers=headers,
                                         timeout=timeout, limits=limits)
        if self.api_key:
            asyncio.create_task(self._warm_gateway())

    async def _warm_gateway(self):
        if await self.health_check():
            return
        if os.name == "nt":
            hermes_home = Path(os.getenv("LOCALAPPDATA", "")) / "hermes"
            launcher = hermes_home / "bin" / "hermes.exe"
            if launcher.is_file():
                env = os.environ.copy()
                env["HERMES_HOME"] = str(hermes_home)
                try:
                    subprocess.Popen(
                        [str(launcher), "gateway", "run", "--quiet"],
                        cwd=str(hermes_home / "hermes-agent"), env=env,
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except OSError:
                    return
        for _ in range(20):
            await asyncio.sleep(0.5)
            if await self.health_check():
                return

    async def health_check(self):
        if self._client is None:
            return False
        try:
            response = await self._client.get("/health", timeout=httpx.Timeout(2.0, connect=1.0))
            return response.is_success
        except (httpx.HTTPError, asyncio.TimeoutError):
            return False

    async def _execute(self, prompt: str, on_progress=None, on_token=None):
        if not self.api_key:
            raise RuntimeError("HERMES_API_KEY is not configured")
        if self._client is None:
            raise RuntimeError("Hermes connection pool is not initialized")
        payload = {
            "model": self.model,
            "stream": True,
            "model_options": {"reasoning": {"enabled": False}},
            "messages": [
                {"role": "system", "content": (
                    "You are Vanessa's automation delegate. The local Windows UI MCP is already connected as "
                    "vanessa_windows_ui. For desktop work, call its tools directly by exact name; do not call "
                    "tool_search, tool_describe, or manage_connections. Use App to focus/open, Snapshot once to "
                    "locate controls, then Click/Type/Shortcut/Wait as needed; take one final Snapshot only to verify. "
                    "Do not switch to browser or terminal automation when a Windows UI task was requested. "
                    "Complete the requested action and report the verified outcome concisely."
                )},
                {"role": "user", "content": prompt},
            ],
        }
        answer = []
        event_name = "message"
        async with self._client.stream("POST", "/v1/chat/completions", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line or line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    event_name = line.partition(":")[2].strip()
                    continue
                if not line.startswith("data:"):
                    continue
                data = line.partition(":")[2].strip()
                if data == "[DONE]":
                    break
                try:
                    packet = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if event_name == "hermes.tool.progress" or packet.get("type") == "hermes.tool.progress":
                    if on_progress:
                        on_progress(packet)
                else:
                    for choice in packet.get("choices", []):
                        delta = choice.get("delta", {}).get("content")
                        if delta:
                            answer.append(delta)
                            if on_token:
                                on_token(delta)
                event_name = "message"
        return "".join(answer).strip()

    def execute_task(self, prompt: str, on_progress: Callable | None = None,
                     on_token: Callable | None = None, timeout: float = 360.0) -> str:
        self.start()
        if not self._loop:
            raise RuntimeError("Hermes event loop did not start")
        future: Future = asyncio.run_coroutine_threadsafe(
            self._execute(prompt, on_progress=on_progress, on_token=on_token), self._loop)
        try:
            return future.result(timeout=timeout)
        except BaseException:
            future.cancel()
            raise

    def close(self):
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._shutdown(), self._loop).result(timeout=5)
            self._loop.call_soon_threadsafe(self._loop.stop)

    async def _shutdown(self):
        current = asyncio.current_task()
        pending = [task for task in asyncio.all_tasks(self._loop) if task is not current]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        if self._client is not None:
            await self._client.aclose()


hermes_bridge = HermesBridge()
