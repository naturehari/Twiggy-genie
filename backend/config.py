import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
FRONTEND_DIR = BASE_DIR / "frontend"

# Database configuration (supports SQLite path override for persistent disks like Render)
_env_db_path = os.getenv("TWIGGY_DB_PATH", "").strip()
_env_db_url = os.getenv("DATABASE_URL", "").strip()
if _env_db_path:
    DB_PATH = Path(_env_db_path)
elif _env_db_url.startswith("sqlite:///"):
    DB_PATH = Path(_env_db_url.replace("sqlite:///", "", 1))
else:
    DB_PATH = BASE_DIR / "twiggy.db"

# Security & auth
TOKEN_TTL_DAYS = int(os.getenv("TOKEN_TTL_DAYS", "30"))
CONFIRMATION_TTL_MINUTES = int(os.getenv("CONFIRMATION_TTL_MINUTES", "5"))
HIGH_VALUE_THRESHOLD = float(os.getenv("HIGH_VALUE_THRESHOLD", "2000"))
MAX_ITEM_QUANTITY = int(os.getenv("MAX_ITEM_QUANTITY", "50"))

# Server
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
MCP_PORT = int(os.getenv("MCP_PORT", "8001"))
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", f"http://127.0.0.1:{PORT}")

# CORS
_raw_cors = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000,*"
)
CORS_ORIGINS = [origin.strip() for origin in _raw_cors.split(",") if origin.strip()]

# Optional external LLM configuration (OpenAI-compatible or Gemini)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").strip().lower()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()

SUPPORTED_DIETS = ("veg", "jain", "eggetarian", "nonveg")
SUPPORTED_ALLERGENS = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")
ORDER_STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
CANCELLABLE_STAGES = ("PLACED", "ACCEPTED")

CITY_COORDS = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}
