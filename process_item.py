import io
import os
import requests
import numpy as np
from PIL import Image
from sklearn.cluster import KMeans

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass


def remove_background_via_api(image_bytes: bytes) -> bytes:
    """Détoure l'image via l'API remove.bg pour préserver les 512 Mo de RAM sur Render."""
    api_key = os.environ.get("REMOVE_BG_API_KEY", "").strip()
    if not api_key:
        # Pas de clé configurée : on retourne l'image d'origine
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

    # Fallback sécurisé si quota dépassé ou erreur réseau
    return image_bytes


def extract_dominant_colors(img: Image.Image, n_colors: int = 3) -> list[str]:
    """Extrait les couleurs dominantes en excluant les pixels transparents."""
    rgba = np.array(img.convert("RGBA").resize((100, 100)))
    mask = rgba[:, :, 3] > 128
    pixels = rgba[:, :, :3][mask]

    if len(pixels) < 10:
        return []

    k = min(n_colors, len(pixels))
    kmeans = KMeans(n_clusters=k, n_init=5, random_state=42)
    kmeans.fit(pixels)
    centers = kmeans.cluster_centers_.astype(int)

    return [f"#{r:02x}{g:02x}{b:02x}" for r, g, b in centers]


def process_clothing_image(image_bytes: bytes, max_size: int = 800) -> tuple[bytes, list[str]]:
    """Redimensionne, détoure (via API) et extrait les couleurs dominantes."""
    img = Image.open(io.BytesIO(image_bytes))
    img.thumbnail((max_size, max_size))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    resized_bytes = buf.getvalue()

    cutout_bytes = remove_background_via_api(resized_bytes)

    cutout_img = Image.open(io.BytesIO(cutout_bytes)).convert("RGBA")
    colors = extract_dominant_colors(cutout_img)

    out_buf = io.BytesIO()
    cutout_img.save(out_buf, format="PNG", optimize=True)
    return out_buf.getvalue(), colors
