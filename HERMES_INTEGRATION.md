# Hermes Gateway for Vanessa

Vanessa keeps simple actions on its local fast path. Multi-step desktop, browser,
and chained tool tasks use the persistent Hermes HTTP gateway when available;
if it is unavailable, Vanessa falls back to its existing native workflow.

## Local settings

Use a strong random local key, and use the same value in both files. Never commit
either real `.env` file.

Hermes Agent `.env` (`~/.hermes/.env`; on this Windows install the home is
`%LOCALAPPDATA%\hermes\.env`):

```ini
API_SERVER_ENABLED=true
API_SERVER_HOST=127.0.0.1
API_SERVER_PORT=8642
API_SERVER_KEY=<same-local-random-key>
```

Vanessa project `.env`:

```ini
HERMES_ENABLED=true
HERMES_BASE_URL=http://127.0.0.1:8642
HERMES_API_KEY=<same-local-random-key>
HERMES_MODEL=hermes-agent
```

Vanessa keeps one `httpx.AsyncClient` alive on a dedicated event loop. At startup
it checks the loopback health endpoint and starts the installed Windows Hermes
gateway in the background if needed. Tool progress is forwarded to Vanessa's UI.
The bridge does not send filesystem context unless it is part of the user's
request.
