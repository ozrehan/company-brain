from app.providers import get_provider
from app.router import route


def test_sensitive_routes_local_only():
    r = route(task_type="analysis", complexity=5, sensitivity="confidential")
    assert r.provider == "local"
    assert "Sensitive" in r.reason


def test_classification_routes_local():
    r = route(task_type="classification", complexity=1, sensitivity="internal")
    assert r.provider == "local"


def test_complex_analysis_prefers_strongest_available():
    r = route(task_type="analysis", complexity=5, sensitivity="internal")
    # No external provider configured in tests, so local is the fallback.
    assert r.provider == "local"
    assert "local" in r.fallback or r.fallback == []


def test_unconfigured_providers_raise_not_configured():
    from app.providers import NotConfigured
    import pytest
    for name in ("openai", "ollama", "bedrock"):
        p = get_provider(name)
        assert p.is_configured() is False
        with pytest.raises(NotConfigured):
            p.complete("hi", [])


def test_local_provider_always_configured():
    assert get_provider("local").is_configured() is True
