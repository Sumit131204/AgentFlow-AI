from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit

from alembic.config import Config
from langgraph.checkpoint.postgres import PostgresSaver
from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

from alembic import command
from app.contracts import Limits
from app.live import ConfiguredProvider
from app.memory import Memory, MemorySettings
from app.providers import ModelConfig
from app.store import Store, postgres_engine
from app.workflow import Workflow


class BrokerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENTFLOW_", env_nested_delimiter="__", hide_input_in_errors=True
    )
    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6379/0")

    @field_validator("redis_url")
    @classmethod
    def redis_uri(cls, value: SecretStr) -> SecretStr:
        try:
            url = urlsplit(value.get_secret_value())
            if url.scheme not in ("redis", "rediss") or not url.hostname or url.port == 0:
                raise ValueError
            database = unquote(url.path.removeprefix("/"))
            if database and int(database) < 0:
                raise ValueError
        except ValueError:
            raise ValueError(
                "Redis URL must be a redis or rediss connection URI with a nonnegative database number"
            ) from None
        return value


class Settings(BrokerSettings):
    database_url: SecretStr
    memory: MemorySettings = MemorySettings()
    models: ModelConfig = ModelConfig()
    limits: Limits = Limits()

    @field_validator("database_url")
    @classmethod
    def postgres_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
            if url.drivername != "postgresql" or not url.database:
                raise ValueError
        except Exception:
            raise ValueError("database URL must be a PostgreSQL connection URI") from None
        return value


def initialize_database(settings: Settings) -> None:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    config.attributes["database_url"] = settings.database_url.get_secret_value()
    command.upgrade(config, "head")
    with PostgresSaver.from_conn_string(settings.database_url.get_secret_value()) as saver:
        saver.setup()


@contextmanager
def open_workflow(settings: Settings) -> Iterator[Workflow]:
    dsn = settings.database_url.get_secret_value()
    engine = postgres_engine(dsn)
    try:
        with PostgresSaver.from_conn_string(dsn) as saver:
            yield Workflow(
                Store(engine, settings.models, settings.memory.workspace),
                saver,
                ConfiguredProvider(settings.models),
                checkpoint_connection=saver.conn,
                memory=Memory(settings.memory),
            )
    finally:
        engine.dispose()
