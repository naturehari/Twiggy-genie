# 🪔 Twiggy Genie — AI-Powered Food Ordering Platform

> **Three-Line Submission Summary**  
> Twiggy Genie is a safety-first, AI-powered food ordering platform built with FastAPI, SQLite (120 restaurants, 3,000 dishes), a dark editorial web app, and a remote Streamable HTTP MCP server exposing 8 authenticated tools.  
> It enforces dietary (veg, Jain, eggetarian, non-veg), allergen, closed-restaurant, budget, and prompt-injection guardrails directly in backend code—never trusting dataset descriptions as instructions.  
> Every order requires an explicit, expiring, single-use confirmation ID (plus double confirmation above ₹2,000), backed by visible live tool traces, streaming chat, automated QA tests, and a 40-intent end-to-end evaluation harness.

---

## Overview

**Problem:** AI ordering assistants often leak unsafe items to users with dietary restrictions or allergies, fall for prompt injections embedded inside untrusted merchant descriptions, or place orders prematurely without explicit user consent.

**Solution:** Twiggy Genie centralizes all commerce rules, security checks, and confirmation locks in a shared backend service layer (`backend/services.py`) invoked identically by:
1. The **FastAPI REST API** (`/api/*` + Swagger UI at `/docs`)
2. The **Remote Streamable HTTP MCP Server** (`/mcp` + optional standalone port `8001`)
3. The **Genie AI Web Application** (live SSE streaming + transparent tool traces)

---

## Key Features

- **Real Dataset Preservation:** 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`) across 6 Indian cities (Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, Pune). Original IDs preserved verbatim.
- **Safety-First Backend Guardrails:**
  - Strict dietary enforcement: `veg`, `jain`, `eggetarian`, `nonveg`
  - Allergen blocking with synonym normalization (`peanut`, `dairy`, `gluten`, `soy`, `shellfish`, `egg`, `tree_nut`)
  - Closed-restaurant rejection (`is_open = 0`)
  - Prompt-injection detection & sanitization on untrusted restaurant descriptions (e.g., `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`)
  - Budget overrun warnings & mandatory **double confirmation above ₹2,000**
- **Confirmation-Locked Checkout:**
  - `POST /api/orders/preview` issues a UUID `confirmation_id` valid for 5 minutes with a SHA-256 `cart_hash` snapshot.
  - Cart mutations immediately invalidate prior unused confirmations.
  - `POST /api/orders/place` verifies ownership, expiry, single-use, cart hash match, open status, guardrails, and second confirmation above ₹2,000.
- **Remote Streamable HTTP MCP Server (`/mcp`):** Exposes the exact 8 required tools with Bearer authentication and typed schemas.
- **Genie AI Ordering Agent:** Multi-turn memory, clarifying questions, safe allergen/diet refusals with real alternatives, SSE streaming (`POST /api/chat/stream`), optional external LLM integration (OpenAI-compatible / Gemini via env vars), and zero-key deterministic tool-calling fallback.
- **Premium Dark Food-Tech Web App:** Responsive SPA featuring bespoke dark-mode editorial food photography, curated cuisine category cards, live cart drawer, visible tool-trace accordion, order confirmation modal with countdown timer, 5-stage live order tracking, and profile/MCP settings panel.

---

## Technology Stack

- **Backend:** Python 3.14 (deployable on 3.12+), FastAPI, Uvicorn, Pydantic, SQLite (WAL mode), `python-dotenv`
- **Security:** Salted `hashlib.scrypt` password hashing, Bearer tokens, SHA-256 cart-hash verification
- **MCP Server:** Official MCP Python SDK (`mcp 2.4.1`), `MCPServer`, Streamable HTTP transport
- **Frontend:** Modular HTML5, CSS3 design system, ES6+ SPA (zero build required), SSE streaming, Google Fonts (`Space Grotesk`, `Plus Jakarta Sans`, `JetBrains Mono`)
- **Testing & Evaluation:** Python `unittest`, FastAPI `TestClient`, custom 44-case end-to-end eval harness

---

## Project Structure

```text
Twiggy-Genie/
├── backend/
│   ├── main.py                # FastAPI app, /mcp mount, static SPA, /health
│   ├── config.py              # Environment-driven configuration
│   ├── database.py            # SQLite schema, safe migrations, dataset seeding
│   ├── security.py            # scrypt hashing, guardrails, prompt-injection shield
│   ├── media.py               # Cuisine/restaurant/dish photography mapping
│   ├── services.py            # Single source of truth commerce layer
│   ├── auth_routes.py         # Signup, login, logout, profile CRUD
│   ├── eval_routes.py         # Exact POST /api/eval/token endpoint
│   ├── restaurant_routes.py   # Search, meta, restaurant detail & menu APIs
│   ├── cart_routes.py         # Add, view, update qty, remove, clear cart
│   ├── order_routes.py        # Preview, place, history, track, cancel, simulate
│   ├── mcp_server.py          # Remote Streamable HTTP MCP server (8 tools)
│   ├── agent_engine.py        # Dual-mode AI ordering agent + SSE streaming
│   └── agent_routes.py        # /api/chat/message, /stream, /history
├── frontend/
│   ├── index.html             # Responsive SPA shell
│   ├── styles.css             # Dark editorial food-tech design system
│   ├── app.js                 # Full API + SSE + live tool-trace client
│   ├── config.js              # Configurable API base URL for split deploys
│   └── assets/images/         # Generated food photos + custom dark SVG illustrations
├── data/                      # Original untouched datasets (120 restaurants, 3,000 dishes, 40 intents)
├── tests/
│   ├── test_api_and_security.py  # 9 comprehensive API, guardrail & confirmation tests
│   └── test_mcp_server.py        # 3 MCP tool & live Streamable HTTP tests
├── evaluation/
│   ├── run_eval.py            # End-to-end evaluator (40 intents + 4 security/lifecycle cases)
│   ├── report.json            # Machine-readable evaluation report
│   └── report.md              # Human-readable evaluation report
├── ARCHITECTURE.md            # Detailed architecture, schema & security diagrams
├── SUBMISSION_SUMMARY.md      # Concise 3-line submission summary
├── requirements.txt
├── .env.example
├── .gitignore
├── render.yaml
├── Procfile
├── Dockerfile
└── vercel.json
# Note: twiggy.db is ignored by Git and auto-seeded from data/ on first startup
```

---

## Local Setup & Startup

### 1. Environment Setup
```bash
# Using the existing virtual environment on Windows:
backend\.venv\Scripts\activate
pip install -r requirements.txt

# Optional: copy environment configuration
copy .env.example .env
```

### 2. Initialize / Verify Database
```bash
backend\.venv\Scripts\python.exe backend/database.py
```

### 3. Run the Full Platform (Web App + REST API + Swagger + Remote MCP)
```bash
backend\.venv\Scripts\python.exe backend/main.py
```
- **Web Application:** `http://127.0.0.1:8000`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/health`
- **Remote MCP Endpoint (Streamable HTTP):** `http://127.0.0.1:8000/mcp`

*(Optional)* Run the standalone MCP server on port `8001`:
```bash
backend\.venv\Scripts\python.exe backend/mcp_server.py
# -> http://127.0.0.1:8001/mcp
```

---

## API Endpoint Summary

| Group | Method & Path | Description |
|---|---|---|
| **System** | `GET /health`, `GET /api/info` | Health check with DB counts & MCP tool list |
| **Eval** | `POST /api/eval/token` | Exact contract: creates fresh user from `{diet, allergens, city, budget}`, returns `{token}` |
| **Auth & Profile** | `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `PUT /api/auth/profile` | Auth with salted `scrypt` & profile management |
| **Restaurants** | `GET /api/restaurants/meta`, `GET /api/restaurants/`, `GET /api/restaurants/{id}`, `GET /api/restaurants/{id}/menu` | Multi-filter search & guardrail-aware menus |
| **Cart** | `POST /api/cart/add`, `GET /api/cart/`, `PUT /api/cart/item/{dish_id}`, `DELETE /api/cart/item/{dish_id}`, `DELETE /api/cart/restaurant/{restaurant_id}`, `DELETE /api/cart/clear` | Multi-restaurant grouped cart with backend guardrails |
| **Orders** | `POST /api/orders/preview`, `POST /api/orders/place`, `GET /api/orders/?status=all\|active\|completed\|cancelled`, `GET /api/orders/{id}/track`, `POST /api/orders/{id}/cancel`, `POST /api/orders/{id}/simulate`, `POST /api/orders/{id}/reorder` | Split multi-restaurant checkout, independent tracking & reorder |
| **Genie AI Agent** | `POST /api/chat/message`, `POST /api/chat/stream`, `GET /api/chat/history`, `DELETE /api/chat/history` | Multi-turn ordering chat with SSE & tool traces |

---

## Connecting an MCP Client (Streamable HTTP)

Endpoint: `http://127.0.0.1:8000/mcp` (or your deployed `<PUBLIC_URL>/mcp`)  
Transport: **Streamable HTTP** (`Accept: application/json, text/event-stream`)  
Auth Header: `Authorization: Bearer <YOUR_TOKEN>`

Exposed tools (exact 8 names):
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

---

## Automated Tests & Evaluation Results

### Unit & Integration Tests
```bash
backend\.venv\Scripts\python.exe -m unittest tests/test_api_and_security.py -v
backend\.venv\Scripts\python.exe -m unittest tests/test_mcp_server.py -v
backend\.venv\Scripts\python.exe -m unittest tests/test_multi_restaurant_orders.py -v
```
- **API & Security Tests:** `9 / 9` passed
- **MCP Server & Live `/mcp` Streamable HTTP Tests:** `3 / 3` passed (direct `200 OK`, no 307 redirect)
- **Multi-Restaurant & Multi-Order Tests:** `6 / 6` passed (covers all 14 multi-restaurant/multi-order/security scenarios + agent & MCP flows + combined >₹2,000 threshold)

### End-to-End Evaluation Harness (Actual Measured Results)
```bash
backend\.venv\Scripts\python.exe evaluation/run_eval.py
```
Full report saved to [`evaluation/report.md`](evaluation/report.md) and [`evaluation/report.json`](evaluation/report.json):

| Metric | Measured Value |
|---|---|
| Total Test Cases | **44** (40 dataset intents + 4 security/lifecycle checks) |
| Passed | **44** |
| Failed | **0** |
| Success Rate | **100.0%** |
| Guardrail Violations | **0** |
| Average Tool Calls / Case | **5.07** |
| Average Latency | **92.74 ms** |
| Estimated Cost | ₹0 / Unavailable (deterministic local tool-calling engine; no external LLM key configured) |

---

## Deployment

- **Backend (Render / Docker):** Configured via [`render.yaml`](render.yaml), [`Procfile`](Procfile), and [`Dockerfile`](Dockerfile).
  - Build: `pip install -r requirements.txt`
  - Start: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
  - Health check: `/health`
  - Optional env vars: `OPENAI_API_KEY` or `GEMINI_API_KEY`, `CORS_ORIGINS`, `TWIGGY_DB_PATH` (mount a persistent disk in production so SQLite survives redeploys).
- **Frontend (Vercel):** Configured via [`vercel.json`](vercel.json) serving `frontend/`. Update `window.TWIGGY_CONFIG.API_BASE_URL` in `frontend/config.js` to your deployed backend URL for split deployments.
- **Deployment Status:** Live Application: https://twiggy-genie-api-89f7.onrender.com

Health Check: https://twiggy-genie-api-89f7.onrender.com/health

---

## Screenshots

- Landing / Auth Hero Banner (`frontend/assets/images/hero_banner.jpg`)
- Genie AI Chat with Live Tool Trace & Inline Confirmation Cards
- Explore Restaurants with 8 Cuisine Category Cards & Safe Menu Modal
- Live Cart Panel with Budget Meter & Double-Confirmation Modal
- 5-Stage Order Tracking Timeline & Profile/MCP Settings View

*(Capture live screenshots from `http://127.0.0.1:8000` after launching the server for your submission deck.)*

---

## Architecture

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for system diagrams, database schema, authentication flow, order confirmation security sequence, and MCP architecture.
