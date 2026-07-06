"""Accès base de données partagé entre les modules collecte/nettoyage/analyse."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg2
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from ic05.src.ic05 import config

_engine: Engine | None = None


def get_engine() -> Engine:
    """Engine SQLAlchemy partagé, utilisé par pandas (analyse) pour les lectures."""
    global _engine
    if _engine is None:
        _engine = create_engine(config.DB_DSN, pool_pre_ping=True)
    return _engine


@contextmanager
def get_connection() -> Iterator[psycopg2.extensions.connection]:
    """Connexion psycopg2 brute, utilisée pour les upserts (nettoyage/load.py)."""
    conn = psycopg2.connect(
        host=config.DB_HOST,
        port=config.DB_PORT,
        dbname=config.DB_NAME,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
