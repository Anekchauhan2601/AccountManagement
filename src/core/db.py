from typing import AsyncIterator

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_timeout=120,
    pool_size=50,
    max_overflow=200,
    connect_args={"server_settings": {"application_name": settings.APP_NAME}},
)

async_session = async_sessionmaker(engine)


async def db_session() -> AsyncIterator[AsyncSession]:
    """
    Database Session Generator.

    :return: A database session.
    """
    async with async_session() as session:  # type: AsyncSession
        async with session.begin():
            try:
                yield session
            except Exception:
                await session.rollback()
                raise


redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)
