import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection

from dotenv import load_dotenv

from apps import Base

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    create_async_engine,
)

load_dotenv()
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_database_url():
    db_url = os.getenv("DATABASE_URL")

    if not db_url:
        database_user = os.getenv("DATABASE_USER")
        database_password = os.getenv("DATABASE_PASSWORD")
        database_host = os.getenv("DATABASE_HOST")
        database_port = os.getenv("DATABASE_PORT")
        database_name = os.getenv("DATABASE_NAME")

        if not all(
            [
                database_user,
                database_password,
                database_host,
                database_port,
                database_name,
            ]
        ):
            raise ValueError(
                "Niether DATABASE_URL environment variable is set, nor other Database information"
            )

        db_url = f"postgresql+asyncpg://{database_user}:{database_password}@{database_host}:{database_port}/{database_name}"

    return db_url


database_url = get_database_url()
config.set_main_option("sqlalchemy.url", database_url)

engine: AsyncEngine = create_async_engine(
    database_url,
    pool_pre_ping=True,
    pool_recycle=3600,
    pool_size=30,
    pool_timeout=100,
)


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table="alembic_version",
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
        await connection.commit()
    await engine.dispose()


if context.is_offline_mode():
    raise NotImplementedError("Offline migrations are not supported")
else:
    asyncio.run(run_async_migrations())
