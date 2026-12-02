# Windows first run

1. Install Python 3.11 and Node.js 22 LTS. Python must include the Windows `py` launcher. Download them from https://www.python.org/downloads/windows/ and https://nodejs.org/.
2. Extract or clone this repository, then run `setup_windows.bat` (or `powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1`). The setup creates `.venv`, installs the Python runtime and assistant dependencies from `requirements.txt`, runs `npm ci`, builds the Windows desktop app, and creates local `.env` and `mcp_servers.json` templates when absent.
3. Add your own provider credentials to `.env` only if your selected providers require them. Configure optional MCP servers in `mcp_servers.json`; never commit these local files.
4. Launch `VanessaDesktopRelease-VoiceTheme20261130\win-unpacked\Vanessa.exe`. The desktop app starts its Python backend.

Optional translation packages are installed separately with `.\.venv\Scripts\python.exe -m pip install -r requirements-translation.txt`. They may download large models at runtime. Building the packaged desktop app additionally requires the toolchain described in [INSTALLATION.md](INSTALLATION.md).

The installer does not install Python or Node.js. It also does not download voice/translation model weights, create API credentials, or install optional browser/MCP server packages. Install Python and Node.js first; optional integrations download their own packages on first use.
