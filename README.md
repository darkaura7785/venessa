# ADVANCED-DESKTOP-ASSISTANT

## Vanessa assistant upgrade

This repository's existing voice assistant, LLM provider chain, conversation memory, Windows tools, weather/news, and MCP workflows remain the foundation. Vanessa's desktop app uses the webcam orb UI with MediaPipe hand gestures and a charcoal/silver theme. The microphone listens continuously without a wake word; longer phrases and natural pauses are supported, and capture pauses during Vanessa's own spoken replies. English speech uses local GPU Kokoro when installed and available, with the existing Hindi neural and Windows speech paths preserved as fallbacks. The former Unity room/avatar integration and particle field have been removed.

- Setup: [INSTALLATION.md](INSTALLATION.md)
- Local GPU voice setup: [KOKORO_SETUP.md](KOKORO_SETUP.md)
- MCP servers and their scopes: [MCP_SERVERS.md](MCP_SERVERS.md)
- Data handling and confirmations: [SECURITY.md](SECURITY.md)
- Added Python packages: [requirements-assistant.txt](requirements-assistant.txt)

Run `VanessaDesktopRelease-VoiceTheme20261130/win-unpacked/Vanessa.exe` or build the Electron app from `VanessaDesktop/`. It starts the existing Python assistant as a hidden local backend. Node.js is needed only to rebuild the interface or for optional npm-launched MCP servers. See the docs above for the current limits: Open-Meteo is free for non-commercial use with attribution, public RSS availability is best-effort, and GitHub account access is optional.
Website tasks can use the installed ECC skill/agent reference library and search free React Bits UI components. Vanessa inspects licenses/dependencies and asks before importing or installing project code. Details are in MCP_SERVERS.md and INSTALLATION.md.
