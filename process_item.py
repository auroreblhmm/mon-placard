import io
import os
import requests
import numpy as np
from pathlib import Path
from PIL import Image
from sklearn.cluster import KMeans

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass


def remove_background_via_api(image_bytes: bytes) -> bytes:
    """Détoure l'image via l'API remove.bg si une clé est configurée, sinon renvoie l'image telle quelle."""
    api_key = os.environ.get("REMOVE_BG_API_KEY", "").strip()
    if not api_key:
        return image_bytes

    try:
        response = requests.post(
            "https://api.remove.bg/v1.0/removebg",
            files={"image_file": ("item.png", image_bytes, "image/png")},
            data={"size": "auto"},
            headers={"X-Api-Key": api_key},
            timeout=25,
        )
        if response.status_code == 200:
            return response.content
    except Exception:
        pass

    return image_bytes


def _rgb_to_name(r: int, g: int, b: int) -> str:
    """Convertit une couleur RGB en nom de couleur simple en français."""
    palette = {
        "noir": (20, 20, 20),
        "blanc": (245, 245, 245),
        "gris": (128, 128, 128),
        "beige": (210, 190, 150),
        "marron": (110, 70, 40),
        "rouge": (200, 35, 35),
        "rose": (235, 150, 180),
        "orange": (235, 130, 35),
        "jaune": (240, 210, 50),
        "vert": (45, 145, 65),
        "bleu": (40, 90, 200),
        "marine": (25, 35, 90),
        "violet": (130, 60, 170),
    }
    best_name, best_dist = "gris", float("inf")
    for name, (pr, pg, pb) in palette.items():
        dist = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
        if dist < best_dist:
            best_dist = dist
            best_name = name
    return best_name


def extract_dominant_colors(img: Image.Image, n_colors: int = 3) -> list[dict]:
    """Extrait les couleurs dominantes au format attendu par main.py."""
    rgba = np.array(img.convert("RGBA").resize((100, 100)))
    mask = rgba[:, :, 3] > 128
    pixels = rgba[:, :, :3][mask]

    if len(pixels) < 10:
        return []

    k = min(n_colors, len(pixels))
    kmeans = KMeans(n_clusters=k, n_init=5, random_state=42)
    kmeans.fit(pixels)
    centers = kmeans.cluster_centers_.astype(int)

    results = []
    seen = set()
    for r, g, b in centers:
        name = _rgb_to_name(int(r), int(g), int(b))
        hex_code = f"#{r:02x}{g:02x}{b:02x}"
        if name not in seen:
            seen.add(name)
            results.append({"name": name, "hex": hex_code})
    return results

def process_garment(input_path: str, output_dir: str = "processed", max_size: int = 800) -> dict:
    """Redimensionne, détoure (si clé API présente), extrait les couleurs et sauvegarde le PNG dans output_dir."""
    in_path = Path(input_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    img = Image.open(in_path)
    img.thumbnail((max_size, max_size))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    resized_bytes = buf.getvalue()

    cutout_bytes = remove_background_via_api(resized_bytes)

    cutout_img = Image.open(io.BytesIO(cutout_bytes)).convert("RGBA")
    colors = extract_dominant_colors(cutout_img)

    out_path = out_dir / f"{in_path.stem}.png"
    cutout_img.save(out_path, format="PNG", optimize=True)

    return {
        "output": str(out_path),
        "processed_path": str(out_path),
        "path": str(out_path),
        "filename": out_path.name,
        "dominant_colors": colors,
        "colors": [c["hex"] for c in colors],
    }
