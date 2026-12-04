"""Single source of truth for API routes (relative to the configured API base URL)."""

from __future__ import annotations


class AuthEndpoints:
    LOGIN = "/auth/login"
    CURRENT_USER = "/auth/me"
    REFRESH = "/auth/refresh"


class ProductEndpoints:
    COLLECTION = "/products"
    SEARCH = "/products/search"
    ADD = "/products/add"

    @staticmethod
    def by_id(product_id: int) -> str:
        return f"/products/{product_id}"


class CartEndpoints:
    COLLECTION = "/carts"
    ADD = "/carts/add"

    @staticmethod
    def by_id(cart_id: int) -> str:
        return f"/carts/{cart_id}"

    @staticmethod
    def by_user(user_id: int) -> str:
        return f"/carts/user/{user_id}"
