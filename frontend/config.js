/**
 * Twiggy Genie Frontend Configuration
 * When deployed together with FastAPI on the same origin, leave API_BASE_URL empty.
 * For split deployments (e.g., Vercel frontend + Render backend), set API_BASE_URL
 * to your Render backend origin, e.g. "https://twiggy-genie-api.onrender.com".
 */
window.TWIGGY_CONFIG = {
  API_BASE_URL: "",
  DEFAULT_HERO_FALLBACK: "/assets/images/hero_banner.jpg",
};
