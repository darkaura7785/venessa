# Installation and startup

For a fresh Windows checkout, install Python 3.11 and Node.js 22 LTS, then run `setup_windows.bat`. See [FIRST_RUN.md](FIRST_RUN.md) for the first-run steps and optional components.

The existing Python assistant and provider order stay in place. Keep using the same project virtual environment and existing API credentials; no new paid API is configured. The desktop window is an Electron app with a React/Three.js interface.

## Install Python packages

From the project folder, activate `.venv`, then run:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

The Python packages include psutil and pycaw for Windows telemetry/audio, MCP's Python SDK, LangGraph, and the local Git MCP server. The desktop shell is Electron and displays the local React/Three.js interface. Node.js is needed to rebuild/package the UI and for the optional npm-launched MCP packages. Those are fetched by `npx` on first use, then cached by npm. Playwright and Chrome DevTools use Edge; the DevTools server uses an isolated temporary browser profile.

If Windows blocks script activation, call the interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Start Vanessa

Run `VanessaDesktopRelease-VoiceTheme20261130\win-unpacked\Vanessa.exe`. It launches the existing assistant configuration, provider chain, voice recognition, memory, tools, and command routing as a hidden local Python backend. Speech recognition uses online English and Hindi recognition; English replies use a female Indian-English neural voice and Hindi replies use a female Hindi neural voice, with Windows voices as a fallback. The microphone listens continuously without a wake word; longer phrases and natural pauses are supported, and capture pauses while Vanessa speaks plus a short echo-settling delay. Webcam gestures start automatically using the laptop's **ACER HD User Facing** camera (one-hand pinch spins the orb, two-hand pinch zooms). Vanessa no longer requires Unity or Blender.

## Optional settings

- Set `VANESSA_DEFAULT_CITY` to a city name if you want weather requests without naming a city.
- In `mcp_servers.json`, disable browser servers if you do not want them started or want to avoid their first-run package downloads.
- Desktop interface source is in `VanessaDesktop/`; run `build_desktop.ps1` to rebuild and package the Windows desktop app. It creates `VanessaDesktopRelease-VoiceTheme20261130\win-unpacked\Vanessa.exe`.

See [MCP_SERVERS.md](MCP_SERVERS.md) for scopes and [SECURITY.md](SECURITY.md) for approval rules and boundaries.

## Connect your GitHub account

The bundled official GitHub MCP server is enabled after a one-time GitHub CLI web login. This setup requests the `repo` OAuth scope so the assistant can work with private as well as public repositories; that scope includes repository write access. The server only exposes repository, issue, pull-request, and user toolsets, and the assistant asks before each GitHub mutation. The token is retrieved from GitHub CLI at runtime and passed only in the server process environment; it is not written into this project.

Run this in a terminal, then complete GitHub's browser approval:

```powershell
gh auth login --hostname github.com --web --git-protocol https --scopes repo
```

The GitHub MCP server then uses `gh auth token` behind the scenes. No personal access token needs to be copied into the project or chat. If you want public-repository access only, use `--scopes public_repo`; that will not grant access to private repositories. To disconnect this CLI login later, run `gh auth logout --hostname github.com`.
