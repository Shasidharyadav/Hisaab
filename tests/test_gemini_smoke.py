"""Configuration regression only: never contact real providers in CI."""
import pytest
from scripts.gemini_smoke import smoke_configuration


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (
        "HISAAB_SMOKE_PROVIDER", "HISAAB_MODE", "K_SERVICE",
        "HISAAB_RUNTIME_RESOURCE", "GOOGLE_API_KEY", "GEMINI_API_KEY",
        "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION",
        "GEMINI_PLANNER_MODEL", "GEMINI_LIVE_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)


def vertex_env(monkeypatch):
    for name, value in {
        "HISAAB_SMOKE_PROVIDER": "vertex",
        "GOOGLE_CLOUD_PROJECT": "qa-placeholder",
        "GOOGLE_CLOUD_LOCATION": "asia-south1",
        "GEMINI_PLANNER_MODEL": "qa-planner",
        "GEMINI_LIVE_MODEL": "qa-live",
    }.items():
        monkeypatch.setenv(name, value)


def test_developer_is_default_but_needs_credentials(monkeypatch):
    assert smoke_configuration() is None
    monkeypatch.setenv("GOOGLE_API_KEY", "test-placeholder")
    assert smoke_configuration() == "developer"
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "qa-placeholder")
    assert smoke_configuration() is None


def test_vertex_requires_explicit_configuration(monkeypatch):
    vertex_env(monkeypatch)
    assert smoke_configuration() == "vertex"
    monkeypatch.delenv("GEMINI_LIVE_MODEL")
    assert smoke_configuration() is None


@pytest.mark.parametrize("name,value", [
    ("HISAAB_MODE", "production"),
    ("K_SERVICE", "qa"),
    ("HISAAB_RUNTIME_RESOURCE", "qa"),
    ("GOOGLE_API_KEY", "test-placeholder"),
    ("GEMINI_API_KEY", "test-placeholder"),
    ("GOOGLE_CLOUD_LOCATION", " "),
])
def test_vertex_rejects_unsafe_or_ambiguous_configuration(monkeypatch, name, value):
    vertex_env(monkeypatch)
    monkeypatch.setenv(name, value)
    assert smoke_configuration() is None
