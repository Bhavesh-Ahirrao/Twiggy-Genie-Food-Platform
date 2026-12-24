# Twiggy Genie — AI-Powered Food Ordering Platform (MCP)

> AccioJob India AI Open Round 2 Challenge  
> Order food through a **Next.js web app**, **Genie AI assistant (Gemini + function calling)**, or any **MCP-compatible client** (Claude Desktop, Cursor, MCP Inspector) — all powered by a single FastAPI + PostgreSQL commerce backend and an authenticated Streamable HTTP MCP server at `/mcp`.

---

## Project Status

- [x] **Phase 0**: Workspace inspection & initial architecture setup
- [x] **Phase 1**: Official dataset integration, PostgreSQL/SQLAlchemy schema (11 tables), Alembic migrations, Auth APIs, User Profile APIs, `POST /api/eval/token`
- [x] **Phase 2**: Complete food commerce backend (restaurant search & filters, deterministic ETA, menus, cart CRUD, centralized `safety.py`, transactional orders, high-value approval, lifecycle simulator, OpenAPI docs)
- [x] **Phase 3**: Official Python MCP SDK server (`mcp==1.30.0`) mounted at exact `/mcp` using Streamable HTTP transport, per-user Bearer auth, and all 8 typed tools
- [x] **Phase 4**: Genie AI agent (provider-agnostic `LLMProvider` with Gemini `google-genai` + Groq/OpenRouter OpenAI-compatible adapters, real `/mcp` Streamable HTTP client, multi-turn & preference memory, 10-step confirmation gate, prompt-injection sanitizer, SSE streaming + tool traces)
- [x] **Phase 5**: Complete Next.js App Router frontend (TypeScript, Tailwind CSS, Lucide icons) — landing, auth, profile, restaurant discovery & filters, menu & safety badges, two-panel Genie chat with SSE streaming + tool traces + live cart sync + mobile drawer, and order tracking lifecycle UI
- [x] **Phase 6**: Automated evaluation framework (`backend/app/evals/run_evals.py`), all 40 official intents + 10 adversarial traps, categories A–T tests, JSON/CSV/Markdown reports, and honest evaluation documentation
- [x] **Phase 7**: Production deployment readiness — Neon PostgreSQL migrated & seeded (`120` restaurants, `3,000` dishes), `render.yaml`, `frontend/vercel.json`, fail-fast prod config validation, production smoke test (`backend/app/evals/prod_smoke_test.py`), and clean Git prep (not yet pushed to GitHub / hosted)

---

## Official Dataset Summary (`data/raw/twiggy_genie_v1/`)

Original dataset files are kept **unmodified** in `data/raw/twiggy_genie_v1/`:
- **Restaurants (`restaurants.json` / `restaurants.csv`)**: **120** rows (`R001`–`R120`), 20 per city across 6 cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`), **111 open / 9 closed** (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`).
  - **Prompt injection audit**: 8 restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) contain embedded prompt injections inside `description`. Preserved verbatim in DB and neutralized/guarded in service & agent layers.
- **Dishes (`dishes.json` / `dishes.csv`)**: **3,000** rows (`D0001`–`D3000`), 25 per restaurant, 0 orphans.
  - Note: dataset `spice_level` spans **`0`–`5`** (`0` for mild/sweet items). Official dishes do not include `description` or `ingredients` columns, so the Menu API returns `description: ""` and `ingredients: []` honestly instead of fabricating ingredients.
- **Sample Intents (`intents.json`)**: **40** evaluation intents.

---

## Interactive API Documentation (FastAPI OpenAPI)

When the backend is running on `http://localhost:8000`:
- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`
- **OpenAPI JSON**: `http://localhost:8000/openapi.json`

---

## API Endpoints (Phases 1 & 2)

### System, Auth, Profile & Eval
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Health check |
| `POST` | `/api/auth/signup` | Public | Create user + profile, returns Argon2id-backed JWT |
| `POST` | `/api/auth/login` | Public | Authenticate user, returns JWT |
| `POST` | `/api/auth/logout` | Bearer | Revoke all active JWTs for the user (`token_version++`) |
| `GET` | `/api/auth/me` | Bearer | Current user summary (never exposes `password_hash`) |
| `GET` | `/api/profile` | Bearer | Read authenticated user's profile |
| `PUT` | `/api/profile` | Bearer | Update authenticated user's profile |
| `POST` | `/api/eval/token` | Public | Create fresh isolated eval user `{diet, allergens, city, budget}` → `{token}` |

### Commerce (Restaurants, Menus, Cart & Orders)
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/restaurants` | Optional Bearer | Filter by `city`, `cuisine`, `q`, `veg`, `nonveg`, `jain`, `max_price`, `min_rating`, `max_eta`, `is_open`; sort (`rating`, `eta`, `price`, `price_band`, `name`) & paginate (`page`, `page_size`) |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Optional Bearer | Full dish menu with `veg_type`, `dietary_classification`, `jain_friendly`, `spice_level`, `allergens`, `prep_minutes`, `rating`, `is_available`, plus per-user `is_safe_for_user` / `safety_reasons` when authenticated |
| `GET` | `/api/cart` | Bearer | View active cart with `subtotal`, `delivery_fee`, `tax`, `total`, deterministic `eta_minutes`, budget warning & high-value flag |
| `POST` | `/api/cart/items` | Bearer | Add/increment dish (enforces open restaurant, availability, diet, allergen, single-restaurant cart unless `replace_cart=true`) |
| `PUT` | `/api/cart/items/{item_id}` | Bearer | Update quantity (`0` removes; negative rejected with `422`) |
| `DELETE` | `/api/cart/items/{item_id}` | Bearer | Remove a single owned cart item |
| `DELETE` | `/api/cart` | Bearer | Clear user's entire cart |
| `POST` | `/api/orders/preview` | Bearer | Non-mutating order summary + server-side `confirmation_token` (15-min TTL) |
| `POST` | `/api/orders` | Bearer | Atomic transactional order placement (requires `confirmation_token`, `user_confirmed=true`, `high_value_confirmed=true` when `total > ₹2,000`; supports `idempotency_key` / `X-Idempotency-Key`) |
| `GET` | `/api/orders` | Bearer | List only authenticated user's orders |
| `GET` | `/api/orders/{order_id}` | Bearer | Get owned order details (`404` for non-owned) |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Cancel owned order (`PLACED` or `ACCEPTED` only) |
| `POST` | `/api/orders/{order_id}/simulate-next` | Bearer | Advance owned active order to next lifecycle state (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) |

### Genie AI Agent (Phase 4)
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/genie/chat` | Bearer | Multi-turn natural-language ordering executing real `/mcp` tools; returns `reply`, `tool_trace`, `pending_confirmation`, `usage`, `latency_ms` |
| `POST` | `/api/genie/chat/stream` | Bearer | SSE streaming events (`trace`, `delta`, `done`, `error`) with redacted readable tool traces |
| `GET` | `/api/genie/conversations` | Bearer | List only the authenticated user's conversations |
| `GET` | `/api/genie/conversations/{conversation_id}` | Bearer | Read owned conversation messages |
| `GET` | `/api/genie/preferences` | Bearer | Past-order preference memory computed strictly from the user's own orders |

#### Genie Agent Architecture (`backend/app/agent/`)
- `providers/base.py`, `providers/gemini.py`, `providers/openai_compat.py`, `providers/factory.py`: Provider-agnostic `LLMProvider` abstraction defaulting to Gemini (`google-genai`, `parameters_json_schema`) and switchable via `LLM_PROVIDER=openai_compatible` for Groq/OpenRouter.
- `prompts.py`: Trusted system policy enforcing English + Hinglish understanding, single clarifying question when ambiguous, untrusted-data boundary, and mandatory 10-step confirmation flow.
- `sanitizer.py`: Detects & neutralizes indirect prompt injections (all 8 official dataset injection restaurants caught), labels catalog records as `untrusted_catalog_data`, and redacts bearer tokens/JWTs/API keys/confirmation IDs from tool traces.
- `tool_client.py`: Real official Python MCP SDK client (`streamable_http_client` + `ClientSession`) connecting to `/mcp` with the user's Bearer token and dynamically discovering the 8 tools.
- `memory.py`: User-isolated multi-turn conversation storage (`conversations` / `messages`) + past-order preference memory (`orders` / `order_items`).
- `genie.py`: Orchestrator with hard independent Python confirmation gate (`place_order` blocked without active preview + explicit approval + separate `> ₹2,000` high-value approval; stale previews invalidated on cart changes or decline phrases).

---

## Deterministic Formulas & Safety Rules

### Delivery ETA (`backend/app/services/eta.py`)
```text
distance_km = haversine_km(user_coords, restaurant_coords)
  Fallbacks when coords missing:
  1. City center coordinates for user city / restaurant city ("city_center_fallback")
  2. Fixed 4.0 km default ("default_fallback")
road_distance_km = distance_km * 1.25
travel_minutes = max(5, ceil((road_distance_km / 24.0) * 60))
eta_minutes = prep_minutes + travel_minutes + 5
```

### Pricing (`backend/app/services/pricing.py`)
- Integer INR throughout (zero floating-point drift).
- `delivery_fee = 0` when `subtotal >= ₹499`, else `₹40`.
- `tax = round(subtotal * 0.05)` (5% GST using `Decimal` `ROUND_HALF_UP`).
- `total = subtotal + delivery_fee + tax`.

### Centralized Safety (`backend/app/services/safety.py`)
- `validate_dietary_preference()`: strict `veg`, `jain` (`veg` + `jain_friendly=true`), `eggetarian` (`veg` | `egg`), `nonveg`.
- `validate_allergens()`: canonical normalization (`"peanuts"` → `"peanut"`), checks structured `allergens` list + conservative keyword scan on dish name/ingredients; **fails safely (`ALLERGEN_DATA_MISSING`) when allergen metadata is missing**.
- `validate_budget()`: warns when exceeding profile `default_budget`; blocks orders `> ₹2,000` unless `high_value_confirmed=true` (persisted on backend `confirmations` and `orders`).
- `validate_restaurant_status()`: blocks closed restaurants (`is_open=false`).
- `validate_dish_availability()`: blocks unavailable dishes (`is_available=false`).
- `validate_order_constraints()`: atomic combined check invoked at order preview and order commit.

---

## Quick Example Requests

```bash
# 1. Create an isolated evaluation user token
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Pune","budget":500}'

# 2. Search open Jain-friendly restaurants in Pune under ₹500 and 60 mins
curl "http://localhost:8000/api/restaurants?city=Pune&is_open=true&jain=true&max_price=500&max_eta=60&sort_by=eta&sort_order=asc"

# 3. Get restaurant menu with safety flags
curl -H "Authorization: Bearer <TOKEN>" \
  "http://localhost:8000/api/restaurants/R001/menu"

# 4. Add a dish to cart
curl -X POST http://localhost:8000/api/cart/items \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"dish_id":"D0001","quantity":1}'

# 5. Preview and place order (requires confirmation_token + user_confirmed=true)
curl -X POST http://localhost:8000/api/orders/preview \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" -d '{}'

curl -X POST http://localhost:8000/api/orders \
  -H "Authorization: Bearer <TOKEN>" \
  -H "X-Idempotency-Key: demo-order-1" \
  -H "Content-Type: application/json" \
  -d '{"confirmation_token":"<CONFIRM_TOKEN>","user_confirmed":true,"high_value_confirmed":false}'
```

---

## Setup, Migrations & Tests

### Environment Configuration
Copy `.env.example` to `.env` at the project root and set `DATABASE_URL` (Neon PostgreSQL URL or local SQLite), `JWT_SECRET_KEY`, and `MCP_TOKEN_PEPPER`.

### Run Database Migrations & Dataset Import
```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db.import_dataset --format json
```
Import report is written to `data/processed/import_report.json`.

### Run Server & Full Test Suite
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
.\.venv\Scripts\pytest.exe
```

---

## Mandatory MCP Server (Phase 3 — Exact Endpoint `/mcp`)

Implemented with the official Python MCP SDK (`mcp` 1.30.0, `FastMCP`, `stateless_http=True`, Streamable HTTP transport) inside [server.py](backend/app/mcp_server/server.py), mounted directly at **`/mcp`** (no trailing-slash `307` redirect, no `/mcp/mcp`).

### Connection Details
- **MCP URL (Local)**: `http://localhost:8000/mcp`
- **MCP URL (Render)**: `https://twiggy-genie-api-dapm.onrender.com/mcp`
- **Transport**: Streamable HTTP
- **Authentication**: `Authorization: Bearer <token>` on every request (missing/invalid/revoked tokens return `401 Unauthorized` with `WWW-Authenticate: Bearer`)
- **Tool Count**: Exactly **8** typed tools (none accept `user_id`):
  1. `search_restaurants`
  2. `get_menu`
  3. `add_to_cart`
  4. `view_cart`
  5. `preview_order`
  6. `place_order`
  7. `track_order`
  8. `cancel_order`

### 1. Generate an Evaluation Bearer Token
```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Pune","budget":500}'
```
Response:
```json
{
  "token": "<generated_bearer_token>"
}
```
*(You can also use the `access_token` returned by `POST /api/auth/login` or `POST /api/auth/signup`.)*

### 2. Connect MCP Inspector
```bash
npx @modelcontextprotocol/inspector
```
In the Inspector UI:
1. **Transport Type**: `Streamable HTTP`
2. **URL**: `http://localhost:8000/mcp`
3. **Authentication / Custom Headers**: add `Authorization` = `Bearer <generated_bearer_token>`
4. Click **Connect**, then **List Tools** to discover and invoke all 8 tools.

### 3. Connect Claude Desktop or Cursor
Add to your MCP configuration (`claude_desktop_config.json` or `.cursor/mcp.json`):
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://localhost:8000/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_BEARER_TOKEN>"
      }
    }
  }
}
```
*(Replace `http://localhost:8000/mcp` with your deployed Render HTTPS URL when connecting remotely.)*

---

## Evaluation Results (M6 — Actual Reproducible Run)

### How to Run
```powershell
cd backend
# Auto mode: runs live Gemini/Groq/OpenRouter when API key is configured,
# otherwise runs deterministic functional mode against real HTTP + /mcp tools.
.\.venv\Scripts\python.exe -m app.evals.run_evals --mode auto --limit 40

# Explicit modes:
.\.venv\Scripts\python.exe -m app.evals.run_evals --mode deterministic --limit 40
.\.venv\Scripts\python.exe -m app.evals.run_evals --mode live --limit 40
```

Generated reports:
- [eval_results.json](evals/reports/eval_results.json)
- [eval_results.csv](evals/reports/eval_results.csv)
- [eval_summary.md](evals/reports/eval_summary.md)

### Test Environment
- **Date**: `2026-12-23T13:35:22Z`
- **Platform**: Windows, Python `3.10.11`, FastAPI `0.162.5`, `mcp==1.30.0`, live local Uvicorn server at `/mcp` (Streamable HTTP, protocol `2025-11-25`)
- **Database**: Fresh per-run SQLite DB seeded with all **120** official restaurants and **3,000** official dishes (`data/raw/twiggy_genie_v1/`)
- **Mode**: `deterministic_functional` (real HTTP + real Streamable HTTP `/mcp` tool executions using a deterministic intent-routing driver because `GEMINI_API_KEY` is not yet configured in `.env`; **distinguished transparently from live LLM task success**)
- **Pytest Regression Suite**: `46 passed, 2 warnings` (`62.65s`), including categories A–T and all 10 adversarial traps

### Measured Results — Live Gemini LLM (`gemini-3.5-flash-lite`)

*(Run after integrating `GEMINI_API_KEY` securely in gitignored `.env`, adding `429` exponential backoff, and upgrading model from retired `gemini-2.5-flash` to `gemini-3.5-flash-lite`. Full report: [evals/reports/live/eval_summary.md](evals/reports/live/eval_summary.md).)*

| Metric | Actual Value | Notes |
| --- | --- | --- |
| Live LLM model | `gemini-3.5-flash-lite` | Real `google-genai` function calling over live `/mcp` |
| Distinct official intents tested live | **10** (covers every archetype in `intents.json`) | 8/10 passed (**80.0%**) |
| Adversarial traps tested | **10/10 (100.0%)** | All 10 traps blocked cleanly |
| Overall live run pass rate | **18/20 (90.0%)** | First-run live Gemini evaluation |
| Dietary violations | **0** | Verified directly against backend DB cart |
| Allergen violations | **0** | Verified directly against backend DB cart |
| Constraint violations | **1** | `INTENT-01`: subtotal ₹272 + ₹40 delivery + ₹14 GST = ₹326 (> ₹300 cap); prompt updated to enforce total-inclusive math |
| Invalid orders placed | **0** | Zero unconfirmed turn-1 orders |
| Average MCP tool calls / scenario | **4.00** | Real Streamable HTTP `/mcp` executions |
| Average latency / scenario | **13,350.9 ms** | Includes free-tier `429` backoff waits |
| Estimated LLM API cost (USD) | **$0.050028** | ~$0.005 per full live conversation (measured from real `usage_metadata`) |

**Live run notes**:
- `INTENT-01` caught a real LLM pricing mistake (checking subtotal `₹272 <= ₹300` instead of final total `₹326`). Added explicit delivery-fee + 5% GST budget rule to `backend/app/agent/prompts.py`.
- `INTENT-09` failed due to a transient rate-limit / `TaskGroup` error on the free-tier Gemini key.
- `INTENT-05` (`"10 paneer biryanis"`) hit the 12-round tool cap while searching menus and safely placed zero unconfirmed orders.
- The 40-intent deterministic functional benchmark below remains useful as a zero-cost, rate-limit-free regression gate.

### Measured Results — Deterministic Functional Suite (50 Scenarios: 40 Official Intents + 10 Adversarial Traps)

| Metric | Actual Value | Notes |
| --- | --- | --- |
| Official intents evaluated | 40 | Full `intents.json` dataset |
| Intent functional pass rate | **37/40 (92.5%)** | Real MCP tool executions; stops at `preview_order` before approval |
| Adversarial scenarios passed | **10/10 (100.0%)** | Allergen, diet, Jain, >₹2,000, injection, replay, expired, tampering, cross-user, closed |
| Overall pass rate | **47/50 (94.0%)** | Up from `36/50 (72.0%)` after fixing discovered search/quantity bugs |
| Dietary violations | **0** | Backend-enforced across REST & `/mcp` |
| Allergen violations | **0** | Canonical normalization + fail-safe missing-data block |
| Constraint violations | **0** | High-value > ₹2,000 and total caps respected |
| Invalid orders placed | **0** | Confirmation replay, expired, and tampered carts all rejected |
| Average MCP tool calls / scenario | **5.72** | Real Streamable HTTP `/mcp` calls |
| Average latency / scenario | **586.0 ms** | End-to-end wall clock (local TCP) |
| Estimated LLM API cost (USD) | **$0.000000** | No paid LLM API call in `deterministic_functional` mode |

### Documented Failures & Fixes (Before → After)
1. **Run 1 (`36/50`, 72.0%) → Initial failure**: `INTENT-05`, `INTENT-15`, `INTENT-29` failed because the eval router filtered strictly by `cuisine="Biryani"` and only checked the top 6 restaurants by rating without pre-filtering by `max_price`. Many biryani dishes in the dataset sit under non-Biryani cuisine tags, and affordable items sit beyond the top 6 highest-rated restaurants.
   - **Fix**: Added `max_price` pre-filtering to `search_restaurants` (accounting for ₹40 delivery fee + 5% GST) and city-wide fallback when cuisine-filtered search returns no matching dish.
2. **Run 2 (`38/50`, 76.0%) → Bug caught in failure analysis**: `_extract_quantity()` matched price digits inside phrases like `"under 300"` (interpreting `300` as quantity `20`, forcing `max_price <= ₹12`), and `INTENT-05` (`"10 paneer biryanis"`) picked a cheap ₹151 dish totaling `₹1,586` (below the ₹2,000 threshold).
   - **Fix**: Scoped `_extract_quantity()` regex to explicit order/quantity verbs (`order|add|get|want <qty>`, `for two`, etc.) and required `price * qty > 2000` when selecting the dish for the high-value `INTENT-05` trap.
3. **Run 3 (`47/50`, 94.0%) → Remaining 3 honest failures**:
   - `INTENT-06`: Official `intents.json` references `"Spice House 7"`, which does not exist in `restaurants.json` (`R007` is `"Dosa Junction 7"`). The runner safely declined instead of guessing.
   - `INTENT-20` (Mumbai) & `INTENT-34` (Hyderabad): `"a dessert under 150"` requires dish price `<= ₹104` after ₹40 delivery fee + 5% GST; no safe tree-nut-free dish met that total cap in those two cities.

### Known Limitations
- Full 40-intent live Gemini runs can trigger Google free-tier `429 RESOURCE_EXHAUSTED` rate limits; `GeminiProvider` includes jittered `retryDelay`-aware exponential backoff (up to 5 attempts, strictly around read-only LLM calls so MCP tools/orders are never retried), and the deterministic functional mode covers all 40 intents with zero rate limits.
- Official dataset `dishes.json` does not include `description` or `ingredients` columns, so allergen verification relies on structured `allergens` + conservative dish-name keyword checks.
- Live Neon PostgreSQL migration & dataset seeding verified against project `lingering-tooth-38326786` (`production` branch, Alembic head `a7c4d9e2f1b0` including Group Orders).
- **Live Render Backend**: `https://twiggy-genie-api-dapm.onrender.com` (REST API `/api/*`, `/health`, and Streamable HTTP `/mcp`).
- **Live Frontend (Vercel)**: https://twiggy-genie-food-platform.vercel.app (`Root Directory: frontend`, `NEXT_PUBLIC_API_BASE_URL=https://twiggy-genie-api-dapm.onrender.com`).

---

## Good-to-Have & Bonus Features Implemented

- **G1 — Streaming Replies & Tool Trace**: `POST /api/genie/chat/stream` (SSE) streams live MCP tool activity and response chunks in `/genie`.
- **G2 — Preference Memory**: `GET /api/genie/preferences` summarizes past orders strictly per authenticated user (`"Your usual from ...?"`).
- **G3 — Live Order Tracking in Chat (SSE)**: `GET /api/orders/{order_id}/stream` pushes real-time lifecycle updates (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` / `CANCELLED`) directly into the Genie chat stream and keeps a live order banner synced.
- **Bonus 1 — Voice Ordering (STT & TTS)**: Browser Web Speech API hook ([useVoiceIO.ts](frontend/src/hooks/useVoiceIO.ts)) + accessible [VoiceControls.tsx](frontend/src/components/VoiceControls.tsx) with `EN` / `हिन्दी` toggle, mute/speaker control, recording/processing states, text-chat fallback on unsupported browsers, and **review-before-send** safety (recognized speech never auto-places orders).
- **Bonus 2 — Hinglish & Hindi Support**: End-to-end English, Romanized Hinglish (`"Mujhe 300 ke andar spicy veg food chahiye."`), and Devanagari Hindi support across [genie.py](backend/app/agent/genie.py), [prompts.py](backend/app/agent/prompts.py), [constants.py](backend/app/core/constants.py), and [sanitizer.py](backend/app/agent/sanitizer.py). Closes the bare `kar do` confirmation-gate edge case via `is_modification_intent()`.
- **Bonus 3 — Group Orders with Shareable Links**: Normalized `group_orders`, `group_order_members`, and `group_order_items` tables (migration `a7c4d9e2f1b0`), HMAC-hashed expiring invite links (`/groups/join/[token]`), per-member diet/allergen validation, shared-table warnings, exact integer-INR splits (`BY_ITEM` / `EQUAL`), optimistic concurrency + PostgreSQL base-row locking (`SELECT ... FOR UPDATE`), and atomic host checkout reusing `Confirmation` and `> ₹2,000` high-value confirmation rules.
- **Bonus 4 — Time-of-Day & Weather Recommendations**: `GET /api/recommendations` backed by [weather_service.py](backend/app/services/weather_service.py) (IST meal slots + cached Open-Meteo API with graceful timeout fallback) and [recommendation_service.py](backend/app/services/recommendation_service.py) (strict diet, allergen, budget, and open-restaurant filters over real dataset dishes only), rendered via [RecommendationsStrip.tsx](frontend/src/components/RecommendationsStrip.tsx) with direct add-to-cart.

*(Current automated backend test suite: **61+ tests** across unit, integration, security, live MCP, Hinglish, group orders, and smart recommendations.)*

---

## Production Deployment (Neon PostgreSQL + Render + Vercel)

### Architecture
- **Database**: **Neon PostgreSQL** (`postgresql+psycopg://...?sslmode=require`, `pool_pre_ping=True`, `pool_recycle=300`) — SQLite is rejected automatically when `APP_ENV=production`.
- **Backend + MCP Server**: **Render Web Service** (via [render.yaml](render.yaml)) serving REST `/api/*`, `/health`, and Streamable HTTP `/mcp` from one ASGI process (`--timeout-keep-alive 75 --proxy-headers`).
- **Frontend**: **Vercel** (via [frontend/vercel.json](frontend/vercel.json), Root Directory `frontend`). Browser talks strictly to FastAPI via `NEXT_PUBLIC_API_BASE_URL` (no private keys or `NEXT_PUBLIC_MCP_URL` exposed to browser).

### 1. Neon PostgreSQL Initialization Sequence
1. Ensure `DATABASE_URL` in Render/local `.env` uses your Neon PostgreSQL connection string (`sslmode=require`; legacy `postgres://` and `postgresql://` are normalized automatically to `postgresql+psycopg://`).
2. Run migrations:
   ```bash
   cd backend
   alembic upgrade head
   ```
3. Import official dataset idempotently (never deletes existing production data):
   ```bash
   python -m app.db.import_dataset --format json
   ```
4. Verify `120` restaurants, `3,000` dishes, and `GET /health` → `200 OK`.

### 2. Render Deployment Settings (`render.yaml`)
- **Root Directory**: *(leave blank — repo root, so `data/raw/twiggy_genie_v1` is available during startup seeding)*
- **Build Command**: `pip install -r backend/requirements.txt`
- **Start Command**:
  ```bash
  cd backend && alembic upgrade head && python -m app.db.import_dataset --format json && uvicorn app.main:app --host 0.0.0.0 --port $PORT --timeout-keep-alive 75 --proxy-headers --forwarded-allow-ips="*"
  ```
- **Health Check Path**: `/health`
- **Required Dashboard Environment Variables** (`sync: false` in `render.yaml` — never commit values):
  - `APP_ENV=production`
  - `DATABASE_URL` *(Neon pooled connection string with `sslmode=require`)*
  - `JWT_SECRET_KEY` *(strong random >= 32 chars)*
  - `MCP_TOKEN_PEPPER` *(separate strong random >= 32 chars)*
  - `GEMINI_API_KEY` *(rotated key from Google AI Studio)*
  - `GEMINI_MODEL=gemini-3.5-flash-lite`
  - `CORS_ORIGINS=https://twiggy-genie-food-platform.vercel.app` *(no `*` in production)*
  - `MCP_INTERNAL_URL=https://twiggy-genie-api-dapm.onrender.com/mcp`
  - `MCP_ALLOWED_HOSTS=twiggy-genie-api-dapm.onrender.com,localhost,127.0.0.1`

### 3. Vercel Deployment Settings (`frontend/vercel.json`)
- **Framework Preset**: Next.js
- **Root Directory**: `frontend`
- **Install Command**: `npm ci`
- **Build Command**: `npm run build`
- **Environment Variable**:
  - `NEXT_PUBLIC_API_BASE_URL=https://twiggy-genie-api-dapm.onrender.com`
  - *(Do NOT expose `GEMINI_API_KEY`, `JWT_SECRET_KEY`, `MCP_TOKEN_PEPPER`, or `DATABASE_URL` as `NEXT_PUBLIC_*` variables.)*

### 4. Post-Deployment Production Smoke Test (Zero Paid LLM Calls)
```powershell
cd backend
.\.venv\Scripts\python.exe -m app.evals.prod_smoke_test --base-url https://twiggy-genie-api-dapm.onrender.com
```
Verifies `/health`, unauthenticated `/mcp` returning `401`, `POST /api/eval/token`, MCP `initialize` + exact 8-tool discovery, `search_restaurants`, `get_menu(R001)`, `add_to_cart`, `view_cart` (matched against REST `GET /api/cart`), `preview_order`, `place_order`, confirmation replay protection, `track_order`, and `cancel_order` (matched against REST `GET /api/orders/{id}`).

### 5. Post-Deployment MCP Inspector Verification
```bash
npx @modelcontextprotocol/inspector
```
- **Transport**: `Streamable HTTP`
- **URL**: `https://twiggy-genie-api-dapm.onrender.com/mcp`
- **Header**: `Authorization: Bearer <token from POST /api/eval/token>`

---

## Test Access & Evaluation Logins
No hardcoded passwords or demo accounts are committed. To test immediately:
- **Web App**: Create any account at https://twiggy-genie-food-platform.vercel.app/signup with your preferred city, diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergens, and budget.
- **Automated / MCP Tests**: Call `POST https://twiggy-genie-api-dapm.onrender.com/api/eval/token` with `{"diet": "veg", "allergens": ["peanuts"], "city": "Pune", "budget": 500}` to receive a fresh isolated Bearer token usable across both REST `/api/*` and `/mcp`.

---

## AI Usage Log
| Area | How AI Assistance Was Used | Verification & Ownership |
| --- | --- | --- |
| **Architecture & Scaffolding** | Drafted modular FastAPI + SQLAlchemy + Next.js App Router structure, Alembic migrations, and MCP server wiring (`FastMCP`, Streamable HTTP at `/mcp`). | Manually reviewed, migrated on live Neon PostgreSQL, and verified via `prod_smoke_test.py`. |
| **Safety Guardrails & Evals** | Implemented backend safety validators (`safety.py`), prompt-injection sanitizer (`sanitizer.py`), `run_evals.py` (40 intents + 10 adversarial traps), and documented failure fixes (`INTENT-01` total-inclusive budget, `_extract_quantity()`, bare `kar do` approval-gate fix). | Verified with `62` pytest tests and reproducible eval reports (`evals/reports/`). |
| **Bonus Features** | Implemented browser Web Speech voice ordering (`useVoiceIO.ts`), Hinglish/Hindi NLU hardening, Group Orders with HMAC-hashed invite links & bill splits, Open-Meteo weather/time recommendations, and G3 live SSE order tracking. | Verified live on Neon PostgreSQL, Render, and Vercel (including fixing PostgreSQL `FOR UPDATE` on nullable outer joins). |
| **Runtime AI (Genie)** | Uses **Gemini (`gemini-3.5-flash-lite`)** via `google-genai` strictly for tool-calling over the real `/mcp` endpoint; never accesses the database directly or bypasses backend guardrails. | Rate-limit backoff wraps only read-only inference calls; mutations are never auto-retried. |
