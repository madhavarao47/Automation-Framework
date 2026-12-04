"""Database smoke test (skipped until database.enabled and DB_USER are configured)."""

import pytest

from qa_framework.core.database_manager import DatabaseManager


@pytest.mark.smoke
def test_database_is_reachable(db: DatabaseManager) -> None:
    assert db.scalar("SELECT 1") == 1
