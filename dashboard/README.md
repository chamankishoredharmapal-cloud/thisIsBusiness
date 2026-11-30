# yes pani-leedu: read-only Vyapar dashboard

A local, offline business dashboard built from the real Vyapar company file. **It has no way to change Vyapar.**

```
Vyapar company file (.vyp, SQLite)          C:\Users\<you>\AppData\Roaming\Vyaparapp\BusinessNames\<n>.vyp
   │  connector/source.py   read-only open (mode=ro + query_only) → SQLite online backup into MEMORY
   │                        (SQLite SHARED lock; if Vyapar is writing → SOURCE_LOCKED, never bypassed)
   ▼
in-memory copy  →  connector/normalize.py  validate + normalize (firm_id on every sale and sale line)
   ▼
dashboard\data\snapshots\snap_<time>.db  (own schema)  +  current.json (pointer)  +  sync_log.jsonl (every attempt)
   ▼
api/server.py   http://127.0.0.1:8765/api/...   GET only (+ POST /api/sync), snapshot opened mode=ro
   ▼
web/ (React + Vite, built to web/dist and served by the API)
```

## Start
- `StartDashboard.cmd`: builds the UI the first time, starts the API and opens http://127.0.0.1:8765/
- **Sync now**: the button at the top right of the dashboard, or `SyncNow.cmd` / `py -3 -m connector.sync`
- Tests: `py -3 -m unittest test.test_dashboard -v` (from this folder)
- UI development: `cd web && npx vite` (proxies /api to the running API)
- Fixture mode (never mixed with real data): `py -3 -m connector.sync --fixture test\fixtures\fixture_company.vyp.sqlite`
  then `py -3 -m api.server --fixture --port 8766`. The UI shows a purple **TEST FIXTURE DATA** banner.

## Where the data comes from (verified on Vyapar 37.1.0, company "rajulu", 2026-11-26)
| Dashboard field | Vyapar source |
|---|---|
| firm | `kb_firms.firm_id`, `firm_name` (1 = rajulu, 2 = ranilu) |
| customer | `kb_names` where `name_type = 1` (`name_type = 2` are expense categories: Petrol, Rent, … and are excluded) |
| item | `kb_items` (+ `kb_tax_code.tax_rate` via `item_tax_id`, + `kb_item_units`) |
| sale | `kb_transactions` where `txn_type = 1`; firm = `txn_firm_id` |
| invoice no. | `txn_invoice_prefix` + `txn_ref_number_char` |
| invoice / due date | `txn_date` / `txn_due_date` |
| total | `txn_cash_amount + txn_balance_amount` (checked against the sum of line items) |
| outstanding | `txn_current_balance` (balance after later payments) |
| received | total − outstanding (`received_at_sale` = `txn_cash_amount`) |
| tax | Σ `kb_lineitems.lineitem_tax_amount` + `txn_tax_amount` |
| sale lines | `kb_lineitems` (`quantity`, `priceperunit`, `total_amount`, `lineitem_tax_id`) |
| payment type | `txn_payment_type_id`, else `txn_payment_mapping` → `kb_paymentTypes` |

Other `txn_type` values are only counted in `sync_metadata.other_transactions_by_type`; they are not interpreted.

## Normalized schema (dashboard's own, schema_version 1)
- `firms(firm_id, name, state)`
- `customers(customer_id, name, has_gstin, state, created_at, is_active, vyapar_party_balance)`
- `items(item_id, name, hsn, unit, default_price, tax_rate, is_active)`
- `sales(sale_id, firm_id NOT NULL, invoice_no, invoice_date, due_date, customer_id, customer_name, subtotal, discount, tax, round_off, extra_charges, total, received, received_at_sale, outstanding, payment_type, created_at, line_count)`
- `sale_items(line_id, sale_id, firm_id NOT NULL, item_id, item_name, qty, rate, discount, tax_rate, tax_amount, amount, unit)`
- `sync_metadata(key, value)`: synced_at, source_kind (vyapar | fixture), source_path, source_fingerprint, Vyapar schema version, source_counts, other_transactions_by_type, warnings, copy_ms

A snapshot is rejected if any sale or line refers to an unknown firm, or if a line's firm differs from its sale's firm.

## Validation on every sync
- the required tables and columns must exist (otherwise **SCHEMA_MISMATCH**; Vyapar may have changed);
- every sale must belong to a known firm (**UNKNOWN_FIRM**);
- the file's size, mtime and SQLite `data_version` must be unchanged across the copy (**SOURCE_CHANGED_DURING_READ**);
- line totals must reconcile with invoice totals, outstanding must lie within 0..total, and the party balance is cross-checked. Mismatches become warnings shown in the UI.

Errors: SOURCE_NOT_FOUND, SOURCE_NOT_SQLITE, SOURCE_LOCKED, SOURCE_OPEN_FAILED, SOURCE_READ_FAILED, SCHEMA_MISMATCH, UNKNOWN_FIRM, NO_FIRMS. A failed sync never replaces the snapshot; the UI shows "last sync failed" together with the age of the data it is showing.

## API (all read-only)
`GET /api/overview?firm=&days=` · `/api/sales?firm=&from=&to=&customer=&q=` · `/api/sales/:id` · `/api/customers?firm=` ·
`/api/customers/:id?firm=` · `/api/items?firm=` · `/api/items/:id?firm=` · `/api/outstanding?firm=` · `/api/firms` ·
`/api/sync/status` · `POST /api/sync`. `firm` is a firm id or `all`. All other methods return 405.

## UI routes
`/` Overview · `/sales` · `/customers` · `/customers/:id` · `/items` · `/items/:id` · `/outstanding` · `/firms`; firm filter `?firm=<id>`.
Components: `src/App.jsx` (shell, firm picker, sync bar, banners), `src/components/ui.jsx` (Card, Kpi, Table, …),
`src/pages/*.jsx`.
