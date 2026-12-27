# Twiggy AI Food Assistant

Twiggy is a FastAPI/PostgreSQL commerce backend with an MCP tool server and a modular Genie chat gateway.

## Architecture

- `backend/`: authentication, profiles, restaurants, menus, carts, orders and database models.
- `mcp_server/`: official Python MCP SDK server using Streamable HTTP.
- `genie/`: React/Vite frontend plus the session-history chat gateway that routes requests through MCP tools.
- `dataset/`: restaurant, dish and evaluation intent data.
- `tests/`: FastAPI, security and MCP registration tests.
- `evaluations/`: runnable intent-evaluation suite and report.

## Prerequisites

- Windows with Python 3.12
- PostgreSQL 14 or newer
- The project virtual environment in `.venv`

## Environment setup

Copy `.env.example` to `.env` and replace placeholder values. Never commit `.env`.

Required database variables:

- `DB_HOST`
- `DB_PORT`
- `DB_NAME`
- `DB_USER`
- `DB_PASSWORD`

Required authentication:

- `JWT_SECRET_KEY`
- `JWT_ALGORITHM=HS256`
- `JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60`

Optional:

- `COMMERCE_API_URL=http://127.0.0.1:8000`
- `MCP_SERVER_URL=http://127.0.0.1:8001/mcp`
- `GEMINI_API_KEY=` (leave blank until you add your own key)
- `GEMINI_MODEL=gemini-3.5-flash-lite`

Genie uses Gemini only from the backend. Put your key in the ignored root `.env` as `GEMINI_API_KEY=...`; never put it in `genie/.env`, a `VITE_*` setting, React source, or Git. With no key configured, `/genie/chat` returns HTTP 503 with a setup message and does not silently fall back to keyword routing.
- `GENIE_FRONTEND_ORIGINS=http://127.0.0.1:5173,http://localhost:5173` (local-development default)

## PostgreSQL setup

Create the database, then create tables:

```powershell
psql -U postgres -c "CREATE DATABASE twiggy_db;"
.\\.venv\\Scripts\\python.exe backend\\create_tables.py
.\\.venv\\Scripts\\python.exe backend\\import_dataset.py
```

After updating an existing installation, run `backend\\create_tables.py` once to add any new tables. It uses SQLAlchemy `create_all` and does not drop existing tables or data. Do not rerun the dataset import when the database already contains restaurants or dishes.

## Start services

Commerce API:

```powershell
.\\.venv\\Scripts\\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

MCP server:

```powershell
.\\.venv\\Scripts\\python.exe mcp_server\\server.py
```

The MCP endpoint is `http://127.0.0.1:8001/mcp`.

Genie frontend (run in another terminal):

```powershell
cd genie
Copy-Item .env.example .env
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Set `VITE_API_BASE_URL` in `genie/.env` if the Commerce API uses a different URL. This value is public frontend configuration; do not put secrets in `VITE_*` variables.

The browser app stores the access token in `sessionStorage` for the active tab and clears it on sign-out. The API allows local frontend origins via `GENIE_FRONTEND_ORIGINS`; set this to an explicit comma-separated allowlist when hosting the frontend elsewhere.

## Frontend API contract

The React app uses these actual backend routes:

- `POST /auth/login`, `POST /auth/signup`, `GET /auth/me`, `PATCH /auth/me`
- `GET /restaurants`, `GET /restaurants/{restaurant_id}/menu`
- `GET /cart`, `POST /cart/add`, `PATCH /cart/items/{item_id}`, `DELETE /cart/items/{item_id}`
- `POST /orders/preview`, `POST /orders/place`, `GET /orders`, `GET /orders/{order_id}/track`, `POST /orders/{order_id}/cancel`
- `POST /genie/chat` for authenticated assistant interactions; it sends the message to Gemini from the backend, exposes the MCP tools as function declarations, executes approved tool calls through MCP, and returns `reply`, `tool_calls`, `tool_events`, and optional result `data`.

Tool events contain actual MCP arguments with confirmation IDs redacted, actual MCP-call duration, status, and a safe result summary. The bearer token and Gemini API key are never sent to the browser's tool trace.

Order placement is excluded from autonomous Gemini execution. The frontend submits a separate authenticated confirmation action; orders above ₹2,000 require a second, distinct confirmation before the backend invokes MCP `place_order`.

Successful Genie placements atomically save a user- and conversation-scoped reference to the existing order. Genie resolves follow-up tracking/cancellation requests from that reference or from the authenticated user's order history; order details remain in the `orders` and `order_items` tables. `GET /orders` supports `status`, `active_only`, `session_id`, `limit`, and `offset` filters. Delivery ETA is not currently stored or supplied by the backend, so Genie reports that it is unavailable rather than estimating one.

For food recommendations, Genie can retrieve the authenticated user's city, diet, allergens and budget through MCP without exposing the delivery address. It uses the budget to filter menus and dish `spice_level` (1–5) when suggesting spicy options. If a Gemini turn reaches its tool-call limit, Genie makes one final response-only request using the results already collected instead of failing immediately.

## Authentication

Signup:

```powershell
$body = @{
  email="demo@example.com"; password="StrongPass123"; diet="veg";
  allergens=@("peanut"); city="Bengaluru"; address="Demo Address"; budget=500
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/auth/signup" -ContentType "application/json" -Body $body
```

Login:

```powershell
$body = @{email="demo@example.com"; password="StrongPass123"} | ConvertTo-Json
$tokenResponse = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/auth/login" -ContentType "application/json" -Body $body
$headers = @{Authorization="Bearer $($tokenResponse.access_token)"}
```

Evaluation profiles can obtain isolated bearer tokens through `POST /auth/eval/token`.

## MCP Inspector

Install/run MCP Inspector with Node.js:

```powershell
npx @modelcontextprotocol/inspector
```

Open the Inspector UI, select Streamable HTTP, and use `http://127.0.0.1:8001/mcp`. Send an `Authorization: Bearer <token>` header for protected tools.

Registered tools:

1. `search_restaurants`
2. `get_menu`
3. `get_user_preferences`
4. `add_to_cart`
5. `view_cart`
6. `preview_order`
7. `place_order`
8. `list_orders`
9. `track_order`
10. `cancel_order`

## Tests

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests
.\\.venv\\Scripts\\python.exe backend\\test_db_connection.py
```

## Evaluation

With the Commerce API running:

```powershell
.\\.venv\\Scripts\\python.exe evaluations\\run_eval.py
```

The script reads the 40 dataset intents and executes at least 25 distinct scenarios. It writes [evaluations/report.md](evaluations/report.md) with actual task success, constraint violations, MCP-equivalent tool calls, latency and cost.

## Security notes

- Restaurant and dish descriptions are untrusted data and are not interpreted.
- Protected endpoints require JWT ownership checks.
- Menu and cart operations enforce diet and allergen restrictions.
- Order preview IDs are short-lived, user/cart/total-bound and single-use.
- Cart preview data is fingerprinted and revalidated transactionally.
- Orders above ₹2,000 require explicit high-value confirmation.

## Known limitations

- Gemini calls require a valid API key and available model quota. Cost depends on Google's current model pricing/quota and is not measured by this local app.
- The chat history is retained for the active browser session, but there is no server-side conversation persistence or recent-conversations API.
- Chat history and pending confirmation state are in process memory; restarting the API clears them, and pending order confirmations must be previewed again.
- Streaming responses are not implemented; Gemini responses use normal request/response.
- Order status is progressed through the simulation endpoint.
- MCP tool calls require a valid bearer token from the user/evaluation flow.
