import json
import random
from datetime import date
import requests

NEUTRALS = {"noir", "blanc", "gris", "beige", "marron", "bleu_marine", "kaki"}

def get_weather(lat: float, lon: float) -> dict:
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        f"&current=temperature_2m,precipitation"
    )
    try:
        r = requests.get(url, timeout=5)
        r.raise_for_status()
        data = r.json()["current"]
        return {
            "temp": float(data["temperature_2m"]),
            "rain": float(data.get("precipitation", 0.0)) > 0.2,
        }
    except Exception:
        return {"temp": 15.0, "rain": False}

def outfit_signature(outfit: list[dict]) -> str:
    return json.dumps(sorted(i["id"] for i in outfit))

def color_compatibility_score(outfit: list[dict]) -> int:
    all_colors = []
    for item in outfit:
        all_colors.extend(json.loads(item["colors"]))
    vivid = {c for c in all_colors if c not in NEUTRALS}
    if len(vivid) == 0:
        return 30
    if len(vivid) == 1:
        return 35
    if len(vivid) == 2:
        return 10
    return -15

def pattern_compatibility_score(outfit: list[dict]) -> int:
    strong = [i for i in outfit if i["pattern"] in {"rayures", "carreaux", "imprime"}]
    return 25 if len(strong) <= 1 else -30

def anti_routine_score(outfit: list[dict]) -> int:
    today = date.today()
    score = 0
    for item in outfit:
        if not item["last_worn"]:
            score += 10
        else:
            days = (today - date.fromisoformat(item["last_worn"])).days
            if days >= 14:
                score += 8
            elif days <= 3:
                score -= 10
    return score

def score_outfit(outfit: list[dict], liked_sigs: set[str]) -> int:
    base = (
        color_compatibility_score(outfit)
        + pattern_compatibility_score(outfit)
        + anti_routine_score(outfit)
    )
    if outfit_signature(outfit) in liked_sigs:
        base += 20
    return base

def filter_items(items: list[dict], temp: float, rain: bool) -> list[dict]:
    valid = []
    for i in items:
        if i["in_laundry"]:
            continue
        if not (i["temp_min"] <= temp <= i["temp_max"]):
            continue
        if rain and i["category"] in {"manteau", "chaussures"} and not i["waterproof"]:
            continue
        valid.append(i)
    return valid

def generate_outfit(
    all_items: list[dict],
    temp: float,
    rain: bool,
    locked_ids: list[int] | None = None,
    target_category: str | None = None,
    target_color: str | None = None,
    target_pattern: str | None = None,
    mode: str = "complete",
    liked_sigs: set[str] | None = None,
    disliked_sigs: set[str] | None = None,
) -> dict | None:
    locked_ids = set(locked_ids or [])
    liked_sigs = liked_sigs or set()
    disliked_sigs = disliked_sigs or set()
    pool = filter_items(all_items, temp, rain)

    locked_items = [i for i in all_items if i["id"] in locked_ids]
    locked_cats = {i["category"] for i in locked_items}

    # Si une catégorie précise est demandée en complétion, on ne génère que celle-là
    if target_category:
        required_cats = [target_category]
    else:
        required_cats = ["haut", "bas", "chaussures"]
        if temp < 16:
            required_cats.append("pull")
        if temp < 12 or rain:
            required_cats.append("manteau")

    by_cat = {cat: [] for cat in required_cats if cat not in locked_cats}
    for i in pool:
        cat = i["category"]
        if cat in by_cat:
            if target_color and target_color not in json.loads(i["colors"]):
                continue
            if target_pattern and i["pattern"] != target_pattern:
                continue
            by_cat[cat].append(i)

    candidates = []
    for _ in range(80):
        outfit = list(locked_items)
        for cat, items in by_cat.items():
            if items:
                outfit.append(random.choice(items))
        if not outfit:
            continue
        if outfit_signature(outfit) in disliked_sigs:
            continue
        candidates.append((score_outfit(outfit, liked_sigs), outfit))

    if not candidates:
        return None

    if mode == "random":
        good = [c for c in candidates if c[0] >= 0] or candidates
        chosen_score, chosen = random.choice(good)
    else:
        candidates.sort(key=lambda x: x[0], reverse=True)
        chosen_score, chosen = candidates[0]

    return {
        "score": chosen_score,
        "weather": {"temp": temp, "rain": rain},
        "items": chosen,
        "is_liked": outfit_signature(chosen) in liked_sigs,
    }
