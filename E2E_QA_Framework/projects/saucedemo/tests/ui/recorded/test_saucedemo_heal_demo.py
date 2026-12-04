"""Page-object test generated from recording saucedemo_heal_demo."""

import os

from playwright.sync_api import Page, expect

from pages.generated.saucedemo_heal_demo.cart_page import CartPage
from pages.generated.saucedemo_heal_demo.checkout_complete_page import CheckoutCompletePage
from pages.generated.saucedemo_heal_demo.checkout_step_one_page import CheckoutStepOnePage
from pages.generated.saucedemo_heal_demo.checkout_step_two_page import CheckoutStepTwoPage
from pages.generated.saucedemo_heal_demo.inventory_page import InventoryPage
from pages.generated.saucedemo_heal_demo.login_page import LoginPage
from qa_framework.ui.healing import healed
from qa_framework.utilities.data_reader import read_json

DATA = read_json("recorded/saucedemo_heal_demo.json")


def test_saucedemo_heal_demo(page: Page) -> None:
    login_page = LoginPage(page)
    inventory_page = InventoryPage(page)
    cart_page = CartPage(page)
    checkout_step_one_page = CheckoutStepOnePage(page)
    checkout_step_two_page = CheckoutStepTwoPage(page)
    checkout_complete_page = CheckoutCompletePage(page)

    # Step 1: Open https://www.saucedemo.com/
    page.goto(DATA["start_url"])
    # Step 2: Fill "Username"
    login_page.fill_username(DATA["username"])
    # Step 3: Fill "Password"
    login_page.fill_password(os.environ["UI_PASSWORD"])
    # Step 4: Click "Login"
    login_page.click_btn_login_old()
    # Step 5: Wait for URL https://www.saucedemo.com/inventory.html (disabled in recording)
    # Step 6: Assert "Products" has text
    expect(healed(page, inventory_page.TITLE_ELEMENT, assertion=True)).to_have_text(
        DATA["expected_title_element"]
    )
    # Step 7: Click "Add to cart"
    inventory_page.click_add_to_cart_sauce_labs_backpack()
    # Step 8: Assert "1" has text
    expect(healed(page, inventory_page.SHOPPING_CART_BADGE_ELEMENT, assertion=True)).to_have_text(
        DATA["expected_shopping_cart_badge_element"]
    )
    # Step 9: Click "Cart, 1 items"
    inventory_page.click_shopping_cart_link()
    # Step 10: Wait for URL https://www.saucedemo.com/cart.html (disabled in recording)
    # Step 11: Assert "Sauce Labs Backpack" is visible
    expect(healed(page, cart_page.INVENTORY_ITEM_NAME_ELEMENT, assertion=True)).to_be_visible()
    # Step 12: Click "Checkout"
    cart_page.click_checkout_old()
    # Step 13: Wait for URL https://www.saucedemo.com/checkout-step-one.html (disabled in recor…
    # Step 14: Fill "First Name"
    checkout_step_one_page.fill_first_name(DATA["first_name"])
    # Step 15: Fill "Last Name"
    checkout_step_one_page.fill_last_name(DATA["last_name"])
    # Step 16: Fill "Zip/Postal Code"
    checkout_step_one_page.fill_postal_code(DATA["postal_code"])
    # Step 17: Click "Continue"
    checkout_step_one_page.click_continue()
    # Step 18: Wait for URL https://www.saucedemo.com/checkout-step-two.html (disabled in recor…
    # Step 19: Click "Finish"
    checkout_step_two_page.click_finish()
    # Step 20: Wait for URL https://www.saucedemo.com/checkout-complete.html (disabled in recor…
    # Step 21: Assert "Thank you for your order!" has text
    expect(
        healed(page, checkout_complete_page.COMPLETE_HEADER_HEADING, assertion=True)
    ).to_have_text(DATA["expected_complete_header_heading"])
