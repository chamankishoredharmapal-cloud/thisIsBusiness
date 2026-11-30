# Vyapar 37.1.0 — Data, Storage and Export Reference

Audit date: 2026-11-24 · Scope: read-only. No database was opened. No credential values were read. Only file and folder **names and sizes**, a 16-byte format header of one non-company file, and the **key names** (not values) of two config files were inspected.

Legend: **VERIFIED** directly observed · **INFERRED** supported by evidence, not confirmed · **UNVERIFIED** not safely tested · **UNAVAILABLE** not present

---

## 1. Technology (verified, not assumed)

| Fact | Evidence | Status |
|---|---|---|
| Electron application, Electron **42.8.1 x64** | Menu **Versions**: "Application : 37.1.0", "E.Version : 42.8.1 x64". `resources/app-update.yml` update URL path contains `electron42`. `LICENSE.electron.txt`, `resources/app.asar` and window class `Electron_NotifyIconHostWindow` are present. | VERIFIED |
| UI is a web front end (React + Material-UI, plus Radix/Tailwind pieces) rendered by Chromium | UIA `FrameworkId=Chrome`, `RootWebArea`, class names `Mui…`, `react-autosuggest…`, `radix-…`, `tw-…` | VERIFIED (React itself is INFERRED from class names and libraries) |
| Main entry `app.bundle.js`, package name `Vyaparapp` v37.1.0 | `package.json` inside `app.asar` (metadata only) | VERIFIED |
| Runtime dependencies: `@vyapar/better-sqlite3@12.11.1`, `@electron/remote`, `googleapis@130`, `serialport@10.4`, `@thesusheer/electron-printer`, `node-notifier`, `sharp` | same `package.json` | VERIFIED |
| Local database engine: **SQLite** (Vyapar's own fork of better-sqlite3) | dependency above; `vy_common.vyp` starts with `SQLite format 3` | VERIFIED for `vy_common.vyp`. INFERRED for the company file. |
| Auto-update via electron-updater, generic provider `release.vyaparapp.in` | `app-update.yml` | VERIFIED |
| A second, headless Chromium (`%LOCALAPPDATA%\.chromium-browser-snapshots\chromium\win64-1753096\chrome.exe`, v160) runs as a child of Vyapar with `--enable-automation --headless` | process list | VERIFIED. Its purpose is INFERRED (PDF/print rendering or WhatsApp). |
| Error reporting: Sentry (`sentry/` folder, `@sentry/electron` bundle) | folder and bundle names | VERIFIED |

## 2. Where data lives (names only)

| Location | Contents (by name) | Notes |
|---|---|---|
| `%LOCALAPPDATA%\Programs\Vyaparapp\` | program files, `resources\app.asar` (292 MB), `app.asar.unpacked\node_modules\{@vyapar,@serialport,@thesusheer,node-notifier,sharp}`, `extraResources\bd\dist` (a separate pricing/licensing web bundle) | per-user install, no admin needed |
| `%LOCALAPPDATA%\Programs\Vyaparapp\resources\extraResources\.env` | **354-byte environment file shipped with the app** | **Not opened.** It may contain keys. |
| `%APPDATA%\Vyaparapp\BusinessNames\<number>.vyp` (598 KB) + one `.json` | **the company database**. The file name is a number (it looks like the registered phone number, INFERRED). | **Locked exclusively while Vyapar runs.** Even a read-only open failed: "being used by another process". |
| `%APPDATA%\Vyaparapp\vy_common\*.vyp` (40 KB) | shared SQLite database (`SQLite format 3`) | header verified only |
| `%APPDATA%\Vyaparapp\SmartConnect\smart_connect.vyp` | SmartConnect feature database | locked |
| `%APPDATA%\Vyaparapp\config.json` | key names: `credentials.keys.privateKey/publicKey/authSecret`, `credentials.fcm.*`, `credentials.gcm.*` (push-notification credentials) | **SENSITIVE. Values not read. Must never be read, copied or logged.** |
| `%APPDATA%\Vyaparapp\electron-store\vyapar-store*.json` | feature flags and UI state (`enable_master_search`, `can_export_json_for_gstr`, `whatsappMsgRandomDelay`, `MANAGE_COMPANIES_GROUPING`, …) | key names only |
| `%APPDATA%\Vyaparapp\syncToken\*.json` | sync token | **SENSITIVE. Not opened.** |
| `%APPDATA%\Vyaparapp\{IndexedDB, Local Storage, Session Storage, Cache, GPUCache, Partitions\tiered-pricing, Partitions\youtube-webview-session}` | standard Chromium profile storage | not inspected |
| `%APPDATA%\Vyaparapp\images\`, `vyapar-app-verify-debug.log`, `zoomFactor.txt`, `referral.txt` | assets, a debug log, UI zoom | not inspected |
| `%LOCALAPPDATA%\vyaparapp-updater\` | updater cache | — |

### Can we read the database directly?
**Not recommended, and not possible while Vyapar is running.** The company `.vyp` is held with an exclusive lock (VERIFIED). A copy taken while Vyapar is closed might be readable with SQLite (INFERRED), but:
- the schema is undocumented and private, and may change between versions;
- reading it bypasses Vyapar's business logic;
- it risks corruption if done carelessly, and may conflict with Vyapar's terms of use.

**Vyapar must remain the source of truth. Use its export features instead.**

## 3. Official export and integration paths found in the UI

| Path | Where | Output | Status |
|---|---|---|---|
| **Report → Excel** | Every report screen has an Excel icon (UIA id example `saleInvoice-tableSection-tableHeader-excel`) | Opens **"Select Report Options"** (column checkboxes). **Generate Report** then opens the native Windows **"Save Excel Sheet"** dialog. | **VERIFIED end-to-end for the Sale report** (§4) |
| Report → Print | Print icon on report screens | print / preview | UNVERIFIED (not pressed) |
| Party transactions → Excel | Parties screen: "Export transactions to Excel" | xlsx (INFERRED same pipeline) | UNVERIFIED |
| Item transactions → Excel | Items screen: Excel icon on the transaction grid | xlsx | UNVERIFIED |
| Utilities › **Export Items** | sidebar, id `exportItems` | item master export | UNVERIFIED |
| Utilities › **Exports To Tally** | id `TallyExport` | Tally-format export | UNVERIFIED |
| Sync, Share & Backup › **Backup To Computer** | sidebar | full company backup file | UNVERIFIED. The file format is not confirmed; `.vyb`/`.vyp` is INFERRED. |
| Backup To Drive / Auto Backup | sidebar | Google Drive (uses `googleapis`) | UNVERIFIED. Auto Backup is OFF; the last backup is shown in Settings › General. |
| GSTR reports | Reports › GST reports | GSTR-1/2/3B/9 (flag `can_export_json_for_gstr` exists) | UNVERIFIED |
| Transaction → Open PDF / Print / Preview | Transaction row menu (`openPDF`, `print`, `preview`) | PDF | UNVERIFIED |
| Import: Parties / Items from Excel, Phone, Google Contacts, Tally, Barcode library | Parties ⋮ menu, Items ▾, Utilities | — | Present. **Not used** (it would modify data). |
| Public API / local HTTP API | none found in the UI, menus or install files | — | **UNAVAILABLE** (no evidence of one) |
| Sync & Share (multi-device) | Sync, Share & Backup | cloud sync (premium, crown icon) | Present, not enabled |

## 4. Verified export: Sale report → Excel

Steps performed (no Vyapar data changed):
1. Reports › Sale (period = This Month, All Firms).
2. Excel icon → **Select Report Options** dialog.
   - Checked by default: Date, Invoice No., Party Name, Total, Payment Type, Received/Paid, Balance Due, Party's GSTIN.
   - Unchecked: Item Details, Description, Payment Status, Order Number, Party's Phone No., Show Payment Breakup.
   - Every checkbox is exposed with an ID (`checkbox-list-label-<field>`); see `ui-trees/42-report-excel-options-dialog`.
3. **Generate Report** opened the native Windows "Save Excel Sheet" dialog.
   - Default folder: Documents. Default name: `SaleReport_01_11_26_to_30_11_26`. Type: Excel File.
   - The path was typed into the File name box and Save was clicked.
4. Vyapar showed the toast "Success – Downloaded Successfully" and **opened File Explorer on the folder by itself**.

Workbook structure (`evidence/exports/SaleReport-export-schema.json`; the raw file was deleted after inspection because it contained party data):

| Row | Content |
|---|---|
| 1 | `Generated on <Mon dd, yyyy> at <h:mm am/pm>` |
| 2 | Headers: Date · Invoice No · Party Name · GSTIN · Transaction Type · Total Amount · Payment Type · Received/Paid Amount · Balance Due |
| 3…n | One row per invoice. Date is `dd/mm/yyyy` **text**; amounts are numbers; Transaction Type was **empty** in the observed row. |
| last | `Total` in column E, sum in column F |

Single sheet named "Sale Report", inline strings (no shared-string table).

**Integration verdict (INFERRED from one report):** Excel exports are machine-readable, but a reader must skip the "Generated on" row, find the header row by name, parse `dd/mm/yyyy` text dates, and ignore the Total row. Column sets depend on the options dialog, so the assistant must fix the selection, which happens through UI checkboxes. **Changing them may be remembered by Vyapar (UNVERIFIED), so leave the defaults unless a test company confirms there are no side effects.**

## 5. Report catalogue (45 reports, all exposed as UIA ListItems)

Source: `evidence/reports-catalogue.json`.

| Section | Reports |
|---|---|
| Transaction report (9) | Sale · Purchase · Day book · All Transactions · Profit And Loss · Bill Wise Profit · Cash flow · Trial Balance Report · Balance Sheet |
| Party report (6) | Party Statement · Party wise Profit & Loss · All parties · Party Report By Item · Sale Purchase By Party · Sale Purchase By Party Group |
| GST reports (6) | GSTR 1 · GSTR 2 · GSTR 3 B · GSTR 9 · Sale Summary By HSN · SAC Report |
| Item/ Stock report (10) | Stock summary · Item Report By Party · Item Wise Profit And Loss · Item Category Wise Profit And Loss · Low Stock Summary · Stock Detail · Item Detail · Sale/ Purchase Report By Item Category · Stock Summary Report By Item Category · Item Wise Discount |
| Business Status (2) | Bank Statement · Discount Report |
| Taxes (6) | GST Report · GST Rate Report · Form No. 27EQ · TCS Receivable · TDS Payable · TDS Receivable |
| Expense report (3) | Expense · Expense Category Report · Expense Item Report |
| Sale Order report (2) | Sale Orders · Sale Order Item |
| Loan Accounts (1) | Loan Statement |

Filters observed on the **Sale** report (VERIFIED):
- **Period** ComboBox with options Today, All Sale Invoices, This Month, Last Month, This Quarter, This Year, This Financial Year, Custom.
- **Date range** From/To fields.
- **Firm** filter ("All Firms" ComboBox).
- Per-column filter icons in the grid; Search, Chart, Excel and Print icons.

The other 44 reports were **not opened**. Their filters and export options are UNVERIFIED; the same layout is INFERRED from the shared component IDs.

## 6. Recommended reporting integration for the assistant
1. Navigate with **CTRL+F → type the report name → check the highlighted ListItem → Enter**, or click the report ListItem by AutomationId/Name.
2. Set the period/firm filters through their ComboBoxes, then read the visible grid through UIA for quick answers. Grid cells are `DataItem`s with Grid/Table patterns.
3. For dashboards, run the **Excel export** into a dedicated folder under `E:\vyaparDOC` (or the deployment data folder) and parse it with a tolerant reader that handles the 1-row preamble, date text and Total row.
4. Never read the `.vyp` files, `config.json`, `syncToken` or `.env`.
