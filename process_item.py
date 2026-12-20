import io
import math
from pathlib import Path
import numpy as np
from PIL import Image
from rembg import remove, new_session
from sklearn.cluster import KMeans

# Chargé UNE SEULE FOIS au démarrage (modèle léger et rapide : u2netp)
# Si le détourage manque de finesse, remplace "u2netp" par "u2net"
SESSION = new_session("u2netp")

COLOR_PALETTE = {
    "noir": (20, 20, 20),
    "blanc": (245, 245, 245),
    "gris": (130, 130, 130),
    "beige": (215, 195, 165),
    "marron": (105, 65, 40),
    "bleu_marine": (25, 40, 80),
    "bleu": (55, 110, 195),
    "bleu_clair": (150, 195, 230),
    "rouge": (190, 40, 40),
    "bordeaux": (110, 25, 40),
    "vert": (60, 130, 75),
    "kaki": (115, 115, 65),
    "jaune": (235, 200, 55),
    "orange": (225, 120, 45),
    "rose": (225, 150, 175),
    "violet": (115, 65, 145),
}

def closest_color_name(rgb: tuple[int, int, int]) -> str:
    r, g, b = rgb
    return min(
        COLOR_PALETTE,
        key=lambda name: math.dist((r, g, b), COLOR_PALETTE[name]),
    )

def extract_dominant_colors(image_rgba: Image.Image, n_colors: int = 2) -> list[dict]:
    img_small = image_rgba.copy()
    img_small.thumbnail((120, 120))
    pixels = np.array(img_small)

    opaque_pixels = pixels[pixels[:, :, 3] > 200][:, :3]
    if len(opaque_pixels) == 0:
        return []

    kmeans = KMeans(n_clusters=n_colors, n_init=5, random_state=42)
    kmeans.fit(opaque_pixels)

    counts = np.bincount(kmeans.labels_)
    total = counts.sum()
    sorted_idx = np.argsort(counts)[::-1]

    return [
        {
            "name": closest_color_name(tuple(int(c) for c in kmeans.cluster_centers_[idx])),
            "hex": "#{:02x}{:02x}{:02x}".format(*[int(c) for c in kmeans.cluster_centers_[idx]]),
            "ratio": round(float(counts[idx] / total), 2),
        }
        for idx in sorted_idx
    ]

def process_garment(input_path: str, output_dir: str = "processed") -> dict:
    in_path = Path(input_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{in_path.stem}.png"

    # Réduction préalable de la taille (les photos iPhone font 4000px+, inutile pour un détourage)
    img = Image.open(in_path).convert("RGB")
    img.thumbnail((1024, 1024))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)

    # Détourage avec la session déjà en mémoire
    output_bytes = remove(buf.getvalue(), session=SESSION)
    img_rgba = Image.open(io.BytesIO(output_bytes)).convert("RGBA")

    bbox = img_rgba.getbbox()
    if bbox:
        img_rgba = img_rgba.crop(bbox)

    img_rgba.save(out_path, "PNG")
    colors = extract_dominant_colors(img_rgba, n_colors=2)

    return {
        "source": str(in_path),
        "output": str(out_path),
        "dominant_colors": colors,
    }
