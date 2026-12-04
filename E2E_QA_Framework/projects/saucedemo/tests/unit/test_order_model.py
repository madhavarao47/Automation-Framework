"""Unit tests for the order ledger model (no database needed)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from database.queries import Customer, NewOrder, OrderItem, _ensure_test_reference
from qa_framework.core.exceptions import DatabaseError


def test_new_order_derives_totals_from_items() -> None:
    order = NewOrder.build(
        reference="QA-1",
        customer=Customer("u", "f", "l", "1"),
        items=[
            OrderItem.from_dict({"product_name": "A", "unit_price": 29.99}),
            OrderItem.from_dict({"product_name": "B", "unit_price": 7.99, "quantity": 2}),
        ],
        tax=3.68,
    )

    assert order.item_total == Decimal("45.97")
    assert order.total == Decimal("49.65")


def test_non_test_references_are_protected() -> None:
    _ensure_test_reference("QA-20260101-abc")
    with pytest.raises(DatabaseError, match="must start with"):
        _ensure_test_reference("ORD-123")
