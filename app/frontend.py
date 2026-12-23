"""Serve only the compiled React app and its fixed assets on the API origin."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")


def mount_frontend(app: FastAPI, dist: Path = DIST):
    """Register before the MCP root mount. No catch-all paths or source directory."""
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="frontend_assets")

    @app.get("/", include_in_schema=False)
    def index():
        if not (dist / "index.html").is_file():
            return JSONResponse({"detail": "Frontend is not built. Run npm ci and npm run build in frontend/."},
                                status_code=503)
        return FileResponse(dist / "index.html", headers={
            "Cache-Control": "no-store", "Content-Security-Policy": CSP,
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        })

    @app.get("/food-hero.webp", include_in_schema=False)
    def hero():
        if not (dist / "food-hero.webp").is_file():
            return JSONResponse({"detail": "Image not found"}, status_code=404)
        return FileResponse(dist / "food-hero.webp", media_type="image/webp")
