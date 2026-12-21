import os
import uuid
import json
from datetime import date
from pathlib import Path
from typing import Optional
from outfit_engine import generate_sudoku_packing, swap_sudoku_item

import pillow_heif
pillow_heif.register_heif_opener()

from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from supabase import create_client, Client

from process_item import process_garment
from outfit_engine import generate_outfit, get_weather

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
BUCKET_NAME = "wardrobe"

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

app = FastAPI(title="Mon Placard API")

UPLOAD_DIR = Path("/tmp/uploads")
PROCESSED_DIR = Path("/tmp/processed")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

@app.get("/")
def serve_ui():
    return FileResponse("static/index.html")

@app.post("/items")
async def add_item(
    file: UploadFile = File(...),
    name: str = Form(...),
    category: str = Form(...),
    colors: str = Form(""),
    pattern: str = Form("uni"),
    fit: str = Form("droit"),
    temp_min: int = Form(0),
    temp_max: int = Form(30),
    waterproof: bool = Form(False),
    formality: str = Form("casual"),
):
    ext = Path(file.filename).suffix or ".jpg"
    unique_id = uuid.uuid4().hex
    raw_path = UPLOAD_DIR / f"{unique_id}{ext}"

    with open(raw_path, "wb") as buffer:
        buffer.write(await file.read())

    processed = process_garment(str(raw_path), output_dir=str(PROCESSED_DIR))
    color_list = [c.strip().lower() for c in colors.split(",") if c.strip()]
    if not color_list:
        color_list = [c["name"] for c in processed["dominant_colors"]]

    out_path = Path(processed["output"])
    remote_filename = f"{unique_id}.png"

    with open(out_path, "rb") as f:
        supabase.storage.from_(BUCKET_NAME).upload(
            path=remote_filename,
            file=f.read(),
            file_options={"content-type": "image/png"},
        )

    public_url = supabase.storage.from_(BUCKET_NAME).get_public_url(remote_filename)

    payload = {
        "name": name,
        "image_path": public_url,
        "category": category,
        "colors": json.dumps(color_list),
        "pattern": pattern,
        "fit": fit,
        "temp_min": temp_min,
        "temp_max": temp_max,
        "waterproof": int(waterproof),
        "formality": formality,
    }
    res = supabase.table("items").insert(payload).execute()
    item_id = res.data[0]["id"] if res.data else None

    # Nettoyage local temporaire
    raw_path.unlink(missing_ok=True)
    out_path.unlink(missing_ok=True)

    return {"id": item_id, "image_path": public_url, "colors": color_list}

@app.get("/items")
def list_items():
    res = supabase.table("items").select("*").order("id", desc=True).execute()
    return res.data

class ItemUpdate(BaseModel):
    name: str
    category: str
    colors: str
    pattern: str
    fit: str
    temp_min: int
    temp_max: int
    waterproof: bool

@app.put("/items/{item_id}")
def update_item(item_id: int, data: ItemUpdate):
    color_list = [c.strip().lower() for c in data.colors.split(",") if c.strip()]
    res = (
        supabase.table("items")
        .update({
            "name": data.name,
            "category": data.category,
            "colors": json.dumps(color_list),
            "pattern": data.pattern,
            "fit": data.fit,
            "temp_min": data.temp_min,
            "temp_max": data.temp_max,
            "waterproof": int(data.waterproof),
        })
        .eq("id", item_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="Vêtement introuvable.")
    return {"status": "updated"}

@app.delete("/items/{item_id}")
def delete_item(item_id: int):
    res = supabase.table("items").select("image_path").eq("id", item_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Vêtement introuvable.")
    image_url = res.data[0]["image_path"]
    filename = image_url.split("/")[-1].split("?")[0]
    try:
        supabase.storage.from_(BUCKET_NAME).remove([filename])
    except Exception:
        pass
    supabase.table("items").delete().eq("id", item_id).execute()
    return {"status": "deleted"}

@app.patch("/items/{item_id}/laundry")
def toggle_laundry(item_id: int, in_laundry: bool):
    supabase.table("items").update({"in_laundry": int(in_laundry)}).eq("id", item_id).execute()
    return {"id": item_id, "in_laundry": in_laundry}

@app.post("/items/{item_id}/worn")
def mark_worn(item_id: int):
    today = date.today().isoformat()
    supabase.table("items").update({"last_worn": today}).eq("id", item_id).execute()
    return {"id": item_id, "last_worn": today}

class FeedbackRequest(BaseModel):
    item_ids: list[int]
    status: str

@app.post("/feedback")
def save_feedback(req: FeedbackRequest):
    if req.status not in {"liked", "disliked"}:
        raise HTTPException(status_code=400, detail="Statut invalide.")
    sig = json.dumps(sorted(req.item_ids))
    supabase.table("outfit_feedback").upsert(
        {"item_ids": sig, "status": req.status},
        on_conflict="item_ids",
    ).execute()
    return {"status": req.status, "item_ids": sig}

@app.get("/favorites")
def list_favorites():
    fb_res = supabase.table("outfit_feedback").select("item_ids").eq("status", "liked").order("id", desc=True).execute()
    items_res = supabase.table("items").select("*").execute()
    items_map = {r["id"]: r for r in items_res.data}
    result = []
    for r in fb_res.data:
        ids = json.loads(r["item_ids"])
        outfit = [items_map[i] for i in ids if i in items_map]
        if outfit:
            result.append(outfit)
    return result

class OutfitRequest(BaseModel):
    mode: str = "complete"
    locked_ids: list[int] = []
    target_category: Optional[str] = None
    target_color: Optional[str] = None
    target_pattern: Optional[str] = None
    lat: float = 34.6937
    lon: float = 135.5023
    temp_override: Optional[float] = None
    rain_override: Optional[bool] = None

@app.post("/generate-outfit")
def create_outfit(req: OutfitRequest):
    items = supabase.table("items").select("*").execute().data
    if not items:
        raise HTTPException(status_code=400, detail="Aucun vêtement dans le placard.")

    fb_rows = supabase.table("outfit_feedback").select("item_ids, status").execute().data
    liked_sigs = {r["item_ids"] for r in fb_rows if r["status"] == "liked"}
    disliked_sigs = {r["item_ids"] for r in fb_rows if r["status"] == "disliked"}

    weather = get_weather(req.lat, req.lon)
    temp = req.temp_override if req.temp_override is not None else weather["temp"]
    rain = req.rain_override if req.rain_override is not None else weather["rain"]

    result = generate_outfit(
        all_items=items,
        temp=temp,
        rain=rain,
        locked_ids=req.locked_ids,
        target_category=req.target_category,
        target_color=req.target_color,
        target_pattern=req.target_pattern,
        mode=req.mode,
        liked_sigs=liked_sigs,
        disliked_sigs=disliked_sigs,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Aucune tenue compatible trouvée avec ces critères.")
    return result

from pydantic import BaseModel


class PackingGenerateReq(BaseModel):
    grid_size: int = 3
    min_temp: float = 5
    max_temp: float = 25
    rain: bool = False
    locked_ids: list[str] = []


class PackingSwapReq(BaseModel):
    current_ids: list[str]
    replace_id: str
    min_temp: float = 5
    max_temp: float = 25


class PackingSaveReq(BaseModel):
    name: str
    grid_size: int = 3
    min_temp: float = 5
    max_temp: float = 25
    rain: bool = False
    item_ids: list[str]
    packed_ids: list[str] = []


class PackingToggleReq(BaseModel):
    packed_ids: list[str]


@app.post("/api/packing/generate")
def api_packing_generate(req: PackingGenerateReq):
    items = supabase.table("items").select("*").execute().data or []
    return generate_sudoku_packing(
        items=items,
        grid_size=req.grid_size,
        min_temp=req.min_temp,
        max_temp=req.max_temp,
        rain=req.rain,
        locked_ids=req.locked_ids,
    )


@app.post("/api/packing/swap")
def api_packing_swap(req: PackingSwapReq):
    items = supabase.table("items").select("*").execute().data or []
    new_item = swap_sudoku_item(items, req.current_ids, req.replace_id, req.min_temp, req.max_temp)
    if not new_item:
        return {"ok": False, "item": None}
    return {"ok": True, "item": new_item}


@app.get("/api/packing")
def api_packing_list():
    res = supabase.table("packing_lists").select("*").order("created_at", desc=True).execute()
    return {"lists": res.data or []}


@app.post("/api/packing")
def api_packing_save(req: PackingSaveReq):
    payload = {
        "name": req.name,
        "grid_size": req.grid_size,
        "min_temp": req.min_temp,
        "max_temp": req.max_temp,
        "rain": req.rain,
        "item_ids": req.item_ids,
        "packed_ids": req.packed_ids,
    }
    res = supabase.table("packing_lists").insert(payload).execute()
    return {"list": (res.data or [None])[0]}


@app.patch("/api/packing/{list_id}")
def api_packing_toggle(list_id: str, req: PackingToggleReq):
    res = (
        supabase.table("packing_lists")
        .update({"packed_ids": req.packed_ids})
        .eq("id", list_id)
        .execute()
    )
    return {"list": (res.data or [None])[0]}


@app.delete("/api/packing/{list_id}")
def api_packing_delete(list_id: str):
    supabase.table("packing_lists").delete().eq("id", list_id).execute()
    return {"ok": True}
