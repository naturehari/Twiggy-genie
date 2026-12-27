
import json
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"

files = ["restaurants.json", "dishes.json", "intents.json"]

for filename in files:
    path = DATA_DIR / filename

    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)

    print(f"\n--- {filename} ---")
    print("Total records:", len(data))

    if isinstance(data, list) and data:
        print("Available fields:", list(data[0].keys()))
        print("First record:", data[0])
    elif isinstance(data, dict):
        print("Top-level keys:", list(data.keys()))
