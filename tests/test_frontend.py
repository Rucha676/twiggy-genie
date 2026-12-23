"""Static UI routing is exact and does not expose private project files."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.frontend import mount_frontend


def test_frontend_build_missing(tmp_path):
    app = FastAPI()
    mount_frontend(app, tmp_path)
    with TestClient(app) as client:
        assert client.get("/").status_code == 503
        assert client.get("/food-hero.webp").status_code == 404


def test_frontend_static_and_security(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('test')", encoding="utf-8")
    (tmp_path / "index.html").write_text("<html>Genie</html>", encoding="utf-8")
    (tmp_path / "food-hero.webp").write_bytes(b"test")
    (tmp_path / ".env").write_text("DO_NOT_EXPOSE", encoding="utf-8")
    app = FastAPI()
    mount_frontend(app, tmp_path)
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200 and "Genie" in page.text
        assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
        assert page.headers["Cache-Control"] == "no-store"
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/food-hero.webp").headers["content-type"] == "image/webp"
        assert client.get("/.env").status_code == 404
        assert "DO_NOT_EXPOSE" not in client.get("/assets/%2e%2e/.env").text
