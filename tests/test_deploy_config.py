import re
from pathlib import Path
from app.mcp_server import transport_settings

ROOT = Path(__file__).resolve().parents[1]

def _clean(monkeypatch):
    for key in ("PUBLIC_HOSTNAME", "RENDER_EXTERNAL_HOSTNAME", "MCP_ALLOWED_HOSTS", "MCP_ALLOWED_ORIGINS"):
        monkeypatch.delenv(key, raising=False)

def test_render_hostname_is_allowed_automatically(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "twiggy-genie.onrender.com")
    s = transport_settings()
    assert {"twiggy-genie.onrender.com", "twiggy-genie.onrender.com:*"} <= set(s.allowed_hosts)
    assert s.enable_dns_rebinding_protection

def test_scheme_and_slashes_are_stripped_and_wildcards_refused(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("PUBLIC_HOSTNAME", "https://api.example.com/")
    assert "api.example.com" in transport_settings().allowed_hosts
    monkeypatch.setenv("PUBLIC_HOSTNAME", "*.example.com")
    assert not any("*.example" in h for h in transport_settings().allowed_hosts)

def test_unconfigured_hosts_stay_blocked(monkeypatch):
    _clean(monkeypatch)
    hosts = transport_settings().allowed_hosts
    assert "evil.example.com" not in hosts and "*" not in hosts

def test_secrets_and_dataset_cannot_leak_into_image_or_blueprint():
    ignore = (ROOT / ".dockerignore").read_text().split()
    assert {".env", "data", ".git"} <= set(ignore)
    blueprint = (ROOT / "render.yaml").read_text()
    for key in ("DATABASE_URL", "GEMINI_API_KEY"):
        assert re.search(rf"key: {key}\s+sync: false", blueprint), key
    assert "AIza" not in blueprint and "postgresql://" not in blueprint
