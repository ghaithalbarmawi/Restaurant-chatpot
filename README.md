# Ember & Spice

An end-to-end restaurant data platform built with Python, FastAPI, PostgreSQL,
and `pgvector`. It ingests menu and inventory workbooks plus a restaurant
profile, then serves menu, stock availability, Archive search, and admin
refresh APIs alongside the Ember & Spice browser interface.

All included restaurant records are **synthetic demo data**. This repository is
intended for evaluation and local development, not as a production service.

## At a glance

- Async ingestion from Excel and DOCX sources with idempotent database upserts.
- FastAPI endpoints for menu, inventory, portion availability, search, and
  background refresh jobs.
- Optional semantic embeddings and a server-side AI concierge.
- A dependency-free HTML, CSS, and JavaScript interface served by FastAPI.
- Pytest coverage for API behavior, ingestion, availability, and end-to-end
  workflows.

## Contents

- [Architecture](#architecture)
- [Features](#features)
- [Project layout](#project-layout)
- [Quick start](#quick-start)
- [API reference](#api-reference)
- [Data model](#data-model-22-tables)
- [Testing](#testing)
- [Design notes](#design-notes)
- [Limitations](#limitations--production-notes)
- [Troubleshooting](#troubleshooting)

---

## Architecture

```
                         ┌──────────────────────────────────────────┐
                         │              data/ (sources)             │
                         │  Menu catalog .xlsx                      │
                         │  Inventory dataset .xlsx                 │
                         │  Restaurant profile .docx                │
                         └──────────────────┬───────────────────────┘
                                            │
                       ┌────────────────────▼─────────────────────┐
                       │        Ingestion layer (async)           │
                       │  app/ingestion/excel_menu.py             │
                       │  app/ingestion/excel_inventory.py        │
                       │  app/ingestion/docs_pipeline.py          │
                       │  chunker + embedder (1536-d vectors)     │
                       └────────────────────┬─────────────────────┘
                                            │ idempotent upserts
                       ┌────────────────────▼─────────────────────┐
                       │       PostgreSQL + pgvector              │
                       │  22 tables · HNSW index · GIN indexes    │
                       └────────────────────┬─────────────────────┘
                                            │ async SQLAlchemy 2.x
                       ┌────────────────────▼─────────────────────┐
                       │           FastAPI application            │
                       │  RequestID · CORS · GZip middleware      │
                       │  /health                                 │
                       │  /api/v1/menu/...                        │
                       │  /api/v1/inventory/...                   │
                       │  /api/v1/search/...                      │
                       │  /api/v1/admin/...   (X-Admin-Token)     │
                       └──────────────────────────────────────────┘
```

---

## Features

- **Menu domain** — 8 categories, 118 menu items, 148 variants, addons,
  aliases (English + Roman Urdu), branch menus, deals, allergen guide and
  service rules.
- **Inventory domain** — 7 suppliers, 60 ingredients, 2 branches, 120 branch
  stock rows, 130 recipes and stock movements. Computed `on_hand`,
  `available`, `stock_status`, `suggested_buy` and `stock_value_pkr`.
- **Availability engine** — per-item, per-branch portion availability derived
  from recipe requirements and live stock, with the limiting ingredient
  identified.
- **Document pipeline** — DOCX profile + one narrative chunk per menu item,
  split into chunks with configurable size/overlap and embedded as
  `VECTOR(1536)`.
- **Search** — semantic cosine-distance ranking (`<=>`) with an OpenAI key,
  or PostgreSQL full-text keyword ranking when embeddings are unavailable;
  includes min-score filtering, document listing and index health.
- **Admin refresh** — background, non-blocking refreshes per domain
  (`menu | inventory | docs | all`) with an in-memory job lifecycle
  (`pending → running → success | error`) protected by `X-Admin-Token`.
- **Hand-built frontend** — a dependency-free Ember & Spice dashboard served
  at `/ui/`: menu and inventory views, Archive search, kitchen operations and
  a restaurant-focused AI concierge.
- **Customer order dashboard** — sign in with a customer ID and name, save
  delivery, date/time-specific dine-in bookings and takeaway orders to
  PostgreSQL, and view current-day and previous orders by type with date
  filters. The ID/name sign-in is a demo convenience, not secure
  authentication; do not use it for private customer data without adding
  verified authentication.
- **AI concierge** — Groq chat completions grounded in the live menu, branches
  and branch stock. A server-side scope guard returns a local response to
  unrelated questions without sending them to Groq. The API key stays
  server-side; the browser only calls `/api/v1/assistant/chat`. Optional bounded
  delivery, takeaway and dining flows use the configured service rules and
  clearly identify policies that are still pending.
- **Operational hygiene** — request IDs, CORS, gzip, DB-backed health check,
  structured OpenAPI docs.

---

## Project layout

```
restaurant-chatpot/
├── alembic/                  # migrations (async env.py)
├── app/
│   ├── api/
│   │   ├── deps.py           # SessionDep
│   │   ├── middleware.py     # RequestID / CORS / GZip
│   │   └── routes/           # health, menu, inventory, search, admin
│   ├── ingestion/            # excel, docs, chunker, embedder, CLI helpers
│   ├── models/               # SQLModel tables (menu, inventory, documents)
│   ├── schemas/              # Pydantic response/request DTOs
│   ├── services/             # availability, search, jobs, refresh, assistant
│   ├── static/               # hand-built frontend (HTML/CSS/JS)
│   ├── config.py             # pydantic-settings
│   ├── database.py           # async engine + session factory
│   └── main.py               # FastAPI app + lifespan
├── data/                     # source workbooks + DOCX
├── scripts/                  # ingest CLI + phase self-checks
├── tests/                    # pytest suite
├── .env.example
├── alembic.ini
├── pyproject.toml
└── README.md
```

---

## Quick start

### 1. Prerequisites

- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/)
- A PostgreSQL database with the `vector` extension enabled (Neon is supported)

### 2. Install

```bash
uv sync
```

### 3. Configure

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

Edit `.env`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `dev` | `dev` enables SQL echo; use `test` for quiet runs |
| `DATABASE_URL` | local Postgres | Pooled asyncpg URL used by the app |
| `EMBEDDING_PROVIDER` | `openai` | `openai`, `gemini` or `fake` |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Provider model name |
| `EMBEDDING_DIM` | `1536` | Must match the `VECTOR(n)` column |
| `OPENAI_API_KEY` | — | Required when provider is `openai` |
| `GEMINI_API_KEY` | — | Required when provider is `gemini` |
| `DATA_DIR` | `./data` | Source files directory |
| `CHUNK_SIZE` | `800` | Document chunk size (characters) |
| `CHUNK_OVERLAP` | `120` | Chunk overlap (characters) |
| `ADMIN_TOKEN` | `change-me` | Shared secret for admin endpoints |
| `OWNER_PASSWORD` | — | Password for the customer-management owner dashboard and API |
| `ADMIN_JOB_MAX_HISTORY` | `100` | In-memory job retention |
| `GROQ_API_KEY` | — | Server-side key for the AI concierge (never sent to the browser) |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq chat model used by the concierge |
| `CONCIERGE_FLOWS_ENABLED` | `false` | Enable bounded delivery, takeaway and dining flows |

Keep `.env` local and never commit real credentials. Set `OWNER_PASSWORD` to a
strong, unique password before using the owner customer dashboard. The owner
dashboard uses HTTP Basic authentication and keeps the password only in browser
memory while the owner is signed in. Set `ADMIN_TOKEN` separately for admin
refresh endpoints.

> For Neon, configure the app with its pooled connection URL. Alembic strips
> `-pooler` from the host automatically so migrations use a direct connection.

For deterministic offline development use:

```env
EMBEDDING_PROVIDER=fake
```

`FakeEmbedder` produces deterministic hash-based vectors. Retrieval structure
is testable, but semantic relevance is **not** meaningful with this provider.
Without an OpenAI key, document chunks are still indexed as text and Archive
uses PostgreSQL full-text keyword matching instead.

### 4. Migrate

```bash
uv run alembic upgrade head
```

### 5. Ingest

```bash
uv run utg-ingest                 # all domains
uv run utg-ingest --only menu     # menu only
uv run utg-ingest --only inventory
uv run utg-ingest --only docs
uv run utg-ingest --strict        # fail fast on any domain error
uv run utg-ingest --wipe --yes    # destructive clean reload
```

Ingestion is idempotent: rerunning updates rows in place and regenerates
document chunks only when the source checksum changes.

### 6. Run the API

```bash
uv run uvicorn app.main:app --reload --port 8001
```

- Swagger UI: <http://127.0.0.1:8001/docs>
- OpenAPI: <http://127.0.0.1:8001/openapi.json>
- Health: <http://127.0.0.1:8001/health>
- API index: <http://127.0.0.1:8001/api/v1/>
- Frontend: <http://127.0.0.1:8001/ui/>

### 7. Frontend

The Ember & Spice interface is plain HTML, CSS and JavaScript under
`app/static/` — no build step, no npm, no CDN dependencies at runtime. FastAPI
serves it directly:

```text
GET /        → 307 redirect to /ui/
GET /ui/     → the ledger
```

It reads the existing read APIs: `/menu/*`, `/inventory/*`, `/search/*` and
`/admin/*`. The Ops drawer in the lower-right sends the admin token you type in
the browser (default `change-me`) and polls the refresh job.

The concierge sends chat turns to `POST /api/v1/assistant/chat`. That route
injects `GROQ_API_KEY` server-side and returns only the reply, so the key is
never present in the HTML, CSS, JS or browser network traffic. To disable the
concierge, leave `GROQ_API_KEY` empty; the route returns `503` and the rest of
the UI keeps working.

Set `CONCIERGE_FLOWS_ENABLED=true` to enable channel-specific flows. They use
the database's service rules: operating hours are listed as 24/7; pre-orders
are marked supported for delivery and pickup, while lead-time, cut-off and
hold policies are pending; minimum delivery order is not configured. Delivery
fees/area, live table availability and reservation submission are not provided
by the demo, so the concierge must not promise or invent them.

---

## API reference

### Health

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | App + DB status, version, request ID |
| `GET` | `/api/v1/` | Service metadata and endpoint index |

### Menu

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/menu/categories` | All 8 categories |
| `GET` | `/api/v1/menu/items` | Items; defaults to `catalog_status=Active` |
| `GET` | `/api/v1/menu/items/{menu_id}` | Item with variants + addons |
| `GET` | `/api/v1/menu/items/{menu_id}/variants` | Variants ordered by price |
| `GET` | `/api/v1/menu/items/{menu_id}/addons` | Addons with selectability |
| `GET` | `/api/v1/menu/aliases?phrase=...` | Alias search (substring) |

Menu item filters: `category`, `q` (name search), `catalog_status`
(`Active` by default, or `all`).

### Customer orders

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/v1/customers/register` | Create a demo customer profile |
| `POST` | `/api/v1/customers/login` | Sign in to an existing demo customer profile |
| `POST` | `/api/v1/customers/owner/login` | Verify the configured owner password |
| `GET` | `/api/v1/customers` | List all customers (owner password required) |
| `GET` | `/api/v1/customers/orders` | List all customer orders (owner password required) |
| `POST` | `/api/v1/customers` | Add a customer (owner password required) |
| `PUT` | `/api/v1/customers/{customer_id}` | Update a customer (owner password required) |
| `DELETE` | `/api/v1/customers/{customer_id}` | Delete a customer and saved order history (owner password required) |
| `POST` | `/api/v1/orders` | Save a delivery, takeaway or dine-in order |
| `GET` | `/api/v1/customers/{customer_id}/orders?name=...` | List that customer's orders |

Guests can browse menu prices, ask restaurant questions, and check branch
information. Creating an account requires a customer ID, name, mobile number,
and address; signing in unlocks ordering, table reservations, and a dashboard
showing only that customer's orders. The owner dashboard lists every customer,
shows their profile data and orders, and allows adding, updating, and deleting
customer records. Update and delete actions are owner-only. Owner APIs require
HTTP Basic credentials using the username `owner` and `OWNER_PASSWORD`.
Requests must use HTTPS in production to protect the password in transit.
The dashboard separates
today's orders from earlier ones, groups by service type, and supports order-type
and date-range filters. Deleting a profile also deletes its saved order history.
Dine-in bookings also require a valid date (today or later) in `YYYY-MM-DD`
format and a requested time; both are included in the saved reservation.
Because this demo login only checks an ID/name pair, it does not protect
customer data from someone who knows both values. Do not enter real customer
contact information without adding secure authentication.

### Inventory

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/inventory/branches` | Branch profiles |
| `GET` | `/api/v1/inventory/branches/{branch_id}/stock` | 60 stock rows |
| `GET` | `/api/v1/inventory/branches/{branch_id}/stock/{ingredient_id}` | One row |
| `GET` | `/api/v1/inventory/availability/{menu_id}?branch_id=...` | Portion availability |
| `GET` | `/api/v1/inventory/branches/{branch_id}/availability` | Bulk availability |

### Search

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/v1/search/semantic` | Body: `query`, `top_k`, `min_score` |
| `GET` | `/api/v1/search/semantic?q=...&k=...` | Query-string equivalent |
| `GET` | `/api/v1/search/health` | Chunk/index statistics |
| `GET` | `/api/v1/search/documents` | Source documents + chunk counts |

Semantic results are ordered by cosine similarity (`similarity = 1 -
cosine_distance`). When embeddings are unavailable, Archive uses PostgreSQL
full-text keyword ranking instead.

### Admin

The separate admin refresh routes require the header `X-Admin-Token`.

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/v1/admin/refresh/{domain}` | Enqueue refresh; returns `202` + job |
| `GET` | `/api/v1/admin/jobs/{job_id}` | Job status/result |
| `GET` | `/api/v1/admin/jobs?limit=20` | Recent jobs (1–100) |

Valid domains: `menu`, `inventory`, `docs`, `all`.

```bash
curl -X POST http://127.0.0.1:8001/api/v1/admin/refresh/menu \
  -H "X-Admin-Token: change-me"

curl http://127.0.0.1:8001/api/v1/admin/jobs/<job_id> \
  -H "X-Admin-Token: change-me"
```

Jobs are stored in memory and are lost on restart. Refresh runs in the
background on the FastAPI event loop; poll the job endpoint for completion.

### Assistant

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/v1/assistant/chat` | Grounded restaurant chat via Groq |

Request body:

```json
{
  "message": "What should I order for two?",
  "history": [{ "role": "user", "content": "I like smoky food." }],
  "branch_id": "BR-01"
}
```

`history` is optional (max 12 turns, the server uses the last 8) and
`branch_id` is optional. The service rebuilds a compact snapshot of the active
menu, branches and low-stock lines for that branch and puts it in the system
prompt. A deterministic scope guard rejects unrelated questions locally.
Requests return `502`/`503`/`504` when Groq is unreachable, unconfigured or
slow.

---

## Data model (22 tables)

| Group | Tables |
| --- | --- |
| Menu | `categories`, `menu_items`, `variants`, `addons`, `item_addons`, `item_aliases`, `branch_menu`, `inventory_links`, `deals`, `deal_items`, `allergen_guide`, `service_rules` |
| Inventory | `suppliers`, `ingredients`, `branches`, `branch_stock`, `recipes`, `stock_movements` |
| Documents | `source_documents`, `document_chunks` (`VECTOR(1536)`, JSONB metadata) |
| Customers | `customers`, `customer_orders` (customer profiles and dated order history) |

Baseline row counts:

```
suppliers       7    categories      8    source_documents    2
ingredients    60    menu_items    118    document_chunks   128
branches        2    variants      148
branch_stock  120    addons         10
recipes       130    item_addons   284
stock_movements 8    item_aliases  158
                     branch_menu   236
                     inventory_links 236
                     deals           6
                     deal_items     15
                     allergen_guide  8
                     service_rules   7
```

Indexes include an HNSW cosine index on `document_chunks.embedding` and GIN
indexes on JSONB metadata columns.

---

## Testing

```bash
uv run pytest -q
```

Coverage by file:

| File | Scope |
| --- | --- |
| `tests/test_health.py` | Health, request IDs, API index, OpenAPI |
| `tests/test_ingestion.py` | Workbook-derived row counts, computed stock fields, spot checks |
| `tests/test_menu_api.py` | Menu categories/items/variants/addons/aliases |
| `tests/test_customer_orders_api.py` | Customer sign-in, saved orders, and history access |
| `tests/test_inventory_api.py` | Branches and stock endpoints |
| `tests/test_availability.py` | Exact portion math (including limiting ingredient) |
| `tests/test_search_api.py` | Search shape, validation, ordering, determinism |
| `tests/test_admin_api.py` | Auth, lifecycle, `all` domain, concurrency |
| `tests/test_end_to_end.py` | Cross-layer journeys and refresh isolation |

Most tests are read-only against the database. Customer-order API tests create
and clean up isolated test rows; admin refresh tests also trigger writes.

The repository also contains `scripts/_selfcheck_*.py`, one per phase, used to
verify each migration/ingestion/API milestone end to end. They are diagnostic
tools, not part of the pytest suite.

---

## Design notes

- **Async everywhere** — async SQLAlchemy 2.x engine/session, async ingestion,
  async httpx tests via `ASGITransport`.
- **No pandas `to_sql`** — ingestion uses PostgreSQL `INSERT ... ON CONFLICT
  DO UPDATE` for deterministic idempotent upserts.
- **Migration URLs** — `alembic/env.py` removes the `-pooler` suffix so
  migrations use a direct database connection; the API keeps the pooled URL.
- **Availability formula** — portions are the minimum across recipe lines of
  `floor(available_ingredient / qty_per_portion)`; zero/negative outcomes are
  reported as `OUT_OF_STOCK`/`NOT_ACTIVE` with a limiting ingredient where
  applicable.
- **Embeddings** — the provider is pluggable. The committed demo uses
  `fake` deterministic 1536-d vectors so the pipeline runs without API keys.
- **Job store** — in-memory singleton guarded by `asyncio.Lock`; background
  task references are retained until completion so they are not garbage
  collected mid-flight.
- **Error handling** — refresh failures are captured on the job
  (`status=error`, `error="ExceptionType: message"`) instead of crashing the
  request that enqueued them.

---

## Limitations / production notes

- The admin job store is **not persistent**; use a database table or Redis for
  multi-process deployments.
- Background refreshes use the API process event loop. In production move them
  to a worker queue (Celery/RQ/Arq) and add per-domain locking.
- `FakeEmbedder` is for development/testing only; real semantic relevance
  requires `EMBEDDING_PROVIDER=openai` or `gemini` and a re-embed of all
  chunks.
- Admin auth is a single shared token (demo). Use OAuth2/OIDC and scoped tokens
  for real deployments.
- Ingestion assumes the source workbooks keep their current sheet names and
  column headers.

---

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `asyncpg ... attached to a different loop` | Dispose the engine between event loops (the test suite does this automatically) |
| `type "vector" does not exist` | Enable the extension: run the Phase 5 extensions migration |
| `Missing data file` | Confirm the three source files exist under `DATA_DIR` |
| `401` on admin routes | Send `X-Admin-Token` matching `ADMIN_TOKEN` |
| Search returns chunks but scores look random | Expected with `EMBEDDING_PROVIDER=fake` |
| Alembic SSL/connection errors | Verify `DATABASE_URL`; `-pooler` is stripped automatically |
