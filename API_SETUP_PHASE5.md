# Selin Phase 5 — FastAPI Website Adapter

This is an additive API layer around the existing LangGraph agent and Phase 4 persistence manager. It does not replace `graph.py`, `chat.py`, the coordination repository, or the SQLite schema.

## What this adds

- `POST /api/v1/sessions`: creates a random browser session and returns a signed, short-lived bearer token.
- `POST /api/v1/chat`: accepts a patient message, verifies the bearer token, and passes it to the existing `PersistentConversationManager` using the `web` channel.
- `GET /health/live` and `GET /health/ready`: service health checks.
- `GET /docs`: interactive local API documentation.
- Per-session request serialization and optional provider/client message-ID deduplication.
- No public endpoint accepts a patient ID or conversation ID. Those identifiers are resolved server-side from the signed token.

## 1. Add an API signing secret

Do not replace your existing `.env`. Add these lines to it, adjusting the website origins when known:

```env
SELIN_API_SECRET=REPLACE_WITH_A_RANDOM_SECRET_AT_LEAST_32_BYTES
SELIN_SESSION_TTL_SECONDS=604800
SELIN_CORS_ORIGINS=http://localhost:5173,http://localhost:3000
```

Generate a secret in Terminal with:

```bash
openssl rand -hex 32
```

Copy the generated value into `SELIN_API_SECRET` in `.env`. Do not paste it into chat or commit `.env` to Git. The secret must remain stable across API restarts or existing browser tokens will become invalid.

## 2. Install files

Extract the supplied ZIP in the project root. It contains only these additive files:

```text
main.py
api/
  __init__.py
  config.py
  security.py
  schemas.py
  dependencies.py
  routes/
    __init__.py
    chat.py
    health.py
tests/test_api.py
API_SETUP_PHASE5.md
```

No existing application or coordination files are overwritten.

## 3. Start the API

Activate the existing virtual environment, then run from the project root:

```bash
source .venv/bin/activate
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs` for Swagger UI.

## 4. Manual API test

Create a browser session using `POST /api/v1/sessions`. Copy `access_token` from the response. Then call `POST /api/v1/chat` with:

```json
{
  "message": "Hello, I need help finding the right specialist.",
  "message_id": "web-message-0001"
}
```

Set the HTTP header:

```text
Authorization: Bearer YOUR_SESSION_TOKEN
```

Reuse the same bearer token for each message in the same conversation. Reuse a stable unique `message_id` when retrying the same inbound message; do not reuse it for a different message.

## 5. Run tests

```bash
pytest -q tests/test_api.py
pytest -q tests tests_coordination
```

The API tests use a fake graph and isolated temporary SQLite database. They do not call OpenAI or use the real patient database.

## Important limitations

This phase is a local development website adapter, not a production patient portal.

- The session token is a bearer credential. Keep it in memory or appropriately protected browser session storage; never put it in a URL, analytics event, or log. A production frontend should use a reviewed secure cookie/session design and XSS protections.
- Creating a session is intentionally public for a website visitor. Before public deployment, add edge rate limiting, abuse protection/CAPTCHA as appropriate, request-size limits at the reverse proxy, monitoring and operational controls.
- A browser session identifies one pseudonymous website visitor. It is not verified patient identity, account authentication, consent, or cross-device identity. Integrate TipWay's authenticated account identity before linking records across visits/devices.
- The API uses the existing local SQLite database. Do not use real patient data or expose this service publicly until production database, encryption/key management, role-based access, consent, audit/access logs, retention/deletion, backups and KVKK review are complete.
- Run one Uvicorn worker only with this SQLite development setup. Multi-worker and multi-instance deployment requires a production database and distributed concurrency controls.
- This API does not connect Meta WhatsApp Cloud API, download attachments, deliver notifications, or create ticket records automatically from graph outputs. Those remain separate integrations and must be explicitly implemented and tested.
- CORS is not authentication. Configure only exact trusted website origins.
- Do not trust client-supplied patient IDs, doctor selections, medical classifications or appointment confirmations.
