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

import random

NEUTRAL_COLORS = {"noir", "blanc", "gris", "beige", "marron", "marine", "crème", "taupe"}


def _item_colors(item: dict) -> set[str]:
    raw = item.get("colors") or []
    if isinstance(raw, str):
        return {c.strip().lower() for c in raw.split(",") if c.strip()}
    return {str(c).strip().lower() for c in raw if str(c).strip()}


def _item_pattern(item: dict) -> str:
    return str(item.get("pattern") or "uni").strip().lower()


def _item_category(item: dict) -> str:
    return str(item.get("category") or "").strip().lower()


def _pair_score(a: dict, b: dict) -> int:
    """Calcule un score de compatibilité entre deux vêtements."""
    score = 0
    pa, pb = _item_pattern(a), _item_pattern(b)
    if pa == "uni" or pb == "uni":
        score += 3
    elif pa == pb:
        score -= 1
    else:
        score -= 3  # deux motifs forts différents

    ca, cb = _item_colors(a), _item_colors(b)
    if ca & NEUTRAL_COLORS or cb & NEUTRAL_COLORS:
        score += 2
    if ca and cb and ca == cb:
        score -= 1  # évite le total-look identique
    return score


def _weather_ok(item: dict, min_temp: float, max_temp: float) -> bool:
    t_min = item.get("temp_min")
    t_max = item.get("temp_max")
    if t_min is None or t_max is None:
        return True
    return not (t_max < min_temp or t_min > max_temp)


def generate_sudoku_packing(
    items: list[dict],
    grid_size: int = 3,
    min_temp: float = 5,
    max_temp: float = 25,
    rain: bool = False,
    locked_ids: list[str] | None = None,
) -> dict:
    """Génère une grille 3x3 (9 pièces) ou 4x4 (16 pièces) optimisée."""
    locked_ids = [str(x) for x in (locked_ids or [])]
    size = 4 if grid_size == 4 else 3
    total = size * size

    # Filtrage météo (avec repli si trop peu de pièces)
    filtered = [it for it in items if _weather_ok(it, min_temp, max_temp)]
    relaxed_weather = False
    if len(filtered) < total:
        filtered = list(items)
        relaxed_weather = True

    id_map = {str(it["id"]): it for it in filtered}
    chosen: list[dict] = []
    chosen_ids: set[str] = set()

    # 1. Conserver les pièces verrouillées
    for lid in locked_ids:
        if lid in id_map and lid not in chosen_ids and len(chosen) < total:
            chosen.append(id_map[lid])
            chosen_ids.add(lid)

    # 2. Forcer une pièce imperméable si pluie demandée
    if rain and not any(it.get("waterproof") for it in chosen):
        wp = [it for it in filtered if it.get("waterproof") and str(it["id"]) not in chosen_ids]
        if wp and len(chosen) < total:
            pick = random.choice(wp)
            chosen.append(pick)
            chosen_ids.add(str(pick["id"]))

    # 3. Quotas cibles par ligne logique (hauts, bas, pulls/manteaux, chaussures)
    if size == 3:
        buckets = [
            ("haut", 3),
            ("bas", 3),
            ("pull", 2),
            ("chaussures", 1),
        ]
    else:
        buckets = [
            ("haut", 4),
            ("bas", 4),
            ("pull", 4),
            ("chaussures", 4),
        ]

    # Comptage des pièces déjà choisies par catégorie
    def _matches_bucket(cat: str, bucket: str) -> bool:
        if bucket == "pull":
            return any(k in cat for k in ("pull", "manteau", "veste", "gilet"))
        if bucket == "chaussures":
            return "chaussure" in cat or "shoe" in cat
        return bucket in cat

    # 4. Compléter en maximisant le score croisé
    for bucket, target in buckets:
        current = sum(1 for it in chosen if _matches_bucket(_item_category(it), bucket))
        while current < target and len(chosen) < total:
            candidates = [
                it for it in filtered
                if str(it["id"]) not in chosen_ids and _matches_bucket(_item_category(it), bucket)
            ]
            if not candidates:
                break
            best = max(
                candidates,
                key=lambda c: sum(_pair_score(c, x) for x in chosen) + random.uniform(0, 1.5),
            )
            chosen.append(best)
            chosen_ids.add(str(best["id"]))
            current += 1

    # 5. Compléter avec n'importe quelle pièce restante si un quota manque
    relaxed_palette = False
    while len(chosen) < total:
        candidates = [it for it in filtered if str(it["id"]) not in chosen_ids]
        if not candidates:
            break
        relaxed_palette = True
        best = max(
            candidates,
            key=lambda c: sum(_pair_score(c, x) for x in chosen) + random.uniform(0, 1.5),
        )
        chosen.append(best)
        chosen_ids.add(str(best["id"]))

    # 6. Générer la liste des tenues valides (Haut + Bas) à partir de la grille
    hauts = [it for it in chosen if "haut" in _item_category(it)]
    bas = [it for it in chosen if "bas" in _item_category(it)]
    combos = []
    for h in hauts:
        for b in bas:
            combos.append({
                "top_id": h["id"],
                "top_name": h.get("name", "Haut"),
                "bottom_id": b["id"],
                "bottom_name": b.get("name", "Bas"),
                "score": _pair_score(h, b),
            })
    combos.sort(key=lambda c: c["score"], reverse=True)

    return {
        "grid_size": size,
        "items": chosen,
        "item_ids": [str(it["id"]) for it in chosen],
        "combos": combos,
        "relaxed_weather": relaxed_weather,
        "relaxed_palette": relaxed_palette,
    }


def swap_sudoku_item(
    items: list[dict],
    current_ids: list[str],
    replace_id: str,
    min_temp: float = 5,
    max_temp: float = 25,
) -> dict | None:
    """Remplace une seule case de la grille par une pièce compatible de la même catégorie."""
    id_map = {str(it["id"]): it for it in items}
    old_item = id_map.get(str(replace_id))
    if not old_item:
        return None

    old_cat = _item_category(old_item)
    used = {str(x) for x in current_ids}
    others = [id_map[x] for x in current_ids if x in id_map and x != str(replace_id)]

    candidates = [
        it for it in items
        if str(it["id"]) not in used
        and _item_category(it) == old_cat
        and _weather_ok(it, min_temp, max_temp)
    ]
    if not candidates:
        candidates = [it for it in items if str(it["id"]) not in used and _item_category(it) == old_cat]
    if not candidates:
        return None

    return max(candidates, key=lambda c: sum(_pair_score(c, x) for x in others) + random.uniform(0, 1.5))
