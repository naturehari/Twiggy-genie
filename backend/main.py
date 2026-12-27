import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Ensure backend modules are importable whether launched from root or backend/
_BACKEND_DIR = Path(__file__).resolve().parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from agent_routes import router as agent_router
from auth_routes import router as auth_router
from cart_routes import router as cart_router
from config import CORS_ORIGINS, FRONTEND_DIR, HOST, PORT, PUBLIC_BASE_URL
from database import get_connection, initialize_database
from eval_routes import router as eval_router
from mcp_server import REQUIRED_TOOL_NAMES, create_mcp_asgi_app, mcp
from order_routes import router as order_router
from restaurant_routes import router as restaurant_router

mcp_asgi_app = create_mcp_asgi_app(streamable_http_path="/")


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie API",
    description=(
        "AI-powered food ordering platform with FastAPI commerce APIs, "
        "dietary/allergen safety guardrails, explicit order confirmation security, "
        "a remote Streamable HTTP MCP server at /mcp, and the Genie AI assistant."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False if "*" in CORS_ORIGINS else True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Routers
app.include_router(restaurant_router)
app.include_router(auth_router)
app.include_router(eval_router)
app.include_router(cart_router)
app.include_router(order_router)
app.include_router(agent_router)

# Remote Streamable HTTP MCP Server mounted at /mcp
# Lightweight pure-ASGI middleware (zero buffering/deadlock risk) so POST /mcp returns 200 directly
class _NormalizeMCPPathMiddleware:
    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
        await self.asgi_app(scope, receive, send)


app.add_middleware(_NormalizeMCPPathMiddleware)
app.mount("/mcp", mcp_asgi_app)


@app.get("/health", tags=["System"])
def health():
    conn = get_connection()
    try:
        r_count = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        d_count = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
    finally:
        conn.close()
    return {
        "status": "healthy",
        "service": "Twiggy Genie",
        "version": "2.0.0",
        "database": {
            "connected": True,
            "restaurants": r_count,
            "dishes": d_count,
        },
        "mcp": {
            "transport": "streamable-http",
            "endpoint": "/mcp",
            "tools": list(REQUIRED_TOOL_NAMES),
        },
    }


@app.get("/api/info", tags=["System"])
def api_info():
    return {
        "name": "Twiggy Genie API",
        "version": "2.0.0",
        "docs": "/docs",
        "health": "/health",
        "mcp_endpoint": f"{PUBLIC_BASE_URL.rstrip('/')}/mcp",
        "mcp_tools": list(REQUIRED_TOOL_NAMES),
    }


# Serve Frontend Static Assets & SPA
if FRONTEND_DIR.exists():
    assets_dir = FRONTEND_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/styles.css", include_in_schema=False)
    def serve_styles():
        return FileResponse(FRONTEND_DIR / "styles.css", media_type="text/css")

    @app.get("/app.js", include_in_schema=False)
    def serve_app_js():
        return FileResponse(FRONTEND_DIR / "app.js", media_type="application/javascript")

    @app.get("/config.js", include_in_schema=False)
    def serve_config_js():
        return FileResponse(FRONTEND_DIR / "config.js", media_type="application/javascript")

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(FRONTEND_DIR / "index.html", media_type="text/html")
else:
    @app.get("/")
    def home():
        return {"message": "Welcome to Twiggy Genie!", "status": "Running"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=HOST, port=PORT, reload=False)
