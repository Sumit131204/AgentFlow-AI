import pytest
from pydantic import SecretStr, ValidationError

from app.runtime import BrokerSettings, Settings


def test_required_database_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTFLOW_DATABASE_URL", raising=False)
    with pytest.raises(ValidationError, match="database_url"):
        Settings()  # type: ignore[call-arg]
    monkeypatch.setenv("AGENTFLOW_DATABASE_URL", "sqlite:///test-secret")
    with pytest.raises(ValidationError, match="PostgreSQL") as error:
        Settings()  # type: ignore[call-arg]
    assert "test-secret" not in str(error.value)
    monkeypatch.setenv("AGENTFLOW_DATABASE_URL", "postgresql://db/agentflow")
    monkeypatch.setenv("AGENTFLOW_MEMORY__HOST", "chroma")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.memory.host == "chroma"


@pytest.mark.parametrize(
    "url",
    [
        "redis://127.0.0.1",
        "redis://127.0.0.1/",
        "redis://127.0.0.1/0",
        "redis://127.0.0.1/15",
        "redis://127.0.0.1/%31",
        "rediss://127.0.0.1/1?ssl_cert_reqs=required",
    ],
)
def test_valid_redis_database_url(url: str) -> None:
    settings = BrokerSettings(redis_url=SecretStr(url))
    assert settings.redis_url.get_secret_value() == url


@pytest.mark.parametrize("database", ["not-a-db", "-1", "1/2", "%2D1"])
def test_invalid_redis_database_url_is_rejected_without_leaking_credentials(database: str) -> None:
    with pytest.raises(ValidationError, match="nonnegative database number") as error:
        BrokerSettings(redis_url=SecretStr(f"redis://:test-secret@127.0.0.1/{database}"))
    assert "test-secret" not in str(error.value)
