# Verification and operations
- Run tests with `DEBUG=true DJANGO_SETTINGS_MODULE=milizan_system.test_settings python manage.py test accounts inventory production sales budget billing --noinput`.
- `milizan_system.test_settings` disables migrations for local regression tests only; it is not a production setting.
- Local development commands (`runserver`, `check`, `migrate`, `showmigrations`) enable debug mode only when `.env` is absent. A deployed `.env` controls production mode.
- Production requires DEBUG=false, a distinct SECRET_KEY of at least 50 characters, and ALLOWED_HOSTS. HTTPS/security cookie enforcement requires serving Django directly over TLS; when behind a proxy, set TRUST_PROXY_HTTPS=1 only if the proxy removes client-supplied forwarded headers and overwrites X-Forwarded-Proto.
- Production runs `migrate` once before switching traffic, then collects static files. Do not run multiple app instances against SQLite without a single database worker/migration strategy.
- Inventory uses Product balances as the stock authority; Stock rows are synchronized. StockMovement sale_item/batch allocations reconcile deliveries and cancellations. Existing records without a movement ledger cannot be reversed automatically; review them first.
- RawMaterial usage deductions are posted when recorded. MaterialUsage quantities/cost are immutable; records made before migration use the material's current price and must be reviewed if historical prices differ.
- Payment posts amount, invoice status, and receipt together. Production batches and completed stock cannot be silently adjusted through status edits; use inventory adjustments.
- Email messages queue after transactions commit. Verify provider configuration in an isolated environment; tests disable sending.
- Historical invoice tax totals and expense/tax estimates are not reconciled against an accounting ledger by this application.
- `python manage.py reconcile_stock` prints a read-only discrepancy report (stock rows vs product balances, reservations vs confirmed sales, delivered items missing movements, unpriced material usage, low materials). It never modifies data; review its output before any manual repair.
- CRUD endpoints: product/material get+update+adjust under `/production/ajax/`, pending-sale edit under `/sales/ajax/sale/<id>/update/`, budget/category get+update+delete under `/budget/` and `/budget/ajax/`.

## Company profile / printed documents
- `billing.models.CompanyProfile` is a singleton-ish row (use `CompanyProfile.get()`) holding company name, address, phone, email, TIN, VAT number and tax rates.
- Available in every template as `{{ company }}` via `accounts.context_processors.company_info` — use it instead of hardcoding company details in print/email templates.
- TIN/VAT/rates are editable from the Tax Settings modal on the tax reports page (POSTs to `billing:tax_settings_update`).

## List pages
- Server-rendered tables tagged `datatable-auto` get pagination/search/sorting automatically via `static/js/datatables-auto.js` (loaded in `base.html`). Do not hand-roll pagination for those lists.
- Sale/customer creation URLs (`sales:sale_create`, `sales:customer_create`) redirect to the list pages with `?new=1`, which auto-opens the creation modal. Payments are recorded per-invoice, so `billing:payment_create` redirects to the invoice list.
