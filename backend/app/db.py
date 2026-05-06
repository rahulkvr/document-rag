from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from .config import get_settings
from .schema import build_schema_sql


def connect():
    return psycopg.connect(get_settings().database_url, row_factory=dict_row)


def ensure_schema() -> None:
    settings = get_settings()
    with connect() as conn:
        conn.execute(build_schema_sql(settings.gemini_embedding_dimensions))
        conn.commit()


@contextmanager
def transaction() -> Iterator[psycopg.Connection]:
    """Yield a connection and commit or roll back the surrounding transaction."""

    with connect() as conn:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
