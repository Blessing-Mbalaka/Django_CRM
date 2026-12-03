# Inventory labels and confirmed stock actions

Inventory → Products now provides **QR label** and **Sale / stock out** for each active stock item. **Scan / enter code** also accepts the printed `SME-0000-0001` format, existing SKUs, QR URLs and scan UUIDs. QR labels require a signed-in inventory user to view or print. A label opens a product; it never performs a stock operation automatically.

The short code is a stable item identifier, not a password. Both identifiers are resolved inside the signed-in user's company. Archived items cannot be scanned. Labels contain the item name, SKU and readable fallback code; they contain no customer or pricing data.

## Actions

| Action | Required Manage access | Records |
| --- | --- | --- |
| Sale | Inventory + Sales | Confirmed and fulfilled sales order; stock issue; existing COGS posting |
| Issue invoice with sale | Inventory + Sales + Invoicing | Existing invoice service and AR/revenue/VAT posting; no automatic payment |
| Internal use / damage | Inventory | Reason, stock adjustment out; expense/inventory journal when accounts are configured |
| Transfer | Inventory | Matched source issue and destination receipt at the source cost; no expense or revenue |

Customer choices respect existing CRM visibility. Quantities, active locations, customer ownership and permissions are validated on the server. Invoice issuance does not send an email or record a payment. If accounts are absent, the receipt reports that no accounting journal was posted. Incomplete account configuration rejects and rolls back the whole action.

Each confirmation carries a per-user UUID and input digest. A retry returns the existing receipt. Reusing the same confirmation for different input is rejected. Stock, fulfilment, invoice and journal writes share one database transaction. Company/product locks serialize confirmations on PostgreSQL and coordinate with existing stock locks. SQLite lock conflicts return a retryable response. No LLM or background task is involved in committing stock changes.

## Wi-Fi phone test

For a separate stocked test company, run `.demo-venv\Scripts\python.exe manage.py seed_inventory_demo` after migrations. It creates **Companion Retail Demo**, three test accounts, two locations, two customers, three stock items and opening accounting entries. It does not reset stock or overwrite passwords when rerun. These synthetic accounts are development-only and their emails are deliberately marked verified by the seed.

| Login email | Username | Access |
| --- | --- | --- |
| owner@inventory-demo.example.test | inventory-demo-owner | Company owner |
| operator@inventory-demo.example.test | inventory-demo-operator | Inventory, Sales and Invoicing Manage |
| viewer@inventory-demo.example.test | inventory-demo-viewer | Inventory view only |

Initial password for these demo accounts: `Inventory-Wifi-482!`.

| SKU | Item | Shop floor | Storeroom | Price before 15% VAT |
| --- | --- | ---: | ---: | ---: |
| DEMO-BAG | Everyday canvas bag | 20 | 10 | R120 |
| DEMO-NOTE | A5 business notebook | 30 | 20 | R45 |
| DEMO-COFFEE | Coffee beans 250g | 12 | 8 | R90 |

1. Find the Wi-Fi IPv4 address with `ipconfig`. Keep the PC and phone on the same Wi-Fi.
2. From the repository run `.demo-venv\Scripts\python.exe scripts\run_lan_demo.py --address 192.168.7.108` (replace the address if it changes).
3. Open `http://192.168.7.108:8000/inventory/` on the PC. Sign in, open Products, and choose **QR label**.
4. Scan the displayed QR using the phone's normal camera. Sign in with an account in the item's company. Check the quantity, customer and location, then explicitly confirm.
5. For a failed camera scan, open `/inventory/scan/` on the phone and enter the code beneath the QR. It reaches the same confirmation screen.

The helper uses the existing local database and accounts. Confirmations change its stock, so use a designated test item. It overrides the QR origin for that process, leaving `.env` unchanged. If the phone cannot connect, check that Windows Firewall allows Python on the **Private** network; the helper does not alter firewall rules. Stop the server with Ctrl+C.

For the first sale, use the operator login, `DEMO-BAG`, Shop floor, quantity 1 and Walk-in customer. Select Issue an invoice if desired. The expected total is R138 with 15% VAT; Shop floor decreases from 20 to 19, Storeroom stays 10, and no customer payment is recorded. Reopening the receipt or refreshing it does not create another sale. Test a transfer of one notebook from Shop floor to Storeroom: expected quantities are 29 and 21, with no change in total quantity/value. The viewer login can open the label/item but cannot confirm a stock action.

Before production labels are printed, set `PUBLIC_APP_URL` to the final HTTPS domain. Labels printed for the temporary Wi-Fi address will continue to point to that address. Production deployment uses its existing secure cookie and proxy settings; the Wi-Fi helper is only for local development.
