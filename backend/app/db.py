from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from .config import get_settings
from .schema import SCHEMA_SQL


def connect():
    return psycopg.connect(get_settings().database_url, row_factory=dict_row)


def ensure_schema() -> None:
    with connect() as conn:
        conn.execute(SCHEMA_SQL)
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
