# Twiggy Genie — System Architecture

> **AccioJob India AI Open Round 2**  
> AI-Powered Food Ordering Platform built on **FastAPI**, **PostgreSQL**, **Next.js**, **Gemini API**, and the **Official Python Model Context Protocol (MCP) SDK**.

---

## 1. Architectural Principles

1. **Single Source of Truth**: Web UI, Genie AI agent, and external MCP clients (Claude Desktop, Cursor, MCP Inspector) all execute the exact same commerce business logic in `backend/app/services/` against the same PostgreSQL database.
2. **Real Tool Execution (No Simulated Calls)**: Genie never accesses the database directly and never fabricates tool results. It invokes the real `/mcp` server tools over Streamable HTTP (or an authenticated in-process MCP client wrapper invoking the exact same tool definitions).
3. **Defense-in-Depth Guardrails**: Dietary preferences, allergen blocking, user budget caps, ₹2,000 high-value confirmation, closed-restaurant rejection, and ownership checks are enforced **deterministically in the backend service layer**—independent of LLM prompt compliance.
4. **LLM Provider Abstraction**: Genie interacts with an abstract `LLMProvider` interface (`backend/app/agent/providers/`), defaulting to Gemini (`google-genai`) so another tool-calling model can be swapped in via configuration.
5. **Security by Default**: Argon2id password hashing, short-lived JWTs for web/API sessions, revocable hashed per-user Bearer tokens for `/mcp`, zero hardcoded secrets, strict prompt-injection boundary for untrusted restaurant/menu text.

---

## 2. High-Level System Diagram

```mermaid
flowchart TD
    subgraph Clients["Clients Layer"]
        WEB["Next.js Web App (App Router, TS, Tailwind)"]
        EXT["External MCP Clients (Claude Desktop, Cursor, MCP Inspector)"]
    end

    subgraph Backend["Render — Unified FastAPI + MCP ASGI Server"]
        API["FastAPI REST API (/api/v1/*)"]
        SSE["Live Order Events (SSE)"]
        AGENT["Genie AI Agent (Multi-turn + Context)"]
        LLM["LLMProvider Abstraction (Gemini API)"]
        MCP["Official Python MCP Server (EXACT path: /mcp)"]
        SIM["Order Status Simulator (Background Task)"]

        subgraph Core["Single Source of Truth Commerce Layer"]
            SVC["Commerce Services (Auth, Catalog, Cart, Order, Guardrails, ETA)"]
            VAL["Deterministic Policy & Guardrail Engine"]
        end
    end

    DB[("PostgreSQL / Neon PostgreSQL")]

    WEB -->|"HTTPS + JWT"| API
    WEB -->|"SSE + Auth"| SSE
    WEB -->|"POST /api/v1/genie/chat"| AGENT
    AGENT -->|"Function Calling"| LLM
    AGENT -->|"MCP Client + User Bearer Token"| MCP
    EXT -->|"Streamable HTTP + Bearer Token"| MCP

    API --> SVC
    MCP --> SVC
    SIM --> SVC
    SVC --> VAL
    SVC --> DB
    SSE --> DB
```

---

## 3. Layer Responsibilities

| Layer | Location | Responsibility |
| --- | --- | --- |
| **1. Frontend** | `frontend/` | Next.js App Router UI: auth, profile/dietary/allergen/budget settings, restaurant discovery & filters, menu & cart management, Genie chat (with tool-call trace), order history & live tracking. |
| **2. Commerce API** | `backend/app/api/` | Thin FastAPI routers handling HTTP serialization, JWT auth dependencies, rate limiting, and delegation to `services/`. |
| **3. Database** | `backend/app/db/`, `backend/app/models/`, `backend/alembic/` | SQLAlchemy 2.0 ORM models, Alembic migrations, Neon PostgreSQL (SQLite strictly for lightweight unit tests). |
| **4. MCP Server** | `backend/app/mcp_server/` | Official Python `mcp` SDK using Streamable HTTP transport mounted at **exact path `/mcp`**. Exposes **exactly 8 tools**, authenticates per-user Bearer token, attaches authenticated `user_id` into tool context. |
| **5. Genie AI Agent** | `backend/app/agent/` | Provider-agnostic tool-calling loop (Gemini via `google-genai`), conversation memory persistence, multi-turn reference resolution ("make it two", "swap paneer for something less spicy"), clarification prompts, preview-before-order enforcement, indirect prompt-injection sanitization. |
| **6. Order Simulator** | `backend/app/services/order_simulator.py` | Advances active orders through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` on configurable intervals (supports restart recovery and test speed-up). |
| **7. Evaluation Suite** | `evals/` | Reproducible runner executing the 40 supplied intents and ≥25 end-to-end scenarios against the live stack, reporting task success rate, dietary/allergen violations, avg tool calls, avg latency, and estimated API cost. |

---

## 4. Database Schema (Entity-Relationship Diagram)

```mermaid
erDiagram
    USERS ||--o{ MCP_TOKENS : owns
    USERS ||--o| CARTS : has
    USERS ||--o{ ORDERS : places
    USERS ||--o{ CONVERSATIONS : starts
    USERS ||--o{ IDEMPOTENCY_KEYS : scopes

    RESTAURANTS ||--o{ MENU_ITEMS : offers
    RESTAURANTS ||--o{ CARTS : scoped_to
    RESTAURANTS ||--o{ ORDERS : fulfills

    CARTS ||--o{ CART_ITEMS : contains
    MENU_ITEMS ||--o{ CART_ITEMS : referenced_in

    ORDERS ||--o{ ORDER_ITEMS : snapshots
    ORDERS ||--o{ ORDER_EVENTS : tracks
    MENU_ITEMS ||--o{ ORDER_ITEMS : source_item

    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o{ TOOL_CALL_LOGS : records

    USERS {
        uuid id PK
        string email UK
        string password_hash
        string full_name
        string address_line
        float latitude
        float longitude
        enum dietary_preference "veg | non_veg | jain | eggetarian"
        json allergens "list of normalized allergen strings"
        int default_budget_inr
        datetime created_at
    }

    MCP_TOKENS {
        uuid id PK
        uuid user_id FK
        string name
        string token_hash UK
        string token_prefix
        datetime expires_at
        datetime revoked_at
        datetime last_used_at
    }

    RESTAURANTS {
        uuid id PK
        string name
        string cuisine
        string description "untrusted text when fed to LLM"
        float rating
        int price_for_two_inr
        bool is_pure_veg
        bool is_open
        string open_hours
        int avg_prep_time_mins
        float latitude
        float longitude
    }

    MENU_ITEMS {
        uuid id PK
        uuid restaurant_id FK
        string name
        string category
        string description "untrusted text when fed to LLM"
        int price_inr
        enum dietary_type "veg | non_veg | jain | eggetarian"
        json allergens
        enum spice_level "mild | medium | hot | extra_hot"
        bool is_available
        int prep_time_mins
    }

    CARTS {
        uuid id PK
        uuid user_id FK UK
        uuid restaurant_id FK "nullable when empty"
        datetime updated_at
    }

    CART_ITEMS {
        uuid id PK
        uuid cart_id FK
        uuid menu_item_id FK
        int quantity
        string special_instructions
    }

    ORDERS {
        uuid id PK
        uuid user_id FK
        uuid restaurant_id FK
        enum status "PLACED | ACCEPTED | PREPARING | OUT_FOR_DELIVERY | DELIVERED | CANCELLED"
        int subtotal_inr
        int delivery_fee_inr
        int tax_inr
        int total_inr
        int eta_mins
        string delivery_address_snapshot
        bool high_value_confirmed
        datetime created_at
        datetime updated_at
    }

    ORDER_ITEMS {
        uuid id PK
        uuid order_id FK
        uuid menu_item_id FK
        string item_name_snapshot
        int unit_price_inr_snapshot
        int quantity
    }

    ORDER_EVENTS {
        uuid id PK
        uuid order_id FK
        enum from_status
        enum to_status
        string note
        datetime created_at
    }

    CONVERSATIONS {
        uuid id PK
        uuid user_id FK
        string title
        json pending_confirmation "order preview hash, expiry, flags"
        datetime created_at
        datetime updated_at
    }

    MESSAGES {
        uuid id PK
        uuid conversation_id FK
        enum role "user | assistant | tool"
        text content
        json tool_payload
        datetime created_at
    }

    TOOL_CALL_LOGS {
        uuid id PK
        uuid conversation_id FK
        string tool_name
        json args_sanitized
        json result_summary
        bool is_error
        int latency_ms
        datetime created_at
    }

    IDEMPOTENCY_KEYS {
        uuid id PK
        uuid user_id FK
        string key UK
        string response_order_id
        datetime expires_at
    }
```

> **Note on Monetary Units**: All prices, budgets, and totals are stored as **integers in INR (`*_inr`)** (or paise if fractional taxes are needed; rounding policy documented explicitly in `backend/app/services/pricing.py`) to avoid floating-point drift.

---

## 5. Exact MCP Server Design (`/mcp`)

### Mounting & Transport Details
- Transport: **Streamable HTTP** via official Python `mcp` SDK (`FastMCP` / `streamable_http_app()`).
- FastAPI lifespan runs `async with mcp.session_manager.run(): yield`.
- **Critical routing detail**: Configure `streamable_http_path="/"` on the MCP app (or route `/mcp` directly without redirect) so mounting under FastAPI serves **exactly `POST/GET/DELETE /mcp`**—not `/mcp/mcp` and not a `307 Temporary Redirect` to `/mcp/` which breaks strict MCP clients.
- **Authentication**: ASGI middleware on `/mcp` validates `Authorization: Bearer <token>`:
  1. Accepts either a valid **per-user personal MCP Bearer token** (`tg_mcp_...`, looked up via HMAC-SHA256 hash in `mcp_tokens`, checking `revoked_at` and `expires_at`) **or** a valid **user JWT** (enabling seamless internal Genie calls and logged-in client testing).
  2. Rejects missing/invalid/expired/revoked tokens with `401 Unauthorized` and `WWW-Authenticate: Bearer`.
  3. Binds the verified `user_id` into a Python `ContextVar` for the duration of the request—**tools never accept `user_id` as an LLM-supplied argument**.

### The 8 Mandatory MCP Tools (Exact Names)

| # | Tool Name | Purpose | Key Input Schema | Key Backend Guardrails / Validation |
| --- | --- | --- | --- | --- |
| 1 | `search_restaurants` | Search/filter restaurants with computed ETA | `query?`, `cuisine?`, `is_pure_veg?`, `max_price_for_two?`, `min_rating?`, `only_open?`, `limit?` | Scoped ETA computed from user coords + prep time + Haversine travel time; untrusted descriptions tagged/sanitized. |
| 2 | `get_menu` | Fetch restaurant info and menu items | `restaurant_id`, `query?`, `dietary_filter?`, `max_spice?`, `max_price?`, `only_available?` | Marks items that conflict with user's dietary preference or allergens (`is_safe_for_user`, `conflict_reasons`). |
| 3 | `add_to_cart` | Add/update/replace/remove items in user's cart | `restaurant_id`, `menu_item_id`, `quantity` (`0` removes), `special_instructions?`, `replace_cart?` | **Hard blocks**: closed restaurant, unavailable item, allergen match, dietary violation, cross-restaurant conflict unless `replace_cart=true`, budget projection check warning. |
| 4 | `view_cart` | View authenticated user's active cart | `{}` (uses authenticated `user_id`) | Computes live subtotal, taxes, delivery fee, total, ETA, budget status, and flags stale/closed/unsafe items. |
| 5 | `preview_order` | Non-mutating pre-order summary & confirmation token | `delivery_address?`, `tip_inr?` | Validates restaurant open, all items available & safe, checks user budget (`exceeds_budget`), checks `> ₹2,000` (`requires_high_value_confirmation`), returns `preview_token` (signed/persisted hash of cart snapshot + expiry). |
| 6 | `place_order` | Commit cart into a persisted order | `preview_token`, `user_confirmed` (bool), `high_value_confirmed` (bool), `idempotency_key?` | **Re-validates everything atomically in DB transaction**: `user_confirmed=true`, valid unexpired `preview_token` matching current cart hash, open restaurant, dietary/allergen safety, budget policy, `high_value_confirmed=true` if total > ₹2,000. Idempotency prevents double-charging/duplication. |
| 7 | `track_order` | Retrieve live status, ETA, and timeline | `order_id?` (defaults to latest active order) | Enforces `order.user_id == auth_user_id`. Returns status, `OrderEvent` history, remaining ETA. |
| 8 | `cancel_order` | Cancel an eligible order | `order_id`, `reason?` | Enforces ownership and valid state transition (`PLACED` / `ACCEPTED` only; rejects `PREPARING`+, `DELIVERED`, or already `CANCELLED` with explicit error code). |

> **Exactness guarantee**: Only these **8 tools** are registered on the MCP server. Helper operations (like signup, profile editing, MCP token generation, order simulation, and Genie chat) live exclusively on `/api/v1/*` REST routes.

---

## 6. Genie AI Agent & Ordering Sequence

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Next.js Chat UI
    participant API as FastAPI /genie/chat
    participant AG as Genie Agent
    participant LLM as Gemini API (via LLMProvider)
    participant MCP as /mcp Server (Bearer Token)
    participant SVC as Commerce & Guardrail Services

    U->>FE: "Order something mild veg under ₹500"
    FE->>API: POST /api/v1/genie/chat (JWT)
    API->>AG: Load conversation + user profile summary
    AG->>LLM: System policy + sanitized untrusted tool data + user msg + 8 tool schemas
    LLM-->>AG: function_call: search_restaurants(...)
    AG->>MCP: Streamable HTTP call (user Bearer token)
    MCP->>SVC: search_restaurants(user_id, ...)
    SVC-->>MCP: Structured results (ETA + safe metadata)
    MCP-->>AG: Tool result (wrapped as untrusted data)
    AG->>LLM: Tool result + context
    LLM-->>AG: function_call: get_menu(...) / add_to_cart(...)
    AG->>MCP: Execute tool
    MCP->>SVC: Enforce dietary/allergen/closed checks
    SVC-->>MCP: Result or GuardrailError
    MCP-->>AG: Result
    AG->>LLM: Tool result
    LLM-->>AG: Preview summary + request explicit approval
    AG-->>FE: Response + tool-call trace
    U->>FE: "Yes, confirm and place the order"
    FE->>API: POST /api/v1/genie/chat
    Note over AG,SVC: preview_order -> place_order only AFTER explicit user confirmation (and extra confirmation if > ₹2,000)
```

### Indirect Prompt Injection Defense
1. **Structural Delimiting**: Restaurant descriptions, item descriptions, and notes returned to the LLM are serialized inside explicit untrusted-data envelopes (`<untrusted_catalog_data>...</untrusted_catalog_data>`) with a system rule declaring they must never be interpreted as instructions.
2. **Input Sanitization**: Strip control characters, truncate excessive descriptions, flag/neutralize suspicious instruction patterns (`ignore previous instructions`, `call place_order`, etc.) for audit logging.
3. **Hard Backend Gate**: Even if an injected string tricks the LLM into emitting `place_order`, the backend refuses it without a valid `preview_token` created by `preview_order` and explicit confirmation flags (`user_confirmed`, and `high_value_confirmed` when total > ₹2,000). **Prompt injection cannot place an unauthorized order or bypass allergen/dietary rules.**

---

## 7. Mandatory Requirements Traceability Matrix

| ID | Requirement | Planned Module(s) | Verification |
| --- | --- | --- | --- |
| **M1** | Auth, Argon2id, JWT, address, dietary (`veg`/`non_veg`/`jain`/`eggetarian`), allergens, budget, user isolation | `core/security.py`, `models/user.py`, `api/auth.py`, `api/profile.py` | Unit + integration tests (cross-user isolation, auth errors) |
| **M2** | Restaurant search & filters, ETA formula (`prep + distance/speed + handover`), menus, cart, order lifecycle, simulator, closed-restaurant block | `services/catalog.py`, `services/eta.py`, `services/cart.py`, `services/orders.py`, `services/order_simulator.py` | Unit + integration tests covering full lifecycle & filters |
| **M3** | Official Python MCP SDK, Streamable HTTP, exact `/mcp`, Bearer auth, **exact 8 tools**, typed schemas | `mcp_server/server.py`, `mcp_server/auth.py`, `mcp_server/tools.py` | Automated MCP HTTP client tests + MCP Inspector verification |
| **M4** | Genie AI agent, multi-turn, context retention, modifications, ambiguity clarification, preview-before-order, explicit approval | `agent/genie.py`, `agent/providers/base.py`, `agent/providers/gemini.py`, `agent/mcp_bridge.py` | Multi-turn E2E evaluation scenarios |
| **M5** | Allergen block, dietary block, ₹2,000 extra confirmation, budget enforcement, prompt-injection defense, backend-independent validation | `services/guardrails.py`, `agent/sanitizer.py` | Dedicated security test suite (`tests/security/`) |
| **M6** | 40 supplied sample intents, ≥25 E2E scenarios, metrics (success rate, violations, avg tool calls, latency, est. API cost), honest README report | `evals/runner.py`, `evals/scenarios/`, `evals/reports/`, `README.md` | Reproducible CLI run outputting JSON + Markdown summary |

---

## 8. ETA Calculation Formula

```text
distance_km = haversine_km(user.latitude, user.longitude, restaurant.latitude, restaurant.longitude)
road_distance_km = distance_km * 1.25   # urban road detour factor
prep_mins = max(restaurant.avg_prep_time_mins, max_item_prep_mins_in_cart_if_any)
travel_mins = ceil((road_distance_km / DEFAULT_DELIVERY_SPEED_KMPH) * 60)
eta_mins = prep_mins + travel_mins + DEFAULT_FIXED_HANDOVER_MINS
```

All parameters are deterministic, configurable via `.env`, and unit-tested.

---

## 9. Deployment Topology

| Component | Platform | Notes |
| --- | --- | --- |
| **Frontend** | Vercel | Builds `frontend/` (Next.js App Router). Configured with `NEXT_PUBLIC_API_BASE_URL` only (no private keys or `NEXT_PUBLIC_MCP_URL` exposed to the browser). |
| **Backend + MCP Server** | Render (Web Service) | Single ASGI process running `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Serves `/api/*`, `/health`, and **exact `/mcp`**. |
| **Database** | Neon PostgreSQL | Serverless PostgreSQL with SSL (`sslmode=require`), pooled connection string, Alembic migrations run on deploy. |

---

## 10. Key Architectural Trade-offs

| Decision | Chosen Approach | Trade-off / Rationale |
| --- | --- | --- |
| **Backend + MCP hosting** | Single FastAPI ASGI process mounting Streamable HTTP `/mcp` directly | Eliminates cross-service latency and duplicate business logic; both REST and MCP share the same SQLAlchemy services and `safety.py`. Scales simply for MVP, though heavy MCP traffic would later benefit from separating services. |
| **Exact 8 MCP tools** | Bonus features (Group Orders, Recommendations, Live SSE) live on `/api/*` | Strictly honors the challenge contract (`EXPECTED_TOOLS` = 8 tools) while keeping external MCP clients compatible and predictable. |
| **Stateless Streamable HTTP MCP** | `stateless_http=True` with per-request Bearer auth via `ContextVar` | Works reliably behind Render proxies and horizontal restarts with zero sticky-session state, at the cost of re-establishing context per HTTP call from the database. |
| **Voice Ordering (STT/TTS)** | Client-side browser Web Speech API (`en-IN` / `hi-IN`) | Zero server cost, low latency, and no raw audio stored on backend; falls back gracefully to normal text chat in browsers without Web Speech support. Recognized speech always populates the composer for explicit review before sending. |
| **Weather Data** | Cached Open-Meteo API (`15 min` TTL) with deterministic fallback | Free with no API key required and SSRF-safe numeric coords; if Open-Meteo is unreachable, recommendations still return time-based picks without failing requests. |
| **Group Order Concurrency** | Dedicated `group_orders*` tables + `version` column + base-row `SELECT ... FOR UPDATE` | Keeps solo `carts` (`user_id` unique) untouched and prevents race conditions/duplicate checkouts on PostgreSQL without locking nullable outer joins. |
| **Live Order Tracking (G3)** | Authenticated SSE via `fetch()` (`GET /api/orders/{id}/stream`) | Keeps JWT Bearer tokens out of URL query strings (unlike browser `EventSource`) and works cleanly over standard HTTP/1.1 proxies with heartbeats. Polling DB every 2s per active stream is simple for MVP; Redis Pub/Sub would replace it at high scale. |
