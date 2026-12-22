from app.core.config import Settings, get_settings


def test_default_configuration(monkeypatch):
    for field in Settings.model_fields:
        monkeypatch.delenv(f"OPS_{field.upper()}", raising=False)

    settings = Settings(_env_file=None)

    assert settings.app_name == "RogueSpyder Ops"
    assert settings.app_version == "0.1.0-alpha.7"
    assert settings.service_name == "homelab-ops-api"
    assert "http://localhost:5173" in settings.cors_origins


def test_environment_configuration(monkeypatch):
    monkeypatch.setenv("OPS_APP_NAME", "Test Operations Platform")
    monkeypatch.setenv("OPS_APP_VERSION", "9.9.9")
    monkeypatch.setenv("OPS_SERVICE_NAME", "test-ops-api")

    settings = Settings(_env_file=None)

    assert settings.app_name == "Test Operations Platform"
    assert settings.app_version == "9.9.9"
    assert settings.service_name == "test-ops-api"


def test_cors_environment_configuration(monkeypatch):
    monkeypatch.setenv(
        "OPS_CORS_ORIGINS",
        '["https://ops.example.invalid"]',
    )

    settings = Settings(_env_file=None)

    assert settings.cors_origins == [
        "https://ops.example.invalid",
    ]


def test_settings_cache():
    assert get_settings() is get_settings()


def test_settings_instances_are_independent():
    first = Settings(_env_file=None)
    second = Settings(_env_file=None)

    first.cors_origins.append("https://additional.example.invalid")

    assert "https://additional.example.invalid" not in second.cors_origins


def test_dotenv_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("OPS_APP_NAME", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text('OPS_APP_NAME="Dotenv Operations"\n')

    settings = Settings(_env_file=env_file)

    assert settings.app_name == "Dotenv Operations"


def test_environment_overrides_dotenv(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text('OPS_APP_NAME="Dotenv Operations"\n')

    monkeypatch.setenv("OPS_APP_NAME", "Environment Operations")

    settings = Settings(_env_file=env_file)

    assert settings.app_name == "Environment Operations"
