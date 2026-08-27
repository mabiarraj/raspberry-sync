import hashlib
import time
from pathlib import Path

from fastapi import Body, FastAPI
from fastapi.responses import FileResponse

app = FastAPI()

image_path = Path("/app/data/image.jpg")
index_path = Path(__file__).parent / "index.html"
last_seen = 0


@app.get("/")
def index():
    return FileResponse(index_path)


@app.post("/image")
def upload_image(image: bytes = Body(..., media_type="application/octet-stream")):
    image_path.write_bytes(image)
    return {"ok": True}


@app.get("/image")
def get_image():
    return FileResponse(image_path)


@app.get("/metadata")
def get_metadata():
    global last_seen
    last_seen = time.time()

    if not image_path.exists():
        return {"version": None}

    image = image_path.read_bytes()
    return {"version": hashlib.sha256(image).hexdigest()}


@app.get("/status")
def get_status():
    age = time.time() - last_seen
    return {
        "online": age < 30,
        "last_seen_seconds_ago": round(age),
    }
