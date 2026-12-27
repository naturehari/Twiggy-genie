"""Media asset mapping for Twiggy Genie.

Combines bespoke high-resolution local dark-mode food photography generated in
frontend/assets/images/ with verified Unsplash food photography URLs for
additional cuisines and dishes. Every <img> in the UI also binds an onerror
fallback to /assets/images/hero_banner.jpg so images never appear broken.
"""
from __future__ import annotations

import hashlib
import re

HERO_BANNER = "/assets/images/hero_banner.jpg"
EMPTY_CART_ILLUSTRATION = "/assets/images/empty_cart.svg"
ORDER_SUCCESS_ILLUSTRATION = "/assets/images/order_success.svg"

CUISINE_IMAGES = {
    "south indian": "/assets/images/south_indian.jpg",
    "north indian": "https://images.unsplash.com/photo-1742599361498-79824d24e355?auto=format&fit=crop&w=900&q=80",
    "biryani": "/assets/images/biryani.jpg",
    "chinese": "https://images.unsplash.com/photo-1534422298391-e4f8c172dddb?auto=format&fit=crop&w=900&q=80",
    "street food": "/assets/images/street_food.jpg",
    "seafood": "/assets/images/seafood.jpg",
    "desserts": "https://images.unsplash.com/photo-1666190092159-3171cf0fbb12?auto=format&fit=crop&w=900&q=80",
    "healthy": "/assets/images/healthy.jpg",
}

_CUISINE_POOLS = {
    "south indian": ["/assets/images/south_indian.jpg"],
    "north indian": [
        "https://images.unsplash.com/photo-1742599361498-79824d24e355?auto=format&fit=crop&w=900&q=80",
        "/assets/images/hero_banner.jpg",
    ],
    "biryani": ["/assets/images/biryani.jpg"],
    "chinese": [
        "https://images.unsplash.com/photo-1534422298391-e4f8c172dddb?auto=format&fit=crop&w=900&q=80",
    ],
    "street food": ["/assets/images/street_food.jpg"],
    "seafood": ["/assets/images/seafood.jpg"],
    "desserts": [
        "https://images.unsplash.com/photo-1666190092159-3171cf0fbb12?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1608732220740-5b968fc85631?auto=format&fit=crop&w=900&q=80",
    ],
    "healthy": ["/assets/images/healthy.jpg"],
}

_DISH_KEYWORD_IMAGES = [
    (re.compile(r"brownie|chocolate", re.I),
     "https://images.unsplash.com/photo-1608732220740-5b968fc85631?auto=format&fit=crop&w=800&q=80"),
    (re.compile(r"gulab|rasmalai|custard|chikki|sweet|dessert", re.I),
     "https://images.unsplash.com/photo-1666190092159-3171cf0fbb12?auto=format&fit=crop&w=800&q=80"),
    (re.compile(r"dosa|idli|vada|upma|sambar|lemon rice|coastal", re.I),
     "/assets/images/south_indian.jpg"),
    (re.compile(r"biryani", re.I),
     "/assets/images/biryani.jpg"),
    (re.compile(r"prawn|crab|fish|seafood", re.I),
     "/assets/images/seafood.jpg"),
    (re.compile(r"noodle|fried rice|manchurian|chilli paneer|kung pao|schezwan|chinese", re.I),
     "https://images.unsplash.com/photo-1534422298391-e4f8c172dddb?auto=format&fit=crop&w=800&q=80"),
    (re.compile(r"pani puri|bhel|pav bhaji|vada pav|dabeli|chaat|kathi roll|chole bhature", re.I),
     "/assets/images/street_food.jpg"),
    (re.compile(r"salad|quinoa|grilled chicken|millet|khichdi|sprouts|healthy", re.I),
     "/assets/images/healthy.jpg"),
    (re.compile(r"paneer|butter chicken|dal makhani|rogan josh|paratha|jeera|chettinad", re.I),
     "https://images.unsplash.com/photo-1742599361498-79824d24e355?auto=format&fit=crop&w=800&q=80"),
]


def get_cuisine_image(cuisine: str | None) -> str:
    key = (cuisine or "").strip().lower()
    return CUISINE_IMAGES.get(key, HERO_BANNER)


def get_restaurant_image(restaurant_id: str, cuisine: str | None) -> str:
    key = (cuisine or "").strip().lower()
    pool = _CUISINE_POOLS.get(key, [HERO_BANNER])
    idx = int(hashlib.md5((restaurant_id or "").encode("utf-8")).hexdigest(), 16) % len(pool)
    return pool[idx]


def get_dish_image(dish_id: str, dish_name: str, cuisine: str | None = None) -> str:
    for pattern, url in _DISH_KEYWORD_IMAGES:
        if pattern.search(dish_name or ""):
            return url
    return get_restaurant_image(dish_id or dish_name, cuisine)


def get_all_cuisine_cards() -> list[dict[str, str]]:
    return [
        {"name": "South Indian", "image": CUISINE_IMAGES["south indian"]},
        {"name": "North Indian", "image": CUISINE_IMAGES["north indian"]},
        {"name": "Biryani", "image": CUISINE_IMAGES["biryani"]},
        {"name": "Chinese", "image": CUISINE_IMAGES["chinese"]},
        {"name": "Street Food", "image": CUISINE_IMAGES["street food"]},
        {"name": "Seafood", "image": CUISINE_IMAGES["seafood"]},
        {"name": "Desserts", "image": CUISINE_IMAGES["desserts"]},
        {"name": "Healthy", "image": CUISINE_IMAGES["healthy"]},
    ]
