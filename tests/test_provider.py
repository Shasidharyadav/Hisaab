"""Offline configuration and SDK routing tests; never call a provider."""
import os
import sys
from types import ModuleType, SimpleNamespace

import pytest

from hisaab_agent import provider


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in (
        'GOOGLE_CLOUD_PROJECT', 'GOOGLE_CLOUD_LOCATION', 'GOOGLE_API_KEY',
        'GEMINI_API_KEY', 'HISAAB_MODE', 'K_SERVICE',
        'GOOGLE_GENAI_USE_VERTEXAI', 'GOOGLE_GENAI_USE_ENTERPRISE',
        'GEMINI_LIVE_MODEL', 'GEMINI_PLANNER_MODEL',
    ):
        # Track initially absent keys too: the resolver can add them.
        monkeypatch.setenv(name, '')
        monkeypatch.delenv(name)


def test_manual_mode():
    assert provider.provider() is None
    assert not provider.ai_configured()
    with pytest.raises(RuntimeError, match='credentials not configured'):
        provider.configure_adk()


@pytest.mark.parametrize('name', ['GOOGLE_API_KEY', 'GEMINI_API_KEY'])
def test_key_only_uses_developer(monkeypatch, name):
    monkeypatch.setenv(name, 'test-only')
    monkeypatch.setenv('GOOGLE_GENAI_USE_VERTEXAI', 'true')
    assert provider.provider() == 'developer'
    assert provider.ai_configured()
    assert provider.configure_adk() == 'developer'
    assert os.environ['GOOGLE_GENAI_USE_VERTEXAI'] == 'false'
    assert os.environ['GOOGLE_GENAI_USE_ENTERPRISE'] == 'false'
    assert os.environ['GOOGLE_API_KEY'] == 'test-only'


def test_cloud_precedence_and_sdk_routing(monkeypatch):
    monkeypatch.setenv('GOOGLE_CLOUD_PROJECT', 'test-project')
    monkeypatch.setenv('GOOGLE_API_KEY', 'test-only')
    monkeypatch.setenv('GEMINI_API_KEY', 'other-test-only')
    assert provider.configure_adk() == 'vertex'
    assert os.environ['GOOGLE_GENAI_USE_VERTEXAI'] == 'true'
    assert os.environ['GOOGLE_GENAI_USE_ENTERPRISE'] == 'true'
    assert 'GOOGLE_API_KEY' not in os.environ
    assert 'GEMINI_API_KEY' not in os.environ
    assert provider.provider() == 'vertex'


@pytest.mark.parametrize('mode', ['production', 'invalid'])
def test_key_only_not_allowed_outside_local(monkeypatch, mode):
    monkeypatch.setenv('HISAAB_MODE', mode)
    monkeypatch.setenv('GOOGLE_API_KEY', 'test-only')
    assert not provider.ai_configured()


def test_cloud_run_key_only_rejected(monkeypatch):
    monkeypatch.setenv('K_SERVICE', 'example')
    monkeypatch.setenv('GOOGLE_API_KEY', 'test-only')
    assert not provider.ai_configured()


@pytest.mark.parametrize('route', ['developer', 'vertex'])
def test_client_constructor_and_no_fallback(monkeypatch, route):
    calls = []

    def fake_client(**kwargs):
        calls.append(kwargs)
        raise RuntimeError('mock provider unavailable')

    google = ModuleType('google')
    google.genai = SimpleNamespace(Client=fake_client)
    monkeypatch.setitem(sys.modules, 'google', google)
    monkeypatch.setenv('GOOGLE_API_KEY', 'test-only')
    if route == 'vertex':
        monkeypatch.setenv('GOOGLE_CLOUD_PROJECT', 'test-project')
        monkeypatch.setenv('GOOGLE_CLOUD_LOCATION', 'asia-south1')
    with pytest.raises(RuntimeError, match='mock provider unavailable'):
        provider.create_client()
    expected = (
        {'vertexai': True, 'project': 'test-project', 'location': 'asia-south1'}
        if route == 'vertex' else {'vertexai': False, 'api_key': 'test-only'}
    )
    assert calls == [expected]


def test_models_default_and_override(monkeypatch):
    assert provider.planner_model() == 'gemini-3.5-flash-lite'
    assert provider.live_model() == 'gemini-3.8-live'
    monkeypatch.setenv('GEMINI_PLANNER_MODEL', 'example-planner')
    monkeypatch.setenv('GEMINI_LIVE_MODEL', 'example-live')
    assert provider.planner_model() == 'example-planner'
    assert provider.live_model() == 'example-live'


def test_key_only_gateway_configuration(monkeypatch):
    from app.main import config
    monkeypatch.setenv('GOOGLE_API_KEY', 'test-only')
    result = config()
    assert result['cloud_configured'] is True
    assert 'test-only' not in str(result)
    assert not any(result['capabilities'].values())
