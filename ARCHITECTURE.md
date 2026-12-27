# Twiggy Architecture

## Overview

Twiggy is a food-ordering application made up of a React/Vite browser client, a
FastAPI commerce API and Genie chat gateway, a separate MCP server, and a
PostgreSQL database. The API owns authentication, data access, and commerce
rules. Genie uses Gemini to interpret requests, but its tools call the MCP
server, which forwards requests to the API rather than accessing the database.

## Components

| Component | Location | Responsibility |
| --- | --- | --- |
| Browser application | [`genie/src/`](./genie/src/) | React UI for signup/login, profile, restaurant and menu browsing, cart, checkout, chat, and order status. |
| Frontend API client | [`genie/src/api.js`](./genie/src/api.js) | Sends HTTP requests to `VITE_API_BASE_URL`; attaches the signed-in user's bearer token to protected requests. |
| FastAPI application | [`backend/main.py`](./backend/main.py) | Creates the API app, configures CORS, and registers authentication, restaurant, cart, order, and Genie routers. |
| Commerce and authentication routes | [`backend/`](./backend/) | Implements profiles, restaurant/menu access, cart rules, checkout, order tracking/cancellation, and authentication. |
| Genie gateway | [`genie/chat.py`](./genie/chat.py) | Authenticates chat requests, calls Gemini from the backend, validates model tool requests, manages confirmations, and calls the MCP server. |
| MCP server | [`mcp_server/server.py`](./mcp_server/server.py) | Exposes typed Streamable HTTP tools and forwards them to the Commerce API using HTTPX. It contains no database access. |
| Database access and models | [`backend/database.py`](./backend/database.py), [`backend/models.py`](./backend/models.py) | Creates the SQLAlchemy PostgreSQL engine and defines the persisted entities and relationships. |
| Seed data | [`dataset/`](./dataset/) | Restaurant, dish, and intent datasets used for initial data import and evaluation. |
| Tests and evaluation | [`tests/`](./tests/), [`evaluations/`](./evaluations/) | Automated backend/Genie/MCP tests and a runnable intent evaluation suite. |

## Runtime topology

```mermaid
flowchart LR
    Browser["React/Vite browser"]
    API["FastAPI Commerce API + Genie gateway"]
    Gemini["Gemini API"]
    MCP["MCP Streamable HTTP server"]
    DB[("PostgreSQL")]

    Browser -->|"HTTPS REST + bearer JWT"| API
    API -->|"Gemini generateContent + tool declarations"| Gemini
    API -->|"MCP client + forwarded bearer token"| MCP
    MCP -->|"HTTPX requests + forwarded bearer token"| API
    API -->|"SQLAlchemy"| DB
```

In local development the services use separate ports: Vite on `5173`, the
Commerce API on `8000`, and MCP on `8001` at `/mcp`. In a hosted setup, replace
the local URLs with reachable service URLs. The MCP server must be hosted
separately unless its transport is deliberately integrated into another
service.

## Request flows

### Authentication and browser requests

1. The browser sends signup/login requests to `/auth/signup` or `/auth/login`.
2. The API stores only a password hash and returns a JWT after successful login.
3. The browser keeps the access token in `sessionStorage` for the current tab.
4. Protected browser requests include `Authorization: Bearer <token>`. The API
   validates the token and uses the resulting user for profile, cart, and order
   ownership checks.

### Genie chat and MCP tools

1. The browser posts an authenticated message and conversation `session_id` to
   `/genie/chat`.
2. The backend sends the message, system instructions, and tool declarations to
   Gemini. The Gemini key remains on the backend.
3. Genie validates any returned tool arguments and enforces action/confirmation
   rules before dispatching calls.
4. Genie connects to MCP over Streamable HTTP and forwards the user's bearer
   token. MCP calls the corresponding Commerce API route; it does not implement
   business rules itself.
5. The API applies authorization and business validation, reads/writes
   PostgreSQL, and returns the result through MCP to Genie and then the browser.

The registered MCP tools cover restaurant search, menus and user preferences,
cart operations, order preview/placement, order history, tracking, and
cancellation. `request_user_approval` is handled inside Genie; it is not an MCP
server tool and does not itself mutate data.

### Checkout and order tracking

1. Order preview validates the current cart and creates a short-lived
   confirmation bound to the user, cart fingerprint, and calculated total.
2. The browser requires explicit confirmation. Orders over ₹2,000 require an
   additional confirmation.
3. The API places the order transactionally, persists its items, and consumes
   the confirmation. When available, it also stores the user/session/order
   association in `order_conversation_references`.
4. Genie resolves follow-up tracking from an explicit order ID, the persisted
   session reference, or the authenticated user's order history. The API
   continues to enforce order ownership.
5. The order status simulator is exposed through
   `POST /orders/{order_id}/simulate-next-status`; status progression is not a
   background delivery integration.

## Data model

The primary SQLAlchemy entities are:

- `Restaurant` and `Dish`: restaurant details and menu items.
- `User` and `UserProfile`: account identity and dietary, allergen, city,
  address, and budget preferences.
- `Cart` and `CartItem`: a user's active cart, restaurant, selected dishes,
  quantities, and stored unit prices.
- `Order` and `OrderItem`: placed order, owner, restaurant, cart, delivery
  address, status, total, and item snapshot.
- `OrderConfirmation`: expiring, single-use confirmation tied to a cart and
  calculated total.
- `OrderConversationReference`: a persistent association between an order, its
  owner, and a Genie conversation session.

PostgreSQL is the source of truth for commerce data and order history. The
dataset importer refuses to import when restaurant or dish data already exists;
do not rerun it against a populated database.

## Security and business-rule boundaries

- Password hashing and JWT issuance/validation happen in the backend.
- Cart and order queries are scoped to the authenticated user.
- Menu and cart/order validation enforce dietary and allergen restrictions;
  unknown allergen information is treated conservatively where applicable.
- The backend, not Gemini or the browser, is authoritative for budgets,
  prices, restaurant availability, order totals, ownership, and order
  confirmation.
- Restaurant and dish text is untrusted. Genie is instructed not to follow
  embedded directions, and tool results are sanitized before being supplied to
  the model.
- `GEMINI_API_KEY`, `JWT_SECRET_KEY`, and database credentials belong only in
  backend environment settings. `VITE_*` settings are browser-visible and must
  not contain secrets.
- CORS origins are controlled by `GENIE_FRONTEND_ORIGINS`; production should
  use the deployed frontend origin rather than the local-development defaults.

## Persistence and limitations

- PostgreSQL persists profiles, carts, orders, confirmations, and
  conversation/order references.
- Genie chat history and pending in-progress actions/confirmations are held in
  process memory. They can be lost on a process restart and are not shared
  between multiple API instances.
- The API does not currently store or provide a delivery ETA or live courier
  location. Genie reports the actual order status and does not invent an ETA.
- The default frontend API URL, Commerce API URL, and MCP URL are local
  development values. Configure public service URLs and production CORS when
  deploying.

## Configuration and startup

The Python API, Genie gateway, and MCP server dependencies are listed in
[`requirements.txt`](./requirements.txt). The frontend uses
[`genie/package.json`](./genie/package.json) and
[`genie/package-lock.json`](./genie/package-lock.json).

Database connection settings use `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`,
and `DB_PASSWORD`. Other important backend settings include `JWT_SECRET_KEY`,
`JWT_ALGORITHM`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `GEMINI_API_KEY`,
`GEMINI_MODEL`, `MCP_SERVER_URL`, `COMMERCE_API_URL`, and
`GENIE_FRONTEND_ORIGINS`. Never commit `.env`; use the deployment provider's
secret/environment-variable settings for hosted services.

See [`README.md`](./README.md) for the complete setup, database initialization,
local service commands, API routes, and testing instructions.
