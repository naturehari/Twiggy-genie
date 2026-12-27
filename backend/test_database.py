from database import get_connection

conn = get_connection()

restaurants = conn.execute(
    "SELECT id, name, city FROM restaurants LIMIT 5"
).fetchall()

dishes = conn.execute(
    "SELECT id, name, price FROM dishes LIMIT 5"
).fetchall()

print("\n--- RESTAURANTS ---")
for restaurant in restaurants:
    print(dict(restaurant))

print("\n--- DISHES ---")
for dish in dishes:
    print(dict(dish))

conn.close()