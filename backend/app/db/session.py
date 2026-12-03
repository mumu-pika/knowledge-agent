import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


@lru_cache
def session_factory() -> sessionmaker[Session]:
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is required")
    options = {"pool_pre_ping": True}
    if not url.startswith("sqlite:"):
        options.update(pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
                       max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")))
    return sessionmaker(create_engine(url, **options), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with session_factory()() as db:
        yield db
