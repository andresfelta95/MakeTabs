from app.config import Settings


def test_development_mode_has_to_be_asked_for(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT")
    settings = Settings(_env_file=None)
    assert not settings.is_dev
    assert settings.session_cookie == "__Host-mt_session"
    assert Settings(_env_file=None, environment="development").is_dev
