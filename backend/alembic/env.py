from alembic import context
from app.store import Base, postgres_engine


def run_migrations() -> None:
    engine = postgres_engine(context.config.attributes["database_url"])
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
