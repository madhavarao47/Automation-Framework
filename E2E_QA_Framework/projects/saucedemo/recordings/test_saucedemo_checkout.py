"""Recorded test: saucedemo_checkout (21 actions).

Generated from recordings/saucedemo_checkout.json. Regenerate instead of editing.
"""

import os

from playwright.sync_api import Page, expect


def test_saucedemo_checkout(page: Page) -> None:
    # Step 1: Open https://www.saucedemo.com/
    page.goto("https://www.saucedemo.com/")
    # Step 2: Fill "Username"
    page.get_by_test_id("username").fill("standard_user")
    # alternative locator: page.get_by_role("textbox", name="Username", exact=True)
    # Step 3: Fill "Password"
    page.get_by_test_id("password").fill(os.environ["UI_PASSWORD"])
    # alternative locator: page.get_by_placeholder("Password", exact=True)
    # Step 4: Click "Login"
    page.get_by_test_id("login-button").click()
    # alternative locator: page.get_by_role("button", name="Login", exact=True)
    # Step 5: Wait for URL https://www.saucedemo.com/inventory.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/inventory.html")
    # Step 6: Assert "Products" has text
    expect(page.get_by_test_id("title")).to_have_text("Products")
    # alternative locator: page.get_by_text("Products", exact=True)
    # Step 7: Click "Add to cart"
    page.get_by_test_id("add-to-cart-sauce-labs-backpack").click()
    # alternative locator: page.get_by_role("button", name="Add to cart", exact=True)
    # Step 8: Assert "1" has text
    expect(page.get_by_test_id("shopping-cart-badge")).to_have_text("1")
    # alternative locator: page.get_by_text("1", exact=True)
    # Step 9: Click "Cart, 1 items"
    page.get_by_test_id("shopping-cart-link").click()
    # alternative locator: page.get_by_role("button", name="Cart, 1 items", exact=True)
    # Step 10: Wait for URL https://www.saucedemo.com/cart.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/cart.html")
    # Step 11: Assert "Sauce Labs Backpack" is visible
    expect(page.get_by_test_id("inventory-item-name")).to_be_visible()
    # alternative locator: page.get_by_text("Sauce Labs Backpack", exact=True)
    # Step 12: Click "Checkout"
    page.get_by_test_id("checkout").click()
    # alternative locator: page.get_by_role("button", name="Checkout", exact=True)
    # Step 13: Wait for URL https://www.saucedemo.com/checkout-step-one.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/checkout-step-one.html")
    # Step 14: Fill "First Name"
    page.get_by_test_id("firstName").fill("Ada")
    # alternative locator: page.get_by_role("textbox", name="First Name", exact=True)
    # Step 15: Fill "Last Name"
    page.get_by_test_id("lastName").fill("Lovelace")
    # alternative locator: page.get_by_role("textbox", name="Last Name", exact=True)
    # Step 16: Fill "Zip/Postal Code"
    page.get_by_test_id("postalCode").fill("10115")
    # alternative locator: page.get_by_role("textbox", name="Zip/Postal Code", exact=True)
    # Step 17: Click "Continue"
    page.get_by_test_id("continue").click()
    # alternative locator: page.get_by_role("button", name="Continue", exact=True)
    # Step 18: Wait for URL https://www.saucedemo.com/checkout-step-two.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/checkout-step-two.html")
    # Step 19: Click "Finish"
    page.get_by_test_id("finish").click()
    # alternative locator: page.get_by_role("button", name="Finish", exact=True)
    # Step 20: Wait for URL https://www.saucedemo.com/checkout-complete.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/checkout-complete.html")
    # Step 21: Assert "Thank you for your order!" has text
    expect(page.get_by_test_id("complete-header")).to_have_text("Thank you for your order!")
    # alternative locator: page.get_by_role("heading", name="Thank you for your order!", exact=True)
