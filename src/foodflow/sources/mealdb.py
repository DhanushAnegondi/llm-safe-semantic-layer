import json
from datetime import date
from pathlib import Path

import httpx

from foodflow.reference.menu import AREA_OF
from foodflow.sources import land, reference_path, request

BASE = "https://www.themealdb.com/api/json/v1/1"


def fetch(landing_dir: Path, fetch_date: date, client: httpx.Client) -> Path:
    path = reference_path(landing_dir, "mealdb", fetch_date)
    if path.exists():
        return path
    listed = json.loads(request(client, "GET", f"{BASE}/list.php", "meals", params={"c": "list"}))["meals"]
    categories = [m["strCategory"] for m in listed]
    areas = sorted(set(AREA_OF.values()))
    landed = {
        "category": {
            c: json.loads(request(client, "GET", f"{BASE}/filter.php", "meals", params={"c": c})) for c in categories
        },
        "area": {a: json.loads(request(client, "GET", f"{BASE}/filter.php", "meals", params={"a": a})) for a in areas},
    }
    return land(path, json.dumps(landed).encode())


def parse(path: Path) -> list[dict]:
    landed = json.loads(path.read_bytes())
    meals: dict[int, dict] = {}
    for response in landed["category"].values():
        for m in response["meals"] or []:
            meals[int(m["idMeal"])] = {
                "meal_id": int(m["idMeal"]),
                "name": m["strMeal"],
                "category": None,
                "area": m.get("strArea"),
            }
    for category, response in landed["category"].items():
        for m in response["meals"] or []:
            meals[int(m["idMeal"])]["category"] = category
    for response in landed["area"].values():
        for m in response["meals"] or []:
            row = meals.setdefault(
                int(m["idMeal"]), {"meal_id": int(m["idMeal"]), "name": m["strMeal"], "category": None}
            )
            row["area"] = m["strArea"]
    return sorted(meals.values(), key=lambda m: m["meal_id"])
