"""SQLAlchemy-based database access with parameterised queries and managed transactions."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from sqlalchemy import URL, Connection, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from qa_framework.core.exceptions import ConfigurationError, DatabaseError
from qa_framework.core.logger import get_logger
from qa_framework.core.settings import DatabaseSettings

logger = get_logger(__name__)

Params = Mapping[str, Any] | None


class DatabaseManager:
    """Owns an engine/connection pool. All SQL must use bound ``:name`` parameters."""

    def __init__(self, settings: DatabaseSettings) -> None:
        if not settings.user:
            raise ConfigurationError("DB_USER is not set; database tests cannot run.")
        self._settings = settings
        self._engine: Engine | None = None

    @property
    def url(self) -> URL:
        s = self._settings
        return URL.create(
            drivername=s.dialect,
            username=s.user,
            password=s.password,
            host=s.host,
            port=s.port,
            database=s.name,
        )

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = create_engine(
                self.url,
                pool_size=self._settings.pool_size,
                pool_pre_ping=True,
                connect_args={"connect_timeout": self._settings.connect_timeout_seconds},
            )
        return self._engine

    def is_available(self) -> bool:
        try:
            self.scalar("SELECT 1")
        except DatabaseError:
            return False
        return True

    @contextmanager
    def transaction(self) -> Iterator[Connection]:
        """Commit on success, roll back on any exception."""
        try:
            with self.engine.begin() as connection:
                yield connection
        except SQLAlchemyError as exc:
            raise DatabaseError(f"Transaction failed: {exc}") from exc

    def fetch_all(self, sql: str, params: Params = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(text(sql), params or {}).mappings()]

    def fetch_one(self, sql: str, params: Params = None) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(text(sql), params or {}).mappings().first()
            return dict(row) if row else None

    def scalar(self, sql: str, params: Params = None) -> Any:
        with self._connect() as conn:
            return conn.execute(text(sql), params or {}).scalar()

    def execute(self, sql: str, params: Params = None) -> int:
        """Run a write statement in its own transaction and return affected row count."""
        with self.transaction() as conn:
            return conn.execute(text(sql), params or {}).rowcount

    def dispose(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None

    @contextmanager
    def _connect(self) -> Iterator[Connection]:
        try:
            with self.engine.connect() as connection:
                yield connection
        except SQLAlchemyError as exc:
            logger.error("Database query failed: %s", exc.__class__.__name__)
            raise DatabaseError(f"Query failed: {exc}") from exc
