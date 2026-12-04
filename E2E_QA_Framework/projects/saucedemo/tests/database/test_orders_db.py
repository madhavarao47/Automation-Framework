"""Database: order ledger persistence, integrity and transaction behaviour."""

from __future__ import annotations

import allure
import pytest
from sqlalchemy import text

from database.queries import Customer, NewOrder, OrderItem, OrderRepository, OrderSQL
from database.validators import (
    assert_order_items_match,
    assert_order_matches,
    assert_order_totals_consistent,
    assert_referential_integrity,
)
from qa_framework.core.database_manager import DatabaseManager
from qa_framework.core.exceptions import DatabaseError
from qa_framework.utilities.data_reader import read_json, unique_reference, unique_suffix

DATA = read_json("database_data/orders.json")


def _order(status: str = "CREATED") -> NewOrder:
    customer = DATA["customer"]
    return NewOrder.build(
        reference=unique_reference(),
        customer=Customer(username=f"qa_db_{unique_suffix()}", **customer),
        items=[OrderItem.from_dict(item) for item in DATA["items"]],
        tax=DATA["tax"],
        status=status,
        source="DB_TEST",
    )


@allure.feature("Database")
@pytest.mark.smoke
def test_database_is_reachable(db: DatabaseManager) -> None:
    assert db.scalar("SELECT 1") == 1


@allure.feature("Database")
@pytest.mark.regression
def test_order_is_persisted_with_items(order_repository: OrderRepository) -> None:
    order = _order()

    order_id = order_repository.create_order(order)

    assert_order_matches(order_repository.get_order(order.reference), order)
    assert_order_items_match(order_repository, order_id, order)
    assert_order_totals_consistent(order_repository, order.reference)


@allure.feature("Database")
@pytest.mark.regression
def test_order_status_update(order_repository: OrderRepository) -> None:
    order = _order()
    order_repository.create_order(order)

    updated = order_repository.update_status(order.reference, "COMPLETED")

    assert updated == 1
    assert order_repository.get_order(order.reference)["status"] == "COMPLETED"


@allure.feature("Database")
@pytest.mark.regression
def test_referential_integrity(db: DatabaseManager, order_repository: OrderRepository) -> None:
    order_repository.create_order(_order())

    assert_referential_integrity(db)


@allure.feature("Database")
@pytest.mark.negative
def test_order_reference_is_unique(order_repository: OrderRepository) -> None:
    order = _order()
    order_repository.create_order(order)

    with pytest.raises(DatabaseError, match="unique|duplicate"):
        order_repository.create_order(order)


@allure.feature("Database")
@pytest.mark.negative
def test_item_for_missing_order_violates_foreign_key(db: DatabaseManager) -> None:
    missing_order_id = -1

    with pytest.raises(DatabaseError, match="foreign key"):
        db.execute(
            OrderSQL.INSERT_ORDER_ITEM,
            {"order_id": missing_order_id, "product_name": "x", "unit_price": 1, "quantity": 1},
        )


@allure.feature("Database")
@pytest.mark.negative
def test_failed_transaction_is_rolled_back(
    db: DatabaseManager, order_repository: OrderRepository
) -> None:
    order = _order()
    order_id = order_repository.create_order(order)

    def cancel_and_add_invalid_item() -> None:
        with db.transaction() as conn:
            conn.execute(
                text("UPDATE orders SET status = 'CANCELLED' WHERE id = :id"), {"id": order_id}
            )
            # Violates CHECK (quantity > 0) and aborts the whole transaction.
            conn.execute(
                text(OrderSQL.INSERT_ORDER_ITEM),
                {"order_id": order_id, "product_name": "x", "unit_price": 1, "quantity": 0},
            )

    with pytest.raises(DatabaseError, match="check constraint"):
        cancel_and_add_invalid_item()

    assert order_repository.get_order(order.reference)["status"] == "CREATED"
