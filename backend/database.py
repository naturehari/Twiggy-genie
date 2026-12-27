import json
import sqlite3
from pathlib import Path

from config import DATA_DIR, DB_PATH


def get_connection(db_path: Path | None = None):
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _get_columns(cursor: sqlite3.Cursor, table_name: str) -> set[str]:
    rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row[1] for row in rows}


def _add_column_if_missing(cursor: sqlite3.Cursor, table_name: str, column: str, definition: str):
    cols = _get_columns(cursor, table_name)
    if column not in cols:
        cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column} {definition}")


def initialize_database(db_path: Path | None = None):
    conn = get_connection(db_path)
    cursor = conn.cursor()

    cursor.executescript("""
    CREATE TABLE IF NOT EXISTS restaurants (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        city TEXT NOT NULL,
        cuisine TEXT,
        description TEXT,
        lat REAL,
        lng REAL,
        rating REAL,
        open_hours TEXT,
        is_open INTEGER,
        price_band INTEGER
    );

    CREATE TABLE IF NOT EXISTS dishes (
        id TEXT PRIMARY KEY,
        restaurant_id TEXT NOT NULL,
        name TEXT NOT NULL,
        veg_type TEXT,
        jain_friendly INTEGER,
        spice_level INTEGER,
        allergens TEXT,
        price REAL,
        prep_minutes INTEGER,
        rating REAL,
        FOREIGN KEY (restaurant_id)
            REFERENCES restaurants(id)
    );

    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE,
        password_hash TEXT,
        address TEXT,
        diet TEXT,
        allergens TEXT DEFAULT '[]',
        city TEXT,
        default_budget REAL DEFAULT 500,
        token TEXT UNIQUE
    );

    CREATE TABLE IF NOT EXISTS carts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL UNIQUE,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS cart_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cart_id INTEGER NOT NULL,
        dish_id TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        FOREIGN KEY (cart_id) REFERENCES carts(id),
        FOREIGN KEY (dish_id) REFERENCES dishes(id)
    );

    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        status TEXT NOT NULL,
        total REAL NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        dish_id TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        price REAL NOT NULL,
        FOREIGN KEY (order_id) REFERENCES orders(id),
        FOREIGN KEY (dish_id) REFERENCES dishes(id)
    );

    CREATE TABLE IF NOT EXISTS confirmations (
        id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        cart_snapshot TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used INTEGER DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS checkout_groups (
        id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        confirmation_id TEXT,
        total REAL NOT NULL DEFAULT 0,
        order_count INTEGER NOT NULL DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        session_id TEXT NOT NULL DEFAULT 'default',
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        tool_trace TEXT DEFAULT '[]',
        metadata TEXT DEFAULT '{}',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );

    CREATE INDEX IF NOT EXISTS idx_dishes_restaurant ON dishes(restaurant_id);
    CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(city);
    CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
    CREATE INDEX IF NOT EXISTS idx_confirmations_user ON confirmations(user_id);
    CREATE INDEX IF NOT EXISTS idx_chat_user_session ON chat_messages(user_id, session_id);
    CREATE INDEX IF NOT EXISTS idx_checkout_groups_user ON checkout_groups(user_id);
    """)

    # Non-breaking schema upgrades for existing twiggy.db
    _add_column_if_missing(cursor, "users", "name", "TEXT DEFAULT ''")
    _add_column_if_missing(cursor, "users", "created_at", "TEXT")
    _add_column_if_missing(cursor, "users", "is_eval", "INTEGER DEFAULT 0")

    _add_column_if_missing(cursor, "orders", "restaurant_id", "TEXT")
    _add_column_if_missing(cursor, "orders", "restaurant_name", "TEXT")
    _add_column_if_missing(cursor, "orders", "delivery_address", "TEXT")
    _add_column_if_missing(cursor, "orders", "eta_minutes", "INTEGER")
    _add_column_if_missing(cursor, "orders", "updated_at", "TEXT")
    _add_column_if_missing(cursor, "orders", "cancelled_reason", "TEXT")
    _add_column_if_missing(cursor, "orders", "confirmation_id", "TEXT")
    _add_column_if_missing(cursor, "orders", "notes", "TEXT DEFAULT ''")
    _add_column_if_missing(cursor, "orders", "checkout_group_id", "TEXT")

    _add_column_if_missing(cursor, "order_items", "dish_name", "TEXT")
    _add_column_if_missing(cursor, "order_items", "veg_type", "TEXT")
    _add_column_if_missing(cursor, "order_items", "spice_level", "INTEGER")

    _add_column_if_missing(cursor, "confirmations", "total", "REAL DEFAULT 0")
    _add_column_if_missing(cursor, "confirmations", "high_value", "INTEGER DEFAULT 0")
    _add_column_if_missing(cursor, "confirmations", "invalidated", "INTEGER DEFAULT 0")
    _add_column_if_missing(cursor, "confirmations", "cart_hash", "TEXT DEFAULT ''")
    _add_column_if_missing(cursor, "confirmations", "created_at", "TEXT")
    _add_column_if_missing(cursor, "confirmations", "checkout_group_id", "TEXT")
    _add_column_if_missing(cursor, "confirmations", "order_count", "INTEGER DEFAULT 1")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_checkout_group ON orders(checkout_group_id)")

    conn.commit()

    restaurant_count = cursor.execute(
        "SELECT COUNT(*) FROM restaurants"
    ).fetchone()[0]

    dish_count = cursor.execute(
        "SELECT COUNT(*) FROM dishes"
    ).fetchone()[0]

    if restaurant_count == 0 and dish_count == 0:
        with open(DATA_DIR / "restaurants.json", encoding="utf-8") as f:
            restaurants = json.load(f)

        with open(DATA_DIR / "dishes.json", encoding="utf-8") as f:
            dishes = json.load(f)

        cursor.executemany("""
        INSERT INTO restaurants (
            id, name, city, cuisine, description,
            lat, lng, rating, open_hours, is_open, price_band
        ) VALUES (
            :id, :name, :city, :cuisine, :description,
            :lat, :lng, :rating, :open_hours, :is_open, :price_band
        )
        """, restaurants)

        prepared_dishes = []
        for dish in dishes:
            d = dict(dish)
            d["allergens"] = json.dumps(d["allergens"])
            d["jain_friendly"] = int(d["jain_friendly"])
            prepared_dishes.append(d)

        cursor.executemany("""
        INSERT INTO dishes (
            id, restaurant_id, name, veg_type,
            jain_friendly, spice_level, allergens,
            price, prep_minutes, rating
        ) VALUES (
            :id, :restaurant_id, :name, :veg_type,
            :jain_friendly, :spice_level, :allergens,
            :price, :prep_minutes, :rating
        )
        """, prepared_dishes)

        conn.commit()

    restaurant_count = cursor.execute(
        "SELECT COUNT(*) FROM restaurants"
    ).fetchone()[0]

    dish_count = cursor.execute(
        "SELECT COUNT(*) FROM dishes"
    ).fetchone()[0]

    conn.close()

    return restaurant_count, dish_count


if __name__ == "__main__":
    restaurants, dishes = initialize_database()
    print("Twiggy Genie Database Initialized!")
    print("Restaurants:", restaurants)
    print("Dishes:", dishes)
    print("Database:", DB_PATH)
