"""Recorded test: saucedemo_heal_demo (21 actions).

Generated from recordings/saucedemo_heal_demo.json. Regenerate instead of editing.
"""

import os

from playwright.sync_api import Page, expect

from qa_framework.ui.healing import healed

# Self-healing targets: candidates are tried in order, then fuzzy matching.
USERNAME = {
    "name": "Username",
    "candidates": [
        {"strategy": "role", "value": "textbox", "name": "Username"},
        {"strategy": "testid", "value": "user-name-OLD"},
        {"strategy": "placeholder", "value": "Username"},
        {"strategy": "css", "value": "#user-name"},
        {"strategy": "css", "value": 'input[name="user-name"]'},
    ],
    "fingerprint": {
        "aria": "Username",
        "classes": ["input_error", "form_input"],
        "href": "",
        "id": "user-name",
        "label": "",
        "name": "user-name",
        "placeholder": "Username",
        "role": "textbox",
        "tag": "input",
        "testid": "username",
        "text": "",
        "type": "text",
    },
}
PASSWORD = {
    "name": "Password",
    "candidates": [
        {"strategy": "testid", "value": "password"},
        {"strategy": "placeholder", "value": "Password"},
        {"strategy": "css", "value": "#password"},
        {"strategy": "css", "value": 'input[name="password"]'},
    ],
    "fingerprint": {
        "aria": "Password",
        "classes": ["input_error", "form_input"],
        "href": "",
        "id": "password",
        "label": "",
        "name": "password",
        "placeholder": "Password",
        "role": "",
        "tag": "input",
        "testid": "password",
        "text": "",
        "type": "password",
    },
}
BTN_LOGIN_OLD = {
    "name": "Login",
    "candidates": [
        {"strategy": "testid", "value": "btn-login-OLD"},
        {"strategy": "role", "value": "button", "name": "Login"},
        {"strategy": "css", "value": "#login-button"},
        {"strategy": "css", "value": 'input[name="login-button"]'},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["submit-button", "btn_action"],
        "href": "",
        "id": "login-button",
        "label": "",
        "name": "login-button",
        "placeholder": "",
        "role": "button",
        "tag": "input",
        "testid": "login-button",
        "text": "Login",
        "type": "submit",
    },
}
TITLE = {
    "name": "Products",
    "candidates": [
        {"strategy": "testid", "value": "title"},
        {"strategy": "text", "value": "Products"},
        {"strategy": "css", "value": "#header_container > div:nth-of-type(2) > span"},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["title"],
        "href": "",
        "id": "",
        "label": "",
        "name": "",
        "placeholder": "",
        "role": "",
        "tag": "span",
        "testid": "title",
        "text": "Products",
        "type": "",
    },
}
ADD_TO_CART_SAUCE_LABS_BACKPACK = {
    "name": "Add to cart",
    "candidates": [
        {"strategy": "testid", "value": "add-to-cart-sauce-labs-backpack"},
        {"strategy": "role", "value": "button", "name": "Add to cart"},
        {"strategy": "text", "value": "Add to cart"},
        {"strategy": "css", "value": "#add-to-cart-sauce-labs-backpack"},
        {"strategy": "css", "value": 'button[name="add-to-cart-sauce-labs-backpack"]'},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["btn", "btn_primary", "btn_small", "btn_inventory"],
        "href": "",
        "id": "add-to-cart-sauce-labs-backpack",
        "label": "",
        "name": "add-to-cart-sauce-labs-backpack",
        "placeholder": "",
        "role": "button",
        "tag": "button",
        "testid": "add-to-cart-sauce-labs-backpack",
        "text": "Add to cart",
        "type": "",
    },
}
SHOPPING_CART_BADGE = {
    "name": "1",
    "candidates": [
        {"strategy": "testid", "value": "shopping-cart-badge"},
        {"strategy": "text", "value": "1"},
        {"strategy": "css", "value": "#shopping_cart_container > a > span"},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["shopping_cart_badge"],
        "href": "",
        "id": "",
        "label": "",
        "name": "",
        "placeholder": "",
        "role": "",
        "tag": "span",
        "testid": "shopping-cart-badge",
        "text": "1",
        "type": "",
    },
}
SHOPPING_CART_LINK = {
    "name": "Cart, 1 items",
    "candidates": [
        {"strategy": "testid", "value": "shopping-cart-link"},
        {"strategy": "role", "value": "button", "name": "Cart, 1 items"},
        {"strategy": "text", "value": "1"},
        {"strategy": "css", "value": "#shopping_cart_container > a"},
    ],
    "fingerprint": {
        "aria": "Cart, 1 items",
        "classes": ["shopping_cart_link"],
        "href": "",
        "id": "",
        "label": "",
        "name": "",
        "placeholder": "",
        "role": "button",
        "tag": "a",
        "testid": "shopping-cart-link",
        "text": "1",
        "type": "",
    },
}
INVENTORY_ITEM_NAME = {
    "name": "Sauce Labs Backpack",
    "candidates": [
        {"strategy": "testid", "value": "inventory-item-name"},
        {"strategy": "text", "value": "Sauce Labs Backpack"},
        {"strategy": "css", "value": "#item_4_title_link > div"},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["inventory_item_name"],
        "href": "",
        "id": "",
        "label": "",
        "name": "",
        "placeholder": "",
        "role": "",
        "tag": "div",
        "testid": "inventory-item-name",
        "text": "Sauce Labs Backpack",
        "type": "",
    },
}
CHECKOUT_OLD = {
    "name": "Checkout",
    "candidates": [
        {"strategy": "testid", "value": "checkout-OLD"},
        {"strategy": "role", "value": "button", "name": "Checkout"},
        {"strategy": "text", "value": "Checkout"},
        {"strategy": "css", "value": "#checkout"},
        {"strategy": "css", "value": 'button[name="checkout"]'},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["btn", "btn_action", "btn_medium", "checkout_button"],
        "href": "",
        "id": "checkout",
        "label": "",
        "name": "checkout",
        "placeholder": "",
        "role": "button",
        "tag": "button",
        "testid": "checkout",
        "text": "Checkout",
        "type": "",
    },
}
FIRST_NAME = {
    "name": "First Name",
    "candidates": [
        {"strategy": "testid", "value": "firstName"},
        {"strategy": "role", "value": "textbox", "name": "First Name"},
        {"strategy": "placeholder", "value": "First Name"},
        {"strategy": "css", "value": "#first-name"},
        {"strategy": "css", "value": 'input[name="firstName"]'},
    ],
    "fingerprint": {
        "aria": "First Name",
        "classes": ["input_error", "form_input"],
        "href": "",
        "id": "first-name",
        "label": "",
        "name": "firstName",
        "placeholder": "First Name",
        "role": "textbox",
        "tag": "input",
        "testid": "firstName",
        "text": "",
        "type": "text",
    },
}
LAST_NAME = {
    "name": "Last Name",
    "candidates": [
        {"strategy": "testid", "value": "lastName"},
        {"strategy": "role", "value": "textbox", "name": "Last Name"},
        {"strategy": "placeholder", "value": "Last Name"},
        {"strategy": "css", "value": "#last-name"},
        {"strategy": "css", "value": 'input[name="lastName"]'},
    ],
    "fingerprint": {
        "aria": "Last Name",
        "classes": ["input_error", "form_input"],
        "href": "",
        "id": "last-name",
        "label": "",
        "name": "lastName",
        "placeholder": "Last Name",
        "role": "textbox",
        "tag": "input",
        "testid": "lastName",
        "text": "",
        "type": "text",
    },
}
POSTAL_CODE = {
    "name": "Zip/Postal Code",
    "candidates": [
        {"strategy": "testid", "value": "postalCode"},
        {"strategy": "role", "value": "textbox", "name": "Zip/Postal Code"},
        {"strategy": "placeholder", "value": "Zip/Postal Code"},
        {"strategy": "css", "value": "#postal-code"},
        {"strategy": "css", "value": 'input[name="postalCode"]'},
    ],
    "fingerprint": {
        "aria": "Zip/Postal Code",
        "classes": ["input_error", "form_input"],
        "href": "",
        "id": "postal-code",
        "label": "",
        "name": "postalCode",
        "placeholder": "Zip/Postal Code",
        "role": "textbox",
        "tag": "input",
        "testid": "postalCode",
        "text": "",
        "type": "text",
    },
}
CONTINUE = {
    "name": "Continue",
    "candidates": [
        {"strategy": "testid", "value": "continue"},
        {"strategy": "role", "value": "button", "name": "Continue"},
        {"strategy": "css", "value": "#continue"},
        {"strategy": "css", "value": 'input[name="continue"]'},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["submit-button", "btn", "btn_primary", "cart_button", "btn_action"],
        "href": "",
        "id": "continue",
        "label": "",
        "name": "continue",
        "placeholder": "",
        "role": "button",
        "tag": "input",
        "testid": "continue",
        "text": "Continue",
        "type": "submit",
    },
}
FINISH = {
    "name": "Finish",
    "candidates": [
        {"strategy": "testid", "value": "finish"},
        {"strategy": "role", "value": "button", "name": "Finish"},
        {"strategy": "text", "value": "Finish"},
        {"strategy": "css", "value": "#finish"},
        {"strategy": "css", "value": 'button[name="finish"]'},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["btn", "btn_action", "btn_medium", "cart_button"],
        "href": "",
        "id": "finish",
        "label": "",
        "name": "finish",
        "placeholder": "",
        "role": "button",
        "tag": "button",
        "testid": "finish",
        "text": "Finish",
        "type": "",
    },
}
COMPLETE_HEADER = {
    "name": "Thank you for your order!",
    "candidates": [
        {"strategy": "testid", "value": "complete-header"},
        {"strategy": "role", "value": "heading", "name": "Thank you for your order!"},
        {"strategy": "text", "value": "Thank you for your order!"},
        {"strategy": "css", "value": "#checkout_complete_container > h2"},
    ],
    "fingerprint": {
        "aria": "",
        "classes": ["complete-header"],
        "href": "",
        "id": "",
        "label": "",
        "name": "",
        "placeholder": "",
        "role": "heading",
        "tag": "h2",
        "testid": "complete-header",
        "text": "Thank you for your order!",
        "type": "",
    },
}


def test_saucedemo_heal_demo(page: Page) -> None:
    # Step 1: Open https://www.saucedemo.com/
    page.goto("https://www.saucedemo.com/")
    # Step 2: Fill "Username"
    healed(page, USERNAME).fill("standard_user")
    # Step 3: Fill "Password"
    healed(page, PASSWORD).fill(os.environ["UI_PASSWORD"])
    # Step 4: Click "Login"
    healed(page, BTN_LOGIN_OLD).click()
    # Step 5: Wait for URL https://www.saucedemo.com/inventory.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/inventory.html")
    # Step 6: Assert "Products" has text
    expect(healed(page, TITLE, assertion=True)).to_have_text("Products")
    # Step 7: Click "Add to cart"
    healed(page, ADD_TO_CART_SAUCE_LABS_BACKPACK).click()
    # Step 8: Assert "1" has text
    expect(healed(page, SHOPPING_CART_BADGE, assertion=True)).to_have_text("1")
    # Step 9: Click "Cart, 1 items"
    healed(page, SHOPPING_CART_LINK).click()
    # Step 10: Wait for URL https://www.saucedemo.com/cart.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/cart.html")
    # Step 11: Assert "Sauce Labs Backpack" is visible
    expect(healed(page, INVENTORY_ITEM_NAME, assertion=True)).to_be_visible()
    # Step 12: Click "Checkout"
    healed(page, CHECKOUT_OLD).click()
    # Step 13: Wait for URL https://www.saucedemo.com/checkout-step-one.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/checkout-step-one.html")
    # Step 14: Fill "First Name"
    healed(page, FIRST_NAME).fill("Ada")
    # Step 15: Fill "Last Name"
    healed(page, LAST_NAME).fill("Lovelace")
    # Step 16: Fill "Zip/Postal Code"
    healed(page, POSTAL_CODE).fill("10115")
    # Step 17: Click "Continue"
    healed(page, CONTINUE).click()
    # Step 18: Wait for URL https://www.saucedemo.com/checkout-step-two.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/checkout-step-two.html")
    # Step 19: Click "Finish"
    healed(page, FINISH).click()
    # Step 20: Wait for URL https://www.saucedemo.com/checkout-complete.html
    # (disabled) page.wait_for_url("https://www.saucedemo.com/checkout-complete.html")
    # Step 21: Assert "Thank you for your order!" has text
    expect(healed(page, COMPLETE_HEADER, assertion=True)).to_have_text("Thank you for your order!")
