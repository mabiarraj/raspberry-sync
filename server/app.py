import hashlib
import hmac
import os
import time
from pathlib import Path

from fastapi import Body, FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

image_path = Path("/app/data/image.jpg")
index_path = Path(__file__).parent / "index.html"
last_seen = 0

COOKIE_NAME = "photobox_session"
SESSION_SECONDS = 90 * 24 * 60 * 60
LEGACY_HOST = "raspberry-sync-production.up.railway.app"


def password():
    return os.environ.get("password", "")


def sign(expiry, secret):
    return hmac.new(
        secret.encode("utf-8"),
        f"photobox-session:{expiry}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def authenticated(request):
    secret = password()
    token = request.cookies.get(COOKIE_NAME, "")
    if not secret:
        return False

    try:
        expiry, signature = token.split(".", 1)
        if int(expiry) <= time.time():
            return False
        return hmac.compare_digest(signature.encode("utf-8"), sign(expiry, secret).encode("ascii"))
    except (ValueError, UnicodeError):
        return False


def login_page(error="", status_code=200):
    return HTMLResponse(
        """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Photobox</title>
<style>
body { margin:0; min-height:100vh; display:grid; place-items:center;
       background:#000; color:white; font-family:system-ui,sans-serif; }
form { width:min(320px,85vw); display:grid; gap:16px; }
h1 { margin:0; font-size:28px; }
input,button { box-sizing:border-box; width:100%; padding:16px;
       border-radius:12px; font-size:18px; }
input { color:white; background:#181818; border:1px solid #555; }
button { border:0; background:#22c55e; color:black; font-weight:bold; cursor:pointer; }
.error { color:#fca5a5; margin:0; }
</style>
</head>
<body>
<form method="post" action="/login">
<h1>Photobox</h1>
<label for="password">Enter your password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus>
""" + (f'<p class="error" role="alert">{error}</p>' if error else "") + """
<button type="submit">Unlock</button>
</form>
</body>
</html>""",
        status_code=status_code,
    )


@app.middleware("http")
async def require_session(request: Request, call_next):
    path = request.url.path

    # Keep existing, deployed frame clients working on the original Railway URL.
    # These legacy read endpoints are not private until the clients are updated.
    legacy_read = (
        request.url.hostname == LEGACY_HOST
        and request.method == "GET"
        and path in {"/metadata", "/image"}
    )

    if path == "/robots.txt":
        response = HTMLResponse("User-agent: *\nDisallow: /\n", media_type="text/plain")
    elif path == "/login" or legacy_read or authenticated(request):
        response = await call_next(request)
    elif not password():
        response = JSONResponse({"detail": "Photobox password is not configured"}, status_code=503)
    elif path == "/" and request.method == "GET":
        response = RedirectResponse("/login", status_code=303)
    else:
        response = JSONResponse({"detail": "Authentication required"}, status_code=401)

    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/login")
def login(request: Request):
    if authenticated(request):
        return RedirectResponse("/", status_code=303)
    if not password():
        return login_page("Photobox password is not configured.", 503)
    return login_page()


@app.post("/login")
def unlock(password_input: str = Form(..., alias="password")):
    secret = password()
    if not secret:
        return login_page("Photobox password is not configured.", 503)
    if not hmac.compare_digest(password_input.encode("utf-8"), secret.encode("utf-8")):
        return login_page("Incorrect password.", 401)

    expiry = str(int(time.time()) + SESSION_SECONDS)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        COOKIE_NAME,
        f"{expiry}.{sign(expiry, secret)}",
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/",
    )
    return response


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
