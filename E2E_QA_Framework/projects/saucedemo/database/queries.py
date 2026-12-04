"""Parameterised SQL and a repository for the QA order ledger (see database/schema.sql)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import allure
from sqlalchemy import text

from qa_framework.core.database_manager import DatabaseManager
from qa_framework.core.exceptions import DatabaseError
from qa_framework.core.logger import get_logger

logger = get_logger(__name__)

# Only rows whose reference carries this prefix may ever be deleted by the framework.
TEST_REFERENCE_PREFIX = "QA-"
ORDER_STATUSES = ("CREATED", "COMPLETED", "CANCELLED")
_CENT = Decimal("0.01")


class OrderSQL:
    UPSERT_CUSTOMER = """
        INSERT INTO customers (username, first_name, last_name, postal_code)
        VALUES (:username, :first_name, :last_name, :postal_code)
        ON CONFLICT (username) DO UPDATE
            SET first_name = EXCLUDED.first_name,
                last_name = EXCLUDED.last_name,
                postal_code = EXCLUDED.postal_code
        RETURNING id
    """
    INSERT_ORDER = """
        INSERT INTO orders (order_reference, customer_id, status, source, item_total, tax, total)
        VALUES (:reference, :customer_id, :status, :source, :item_total, :tax, :total)
        RETURNING id
    """
    INSERT_ORDER_ITEM = """
        INSERT INTO order_items (order_id, product_name, unit_price, quantity)
        VALUES (:order_id, :product_name, :unit_price, :quantity)
    """
    SELECT_ORDER_BY_REFERENCE = """
        SELECT o.id, o.order_reference, o.status, o.source, o.item_total, o.tax, o.total,
               o.created_at, c.username, c.first_name, c.last_name, c.postal_code
        FROM orders o
        JOIN customers c ON c.id = o.customer_id
        WHERE o.order_reference = :reference
    """
    SELECT_ORDER_ITEMS = """
        SELECT product_name, unit_price, quantity
        FROM order_items
        WHERE order_id = :order_id
        ORDER BY id
    """
    UPDATE_ORDER_STATUS = """
        UPDATE orders SET status = :status WHERE order_reference = :reference
    """
    ORDER_TOTALS = """
        SELECT o.item_total, o.tax, o.total,
               COALESCE(SUM(oi.unit_price * oi.quantity), 0) AS items_sum,
               COUNT(oi.id) AS item_count
        FROM orders o
        LEFT JOIN order_items oi ON oi.order_id = o.id
        WHERE o.order_reference = :reference
        GROUP BY o.id
    """
    COUNT_ORPHAN_ORDER_ITEMS = """
        SELECT COUNT(*) FROM order_items oi
        LEFT JOIN orders o ON o.id = oi.order_id
        WHERE o.id IS NULL
    """
    COUNT_ORDERS_WITHOUT_CUSTOMER = """
        SELECT COUNT(*) FROM orders o
        LEFT JOIN customers c ON c.id = o.customer_id
        WHERE c.id IS NULL
    """
    DELETE_TEST_ORDER = """
        DELETE FROM orders WHERE order_reference = :reference AND order_reference LIKE :prefix
    """
    DELETE_UNUSED_CUSTOMER = """
        DELETE FROM customers c
        WHERE c.username = :username
          AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id)
    """


def to_money(value: float | Decimal | str) -> Decimal:
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Customer:
    username: str
    first_name: str
    last_name: str
    postal_code: str


@dataclass(frozen=True)
class OrderItem:
    product_name: str
    unit_price: Decimal
    quantity: int = 1

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> OrderItem:
        return cls(
            product_name=str(data["product_name"]),
            unit_price=to_money(data["unit_price"]),
            quantity=int(data.get("quantity", 1)),
        )


@dataclass(frozen=True)
class NewOrder:
    reference: str
    customer: Customer
    items: tuple[OrderItem, ...]
    item_total: Decimal
    tax: Decimal
    total: Decimal
    status: str = "CREATED"
    source: str = "UI"

    @classmethod
    def build(
        cls,
        reference: str,
        customer: Customer,
        items: Iterable[OrderItem],
        tax: float | Decimal,
        status: str = "CREATED",
        source: str = "UI",
    ) -> NewOrder:
        """Derive item_total and total from the line items so callers cannot get them wrong."""
        items = tuple(items)
        item_total = sum((i.unit_price * i.quantity for i in items), Decimal("0"))
        tax_amount = to_money(tax)
        return cls(
            reference=reference,
            customer=customer,
            items=items,
            item_total=to_money(item_total),
            tax=tax_amount,
            total=to_money(item_total + tax_amount),
            status=status,
            source=source,
        )


def _ensure_test_reference(reference: str) -> None:
    if not reference.startswith(TEST_REFERENCE_PREFIX):
        raise DatabaseError(
            f"Order reference '{reference}' must start with '{TEST_REFERENCE_PREFIX}' "
            "so it can be identified and cleaned up as test data."
        )


class OrderRepository:
    """Creates and reads ledger rows. Tracks what it created and removes only those rows."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db
        self._created_references: list[str] = []
        self._created_customers: set[str] = set()

    def create_order(self, order: NewOrder) -> int:
        _ensure_test_reference(order.reference)
        if order.status not in ORDER_STATUSES:
            raise ValueError(f"Invalid status '{order.status}'. Use {ORDER_STATUSES}")
        with allure.step(f"Persist order {order.reference}"), self._db.transaction() as conn:
            customer_id = conn.execute(
                text(OrderSQL.UPSERT_CUSTOMER),
                {
                    "username": order.customer.username,
                    "first_name": order.customer.first_name,
                    "last_name": order.customer.last_name,
                    "postal_code": order.customer.postal_code,
                },
            ).scalar_one()
            order_id = conn.execute(
                text(OrderSQL.INSERT_ORDER),
                {
                    "reference": order.reference,
                    "customer_id": customer_id,
                    "status": order.status,
                    "source": order.source,
                    "item_total": order.item_total,
                    "tax": order.tax,
                    "total": order.total,
                },
            ).scalar_one()
            if order.items:
                conn.execute(
                    text(OrderSQL.INSERT_ORDER_ITEM),
                    [
                        {
                            "order_id": order_id,
                            "product_name": item.product_name,
                            "unit_price": item.unit_price,
                            "quantity": item.quantity,
                        }
                        for item in order.items
                    ],
                )
        self._created_references.append(order.reference)
        self._created_customers.add(order.customer.username)
        logger.info("Created order %s (id=%s)", order.reference, order_id)
        return int(order_id)

    def get_order(self, reference: str) -> dict[str, Any] | None:
        return self._db.fetch_one(OrderSQL.SELECT_ORDER_BY_REFERENCE, {"reference": reference})

    def get_items(self, order_id: int) -> list[dict[str, Any]]:
        return self._db.fetch_all(OrderSQL.SELECT_ORDER_ITEMS, {"order_id": order_id})

    def get_totals(self, reference: str) -> dict[str, Any] | None:
        return self._db.fetch_one(OrderSQL.ORDER_TOTALS, {"reference": reference})

    def update_status(self, reference: str, status: str) -> int:
        if status not in ORDER_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Use {ORDER_STATUSES}")
        _ensure_test_reference(reference)
        return self._db.execute(
            OrderSQL.UPDATE_ORDER_STATUS, {"reference": reference, "status": status}
        )

    def cleanup(self) -> None:
        """Remove rows created by this repository instance (items cascade)."""
        for reference in self._created_references:
            self._db.execute(
                OrderSQL.DELETE_TEST_ORDER,
                {"reference": reference, "prefix": f"{TEST_REFERENCE_PREFIX}%"},
            )
        for username in self._created_customers:
            self._db.execute(OrderSQL.DELETE_UNUSED_CUSTOMER, {"username": username})
        self._created_references.clear()
        self._created_customers.clear()
