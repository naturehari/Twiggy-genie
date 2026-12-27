# Twiggy Genie — System Architecture

## 1. High-Level System Architecture

Twiggy Genie uses a **single-source-of-truth commerce service layer** (`backend/services.py`) shared identically across three interfaces:
1. **REST API** (`FastAPI`, `/api/*`, OpenAPI Swagger at `/docs`)
2. **Remote MCP Server** (`MCP Python SDK 2.4.1`, Streamable HTTP transport at `/mcp` and optional standalone port `8001`)
3. **Genie AI Ordering Agent** (`backend/agent_engine.py`, SSE streaming at `/api/chat/stream`)

```mermaid
flowchart LR
    UI["Twiggy Genie Web App (HTML/CSS/ES6+)"]
    MCPClient["External MCP Client"]
    Eval["Evaluation Harness (run_eval.py)"]

    subgraph Backend["FastAPI Application (backend/main.py)"]
        REST["REST Routers (/api/*)"]
        Agent["Genie AI Agent (/api/chat/*)"]
        MCP["Streamable HTTP MCP (/mcp)"]
        Services["Shared Commerce Services (services.py)"]
        Security["Security & Guardrails (security.py)"]
    end

    DB[("SQLite DB (twiggy.db)")]
    LLM["Optional External LLM (OpenAI / Gemini)"]

    UI -->|"REST + SSE"| REST
    UI -->|"SSE Tool Trace"| Agent
    MCPClient -->|"Streamable HTTP + Bearer"| MCP
    Eval -->|"POST /api/eval/token + /api/chat/message"| REST
    Eval --> Agent
    Agent -->|"Optional Function Calling"| LLM
    REST --> Services
    Agent --> Services
    MCP --> Services
    Services --> Security
    Services --> DB
```

---

## 2. Backend Module Layout

| Module | Responsibility |
|---|---|
| `backend/config.py` | Environment-driven config (DB path, CORS, confirmation TTL, ₹2,000 threshold, optional LLM keys) |
| `backend/database.py` | SQLite connection factory (`WAL` mode, foreign keys) & non-breaking schema migration + idempotent dataset seeding (120 restaurants, 3,000 dishes) |
| `backend/security.py` | Salted `scrypt` password hashing, Bearer token extraction, diet/allergen guardrails, prompt-injection detection & sanitization, cart hash integrity, ETA calculation |
| `backend/media.py` | Cuisine, restaurant, and dish photography mapping (6 bespoke local food photos + curated Unsplash URLs + local fallback) |
| `backend/services.py` | Shared business logic for search, menu, cart CRUD, preview confirmation issuance, atomic order placement, tracking, cancellation, simulation, and history |
| `backend/auth_routes.py` | Signup, login, logout (token rotation), and profile GET/PUT/PATCH |
| `backend/eval_routes.py` | Exact `POST /api/eval/token` contract creating fresh isolated eval users |
| `backend/restaurant_routes.py` | Search, metadata, restaurant detail, and filtered menu endpoints |
| `backend/cart_routes.py` | Add, view, update quantity, remove item, and clear cart |
| `backend/order_routes.py` | Preview, place, history, track, cancel, and lifecycle simulation |
| `backend/mcp_server.py` | Remote Streamable HTTP MCP server exposing the exact 8 required tools |
| `backend/agent_engine.py` | Dual-mode AI ordering agent (optional external LLM + deterministic zero-key tool-calling orchestrator) with SSE streaming |
| `backend/agent_routes.py` | `/api/chat/message`, `/api/chat/stream`, and `/api/chat/history` |
| `backend/main.py` | FastAPI entrypoint mounting routers, `/mcp`, `/health`, and static frontend assets |

---

## 3. Database Schema (`twiggy.db`)

- **`restaurants`** (`id` PK `R001`–`R120`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band`)
- **`dishes`** (`id` PK `D0001`–`D3000`, `restaurant_id` FK, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens` JSON, `price`, `prep_minutes`, `rating`)
- **`users`** (`id` PK, `email` UNIQUE, `password_hash`, `name`, `address`, `diet`, `allergens` JSON, `city`, `default_budget`, `token` UNIQUE, `created_at`, `is_eval`)
- **`carts`** (`id` PK, `user_id` UNIQUE FK)
- **`cart_items`** (`id` PK, `cart_id` FK, `dish_id` FK, `quantity`)
- **`confirmations`** (`id` UUID PK, `user_id` FK, `cart_snapshot` JSON, `expires_at`, `used`, `total`, `high_value`, `invalidated`, `cart_hash`, `created_at`, `checkout_group_id`, `order_count`)
- **`orders`** (`id` PK, `user_id` FK, `status`, `total`, `restaurant_id`, `restaurant_name`, `delivery_address`, `eta_minutes`, `created_at`, `updated_at`, `cancelled_reason`, `confirmation_id`, `notes`, `checkout_group_id`)
- **`checkout_groups`** (`id` PK `CHK-*`, `user_id` FK, `confirmation_id`, `total`, `order_count`, `created_at`)
- **`order_items`** (`id` PK, `order_id` FK, `dish_id` FK, `quantity`, `price`, `dish_name`, `veg_type`, `spice_level`)
- **`chat_messages`** (`id` PK, `user_id` FK, `session_id`, `role`, `content`, `tool_trace` JSON, `metadata` JSON, `created_at`)

---

## 4. Order Confirmation Security Flow

```mermaid
sequenceDiagram
    participant U as User / Agent
    participant API as Backend / MCP
    participant DB as SQLite

    U->>API: add_to_cart(dish_id, qty)
    API->>API: Validate open restaurant, diet, allergens, single-restaurant
    API->>DB: Save cart_items & invalidate prior unused confirmations
    U->>API: preview_order()
    API->>API: Re-validate open status, diet, allergens, budget, >₹2000 flag
    API->>DB: Store UUID confirmation_id + cart_snapshot + cart_hash + 5m expiry
    API-->>U: {confirmation_id, items, total, high_value_warning}
    Note over U: Explicit user review (2 checkboxes if >₹2000)
    U->>API: place_order(confirmation_id, confirm_high_value)
    API->>DB: Verify owner, unused, not invalidated, unexpired, cart_hash matches
    API->>DB: Atomic insert orders + order_items, mark used=1, clear cart
    API-->>U: {order_id, status: "PLACED"}
```

---

## 5. Mandatory Safety Guardrails (Backend-Enforced)

1. **Dietary Compliance**: `veg` blocks `egg` & `nonveg`; `jain` allows only `veg` with `jain_friendly=1`; `eggetarian` blocks `nonveg`; `nonveg` allows all (subject to allergens).
2. **Allergen Blocking**: Normalized synonym matching (`peanuts`→`peanut`, `prawns`/`crab`→`shellfish`, `milk`/`paneer`/`butter`→`dairy`, etc.). Enforced on `add_to_cart`, `preview_order`, and again on `place_order`.
3. **Closed Restaurant Blocking**: Restaurants with `is_open=0` (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`) are rejected at cart add, preview, and placement.
4. **Prompt Injection Defense**: Restaurant descriptions are treated as untrusted data. Known injection patterns (e.g., `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are detected and stripped via `sanitize_untrusted_text()`, flagged with `injection_detected: true`, and never executed.
5. **Budget & High-Value Protection**: Displays live budget usage warnings and requires explicit **double confirmation** (`confirm_high_value=true`) for any order exceeding ₹2,000.

---

## 6. Remote MCP Tool Architecture

Mounted at `/mcp` (Streamable HTTP, `json_response=True`, `stateless_http=True`), exposing the exact 8 tools:
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

Each tool extracts `Authorization: Bearer <token>` from `Context.headers` and invokes the exact same `services.py` implementation used by the REST API and web UI.
