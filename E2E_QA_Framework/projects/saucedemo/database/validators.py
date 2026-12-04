"""Record, data-integrity and referential-integrity validations for the order ledger."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import allure

from database.queries import NewOrder, OrderRepository, OrderSQL, to_money
from qa_framework.core.database_manager import DatabaseManager


def assert_order_matches(record: Mapping[str, Any] | None, expected: NewOrder) -> None:
    """The persisted order header must equal what the workflow produced."""
    assert record is not None, f"Order '{expected.reference}' not found in database"
    actual = {
        "status": record["status"],
        "source": record["source"],
        "username": record["username"],
        "item_total": to_money(record["item_total"]),
        "tax": to_money(record["tax"]),
        "total": to_money(record["total"]),
    }
    wanted = {
        "status": expected.status,
        "source": expected.source,
        "username": expected.customer.username,
        "item_total": expected.item_total,
        "tax": expected.tax,
        "total": expected.total,
    }
    mismatches = {k: (wanted[k], actual[k]) for k in wanted if wanted[k] != actual[k]}
    assert not mismatches, f"Order record mismatches (expected, actual): {mismatches}"


def assert_order_items_match(
    repository: OrderRepository, order_id: int, expected: NewOrder
) -> None:
    actual = [
        (row["product_name"], to_money(row["unit_price"]), int(row["quantity"]))
        for row in repository.get_items(order_id)
    ]
    wanted = [(i.product_name, i.unit_price, i.quantity) for i in expected.items]
    assert actual == wanted, f"Order items differ.\nExpected: {wanted}\nActual:   {actual}"


def assert_order_totals_consistent(repository: OrderRepository, reference: str) -> None:
    """item_total == sum(line totals) and total == item_total + tax."""
    with allure.step(f"Validate totals integrity for {reference}"):
        row = repository.get_totals(reference)
        assert row is not None, f"Order '{reference}' not found"
        items_sum = to_money(row["items_sum"])
        item_total, tax, total = (to_money(row[k]) for k in ("item_total", "tax", "total"))
        assert row["item_count"] > 0, f"Order '{reference}' has no items"
        assert item_total == items_sum, f"item_total {item_total} != sum of items {items_sum}"
        assert total == item_total + tax, f"total {total} != item_total {item_total} + tax {tax}"


def assert_referential_integrity(db: DatabaseManager) -> None:
    with allure.step("Validate referential integrity"):
        orphan_items = int(db.scalar(OrderSQL.COUNT_ORPHAN_ORDER_ITEMS))
        orphan_orders = int(db.scalar(OrderSQL.COUNT_ORDERS_WITHOUT_CUSTOMER))
        assert orphan_items == 0, f"{orphan_items} order_items reference missing orders"
        assert orphan_orders == 0, f"{orphan_orders} orders reference missing customers"
