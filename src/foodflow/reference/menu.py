import hashlib
import uuid
from collections.abc import Sequence

from foodflow.world import MenuItem, Restaurant

AREA_OF = {
    "american": "American",
    "burger": "American",
    "chinese": "Chinese",
    "french": "French",
    "greek": "Greek",
    "mediterranean": "Greek",
    "indian": "Indian",
    "italian": "Italian",
    "pizza": "Italian",
    "japanese": "Japanese",
    "sushi": "Japanese",
    "ramen": "Japanese",
    "mexican": "Mexican",
    "tex-mex": "Mexican",
    "moroccan": "Moroccan",
    "spanish": "Spanish",
    "thai": "Thai",
    "turkish": "Turkish",
    "vietnamese": "Vietnamese",
    "filipino": "Filipino",
}
CATEGORY_OF = {
    "seafood": "Seafood",
    "fish": "Seafood",
    "poke": "Seafood",
    "chicken": "Chicken",
    "burger": "Beef",
    "steak_house": "Beef",
    "barbecue": "Pork",
    "breakfast": "Breakfast",
    "bagel": "Breakfast",
    "coffee_shop": "Breakfast",
    "donut": "Dessert",
    "bubble_tea": "Dessert",
    "ice_cream": "Dessert",
    "dessert": "Dessert",
    "juice": "Vegetarian",
    "salad": "Vegetarian",
    "sandwich": "Starter",
    "noodle": "Pasta",
    "korean": "Beef",
    "peruvian": "Chicken",
    "asian": "Chicken",
}
BANDS = {
    "Beef": (1500, 2600),
    "Breakfast": (900, 1600),
    "Chicken": (1400, 2200),
    "Dessert": (600, 900),
    "Goat": (1800, 2800),
    "Lamb": (1900, 3000),
    "Miscellaneous": (1000, 1800),
    "Pasta": (1400, 2200),
    "Pork": (1500, 2400),
    "Seafood": (1800, 2800),
    "Side": (500, 900),
    "Starter": (700, 1300),
    "Vegan": (1200, 1900),
    "Vegetarian": (1200, 1900),
}
TIER_FACTOR = {1: 0.85, 2: 1.0, 3: 1.2}


def rank(*parts: object) -> str:
    return hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()


def price_tier(osm_id: int, amenity: str) -> int:
    if amenity in ("fast_food", "cafe"):
        return 1
    return 3 if int(rank(osm_id)[:8], 16) % 4 == 0 else 2


def price_cents(category: str | None, tier: int, restaurant_id: int, meal_id: int) -> int:
    lo, hi = BANDS.get(category or "Miscellaneous", BANDS["Miscellaneous"])
    frac = int(rank(restaurant_id, meal_id)[:8], 16) / 0xFFFFFFFF
    cents = round((lo + (hi - lo) * frac) * TIER_FACTOR[tier])
    return (cents + 25) // 50 * 50 - 1


def menu_for(restaurant: Restaurant, meals: Sequence[dict], size: int = 8) -> list[MenuItem]:
    area, category = AREA_OF.get(restaurant.cuisine), CATEGORY_OF.get(restaurant.cuisine)

    def order(m: dict) -> tuple[int, str]:
        tier = 0 if area and m["area"] == area else 1 if category and m["category"] == category else 2
        return tier, rank(restaurant.restaurant_id, m["meal_id"])

    return [
        MenuItem(
            str(uuid.uuid5(uuid.NAMESPACE_OID, f"menu:{restaurant.restaurant_id}:{m['meal_id']}")),
            restaurant.restaurant_id,
            m["meal_id"],
            m["name"],
            m["category"] or "Miscellaneous",
            m["area"] or "Unspecified",
            price_cents(m["category"], restaurant.price_tier, restaurant.restaurant_id, m["meal_id"]),
        )
        for m in sorted(meals, key=order)[:size]
    ]
