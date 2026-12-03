"""Browser smoke test for supplier creation and purchase-order entry."""

import os
import time

from playwright.sync_api import sync_playwright


BASE_URL = os.environ.get("CRM_TEST_BASE_URL", "http://127.0.0.1:8023")


def run():
    supplier_name = f"Browser Demo Supplier {int(time.time())}"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page_errors, server_errors = [], []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "response",
            lambda response: server_errors.append(f"{response.status} {response.url}")
            if response.status >= 500
            else None,
        )
        page.goto(f"{BASE_URL}/accounts/login/", wait_until="networkidle")
        page.locator('[data-demo-username="ndlamini"]').click()
        page.get_by_role("button", name="Sign In").click()
        page.wait_for_url(f"{BASE_URL}/academy/")
        page.goto(f"{BASE_URL}/purchasing/", wait_until="networkidle")
        page.wait_for_selector("#purchaseRows")

        page.once("dialog", lambda dialog: dialog.accept(supplier_name))
        page.locator("#newSupplierButton").click()
        page.wait_for_function(
            "name => [...document.querySelectorAll('#purchaseSupplier option')].some(option => option.textContent === name)",
            arg=supplier_name,
        )
        assert "Supplier created" in page.locator("#moduleFeedback").inner_text()

        # The app intentionally warns when its CDN-hosted Bootstrap bundle is
        # unavailable. Keep this local smoke test deterministic while still
        # exercising the real form handlers and APIs.
        page.evaluate(
            """() => {
              const modal = document.querySelector('#purchaseModal');
              modal.classList.add('show');
              modal.style.display = 'block';
              window.bootstrap ||= {Modal: {getOrCreateInstance: () => ({hide: () => {
                modal.classList.remove('show'); modal.style.display = 'none';
              }})}};
            }"""
        )
        page.locator("#purchaseSupplier").select_option(label=supplier_name)
        page.locator("#purchaseLocation").select_option(index=1)
        page.locator("#purchaseProduct").select_option(index=1)
        page.locator("#purchaseQuantity").fill("2")
        page.locator("#purchaseUnitCost").fill("125.00")
        page.locator("#purchaseNotes").fill("Browser supplier-flow smoke test")
        page.locator("#savePurchaseButton").click()
        page.wait_for_function(
            "name => document.querySelector('#purchaseRows')?.textContent.includes(name)",
            arg=supplier_name,
        )
        assert "saved as draft" in page.locator("#moduleFeedback").inner_text()
        assert not page_errors, page_errors
        assert not server_errors, server_errors
        browser.close()
    print("PASS supplier flow: supplier creation and linked draft purchase order")


if __name__ == "__main__":
    run()
