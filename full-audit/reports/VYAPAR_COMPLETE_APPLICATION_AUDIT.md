# Vyapar Desktop — Complete Application Audit

**Version audited:** Vyapar 37.1.0 (Electron 42.8.1 x64) · **Date:** 2026-11-24 · **Machine:** development/test PC (<dev-pc>), local test company on a **6-day free trial**
**Purpose:** a technical blueprint for a voice-controlled assistant that works *with* Vyapar (Vyapar stays the source of truth).

Companion reports (same folder):
- [VYAPAR_KEYBOARD_SHORTCUTS.md](VYAPAR_KEYBOARD_SHORTCUTS.md): the full shortcut table
- [VYAPAR_WORKFLOW_REFERENCE.md](VYAPAR_WORKFLOW_REFERENCE.md): step-by-step workflows
- [VYAPAR_AUTOMATION_FEASIBILITY.md](VYAPAR_AUTOMATION_FEASIBILITY.md): UIA/keyboard detail and the ID inventory
- [VYAPAR_DATA_AND_EXPORT_REFERENCE.md](VYAPAR_DATA_AND_EXPORT_REFERENCE.md): storage, exports and the report catalogue

Legend: **VERIFIED** directly observed · **INFERRED** supported by evidence, not confirmed · **UNVERIFIED** not safely tested · **UNAVAILABLE** not present

---

## 1. Application version and environment
| Item | Value | Status |
|---|---|---|
| App | VyaparApp 37.1.0, Simply Vyapar Apps Pvt Ltd, per-user install `%LOCALAPPDATA%\Programs\Vyaparapp` | VERIFIED |
| Runtime | Electron 42.8.1 x64 (menu Versions); React/Material-UI web UI in Chromium; local SQLite (`@vyapar/better-sqlite3`) | VERIFIED (React INFERRED) |
| Company data | `%APPDATA%\Vyaparapp\BusinessNames\<n>.vyp`, **exclusively locked** while running | VERIFIED |
| Account state | Logged in by phone; free trial; WhatsApp Connect "LOGGED OUT"; Sync not enabled | VERIFIED |
| Firms | **Multi Firm ON, 2 firms** (one DEFAULT) | VERIFIED |
| Test data present | 1 party, 1 item ("Sample Item", stock −10), 1 sale invoice (#1), next invoice no. 2 | VERIFIED (values masked elsewhere) |
| Screen | 1920×1080 at 100 % zoom; app maximised | VERIFIED |
| Permissions used | Normal user only. UI Automation, PowerShell 5.1 / .NET, screenshots, and computer-use control of **VyaparApp only**. **No administrator rights, no security changes, no installs.** | VERIFIED |

## 2. Module / navigation map (VERIFIED from sidebar, menus and the Open Anything catalogue)
```
Menu bar:  Company (Change Company, Rename Company Name) | Help (Contact Us, Video Tutorials, View Release Notes, Privacy policy)
           Versions (Application 37.1.0, E.Version 42.8.1 x64, Check For Update) | Shortcuts (Shortcuts, POS Shortcuts) | Reload
Top bar:   Open Anything (Ctrl+F) | Search Transactions | + Add Sale | + Add Purchase | + (more) | ⋮ | Notifications (F8) | Calculator | Settings
Sidebar:
  Home
  Parties ▸ Party Details · Whatsapp Connect · Vyapar Network
  Items  (tabs: Products · Services · Category · Units)
  Sale ▸ Sale Invoices · Estimate/Quotation · Proforma Invoice · Payment-In · Sale Order · Delivery Challan · Sale Return/Credit Note · Vyapar POS
  Purchase & Expense ▸ Purchase Bills · Payment-Out · Expenses · Purchase Order · Purchase Return/Dr. Note
  Grow Your Business ▸ Google Profile Manager · Marketing Tools · WhatsApp Marketing · Online Store · Smart Ads
  Cash & Bank ▸ Bank Accounts · Cash In Hand · Cheques · Loan Accounts
  Reports (45 reports in 9 sections)
  Sync, Share & Backup ▸ Sync & Share · Auto Backup · Backup To Computer · Backup To Drive · Restore Backup
  Utilities ▸ Import Items · Set Up My Business · Accountant Access · Barcode Generator · Update Items In Bulk · Import From Tally ·
              Import Parties · Track Your Salesmen · Exports To Tally · Export Items · Verify My Data · Close Financial Year
  Settings (General · Transaction · Print · Taxes & GST · Transaction Message · Party · Item · Service Reminders · Accounting · Multi Currency)
  Plans & Pricing
Transaction forms open as tabs (Sale #1, Purchase #1, Expense #1; Ctrl+T new tab). Payment-In, Add Party, Add Item and Stock Adjustment are modal dialogs.
```
The **Open Anything** palette lists **120** destinations (`evidence/open-anything-catalogue.json`).

## 3. Explored screens and their purpose
Each has a masked UIA capture in `full-audit/ui-trees/<id>/` (tree-masked.json, interactive.csv, labels.txt, shortcuts.txt, meta.json).

| id | Screen | Purpose / key observation |
|---|---|---|
| 00 | Blank Sale form (pre-existing) | Baseline |
| 01, 01b | "Vyapar" discard dialog (via menu bar) | **Not exposed to UIA** in this instance |
| 02 | Shortcuts sheet | 43 official shortcuts |
| 03 | POS Shortcuts dialog | 26 POS shortcuts. **Not exposed to UIA.** |
| 10 | Home dashboard | Total Receivable / Payable, Total Sale chart (clicking it opens the Sales Graph), Most Used Reports, widgets |
| 20 | Add Party dialog (auto-opened by SHIFT+P) | Party master fields, IDs |
| 21 | Parties › Party Details | Party list, transactions grid, Excel export, import menu |
| 22 | Transaction row ⋮ menu | View/Edit, Cancel, **Delete**, Duplicate, PDF, Preview, Print, Challan preview, Return, Receive Payment, History |
| 30, 31 | Items (Products, Units) | Stock qty and value, Adjust Item, bulk menu, units list; Services and Category tabs viewed |
| 40, 41, 42 | Reports index, Sale report, Excel options dialog | Catalogue, filters, export pipeline |
| 50 | Proforma Invoice list | Empty list layout shared by Estimate, Proforma etc. |
| 60–66 | Settings: General, Transaction, Print, Taxes & GST, Transaction Message, Party, Item | State recorded in `evidence/settings-state.json`; Service Reminders, Accounting and Multi Currency viewed |
| 70 | Utilities › Import Items + full sidebar | Utilities IDs |
| 80 | Open Anything palette | 120-entry catalogue; search behaviour |
| 90 | "Close Sale" confirm dialog | MUI confirm **is exposed** (`cnfModalConfirmBtn`) |
| 91 | Blank Purchase form | Same IDs as Sale |
| 92 | Blank Payment-In modal | Fields, runtime-ID date |
| 93 | "Vyapar" discard dialog (via Esc) | **Exposed** this time (`dialog-button`) |
| 94 | Blank Expense form | Expense IDs |
| 95 | Blank Add Item panel | Item master fields; Save disabled when empty |
| 96 | Stock Adjustment dialog | Add/Reduce stock |

Also viewed by screenshot only: Estimate/Quotation, Sale Orders (+Online Orders), Expenses, Cash In Hand, Cheques, Bank Accounts, Purchase Bills, Google Profile Manager, Sync & Share, Items › Services/Category, Settings › Service Reminders/Accounting/Multi Currency, Sales Graph.

## 4. Keyboard shortcut reference (summary; full table in VYAPAR_KEYBOARD_SHORTCUTS.md)
- **ALT+letter (open form):** J Party-to-Party transfer · **S Sale** · **P Purchase** · **I Payment-In** · O Payment-Out · **E Expense** · N Add Party · **A Add Item** · F Sale Order · G Purchase Order · D Delivery Challan · M Estimate · K Proforma · R Sale Return · L Purchase Return · B Add Bank · Z POS. **Bold = executed and VERIFIED.**
- **SHIFT+key (navigate):** **H Home · P Parties\* · I Items · R Reports · B Bank · C Cash · E Expenses · O Orders · S Estimates · U Cheques · K Proforma · 1 Settings**; 2 Print Center, 3 Calculator, 4 Notifications are UNVERIFIED. (\*SHIFT+P also opened Add Party.)
- **CTRL (in forms):** S Save · N Save & New · P Save & Print · R Save & Preview · E e-Way bill · I e-Invoice. These are **not executed and are never to be automated without approval**. T new tab, **W close tab (VERIFIED)**, Tab / Shift+Tab next/previous tab, Y Privacy (unknown).
- **Other:** **CTRL+F Open Anything (VERIFIED)**, **Esc closes the transaction tab with a discard prompt (VERIFIED)**, F8 Notifications (tooltip), POS F1–F12.
- **Tab order (VERIFIED):** Customer → Phone → Invoice No → Date → State → per row (Item → Qty → Unit → Price → Disc% → Disc Amt → Tax% → Amount) → Add Row → footer.

## 5. Sales and purchase workflows
See W1 (Sale), W2 (Purchase), W11 (edit/view) and W13 (company) in the workflow reference. Key points:
- Sale, Purchase and Payment-In share the field IDs.
- Purchase bill numbers are manual.
- Payment fields appear only after an item line exists.
- Total turns read-only once items exist.
- Saving and the steps after it were not executed.

## 6. Inventory and party management workflows
See W6–W9:
- Parties: list, search, transactions, Excel export, imports, party reports.
- Items: products, services, categories, units, stock quantity and value, low-stock reports.
- Stock adjustment: a modal with Add/Reduce Stock.
- Godown transfer: disabled in settings.

**No masters were created.**

## 7. Payments and expense workflows
See W3–W5. Payment-In is a modal with Party, Payment Type, Receipt No, Date and Received. Payment-Out mirrors it (INFERRED). Expense uses a category in place of the party and has an optional GST switch. Cash In Hand offers "Adjust Cash"; Bank Accounts has none yet; Cheques and Loan Accounts are present.

## 8. Reports and export capabilities
- **45 reports** in 9 sections, all reachable through UIA and the palette.
- The **Excel export was verified end-to-end** for the Sale report: column-options dialog → native Save dialog → `.xlsx` with one preamble row, a header row, data rows and a Total row. Afterwards Vyapar opens File Explorer.
- Other reports, Print, PDF, Tally export, Export Items and Backup To Computer: present, **UNVERIFIED**.

Details in the data/export reference §3–§5.

## 9. Settings overview (read-only, nothing changed)
| Section | Notable current values |
|---|---|
| General | Passcode OFF · GSTIN ON · **Stop Sale on Negative Stock OFF** · **Block New Items / Parties from Txn Form OFF** · **Multi Firm ON (2)** · Auto Backup OFF · **Audit Trail ON** · Estimate, Proforma, Sale/Purchase Order, Delivery Challan ON · Godown/stock transfer OFF · screen zoom 70–130 % |
| Transaction | Invoice/Bill No ON · Cash Sale by default OFF · inclusive/exclusive tax on rate ON · multiple bank accounts ON · Round Off ON (Nearest, to 1) · Quick Entry OFF · **Do not Show Invoice Preview OFF** · passcode for edit/delete OFF · Link Payments to Invoices OFF · Due dates OFF · Full Sale (vs Lite Sale) · per-firm prefixes (None) |
| Print | Regular printer (Tally theme), header fields, totals, terms, etc. (firm contact details masked) |
| Taxes & GST | GST ON · HSN/SAC ON · Place of Supply ON · Reverse charge, Composite, TCS, TDS OFF · Tax List |
| **Transaction Message** | Send via Vyapar (SMS credits) · **Send Message to Party ON** · web invoice link ON · automatic messages ON for **Sales, Purchase, Sales Return, Purchase Return, Payment In, Payment Out, Sale Order, Cancelled Invoice** |
| Party | Grouping OFF · Shipping address OFF · Payment reminder ON (1 day) · Loyalty OFF |
| Item | Stock maintenance ON · low-stock dialog ON · units ON · categories ON · item-wise tax and discount ON · barcode, batch, serial, MRP OFF |
| Service Reminders / Accounting / Multi Currency | Not enabled / Accounting module OFF / no currencies |

## 10. UI Automation findings (summary)
**Highly automatable.** Detail in the feasibility report §2.
- Stable IDs exist on all core transaction fields, both save buttons, the sidebar, reports, the row menu, Add Party and Add Item.
- Values are readable through ValuePattern and Name.
- Suggestion lists, the palette, grids and menus are exposed.

Gaps:
- popups hide the underlying form;
- several fields have no ID (invoice no/date, discount %, total, received, payment type);
- volatile IDs on some dates and Radix elements;
- the **"Vyapar" discard dialog is not always in the tree**;
- the **POS dialog and an embedded WebView are not exposed**;
- settings checkboxes have no names.

## 11. Keyboard automation feasibility
**Good.**
- Navigation is fully shortcut-driven and verified.
- New forms open with focus in the first field, and the Tab order is deterministic.

Risks:
- SHIFT shortcuts vs typing capitals (UNVERIFIED);
- SHIFT+P's extra dialog;
- Enter confirming discard dialogs (OK is focused);
- focus leaving Vyapar (observed twice during the audit).

Whether UIA SetValue works on these React inputs is UNVERIFIED, so keyboard typing is the presumed entry method.

## 12. Data / export integration possibilities
1. **Excel exports** from reports: verified, structured and the recommended reporting feed.
2. Party and item Excel exports, Export Items, Tally export: present (UNVERIFIED).
3. **Backup To Computer:** present (UNVERIFIED). It suits pre-automation safety backups, not live integration.
4. Direct database read: technically locked, private schema. **Rejected.**
5. No API (UNAVAILABLE).
6. Do **not** touch `config.json` (push credentials), `syncToken`, or `resources\extraResources\.env`.

## 13. Safety risks and failure scenarios
| # | Risk | Evidence | Mitigation |
|---|---|---|---|
| 1 | **Automatic SMS/WhatsApp to the customer on save** | Transaction Message settings ON | Human approval before any save. Consider turning these messages off for automated saves (owner's decision). |
| 2 | Implicit creation of parties/items from typos | Block New Items/Parties = OFF | Exact-match selection from suggestions only. Recommend enabling the Block settings (owner approval). |
| 3 | Wrong firm | Multi Firm ON; firm selector not always present | Read and verify the firm on every form |
| 4 | Accidental discard | Esc/CTRL+W → dialog with **OK focused** | Never send Enter while a dialog is open. Detect dialogs before typing. |
| 5 | Destructive row actions | `delete`, `cancelInvoice`, `closeFinancialYear` exposed and one click away | Hard deny-list in the input layer |
| 6 | Hidden dialogs | "Vyapar" discard dialog sometimes absent from UIA; POS dialog never exposed | Visual check (screenshot) before and after each action batch |
| 7 | Popup hides the form | MUI aria-hidden | Close the popup; re-query; abort if fields are missing |
| 8 | Focus leaves Vyapar | observed | Verify the foreground window and focused element before each keystroke batch |
| 9 | SHIFT/ALT shortcut side effects | SHIFT+P opened Add Party | Use only verified shortcuts; confirm the resulting screen through UIA |
| 10 | Post-save preview, print and share flows | "Do not Show Invoice Preview" OFF | Leave post-save handling to the human in early phases |
| 11 | Negative stock | Stop Sale on Negative Stock OFF; item at −10 | Assistant warns when stock is insufficient |
| 12 | Trial / licence expiry | "6 days Free Trial left" | Features may lock. Check the licence state at start-up. |
| 13 | App updates change IDs | electron-updater, "Check For Update" | Re-run the locator after every Vyapar update; drift detection already exists |
| 14 | Coach-marks / onboarding overlays | "Upload Purchase Bill … Got It!" | Detect and stop; ask the human to dismiss |
| 15 | Hidden headless Chromium child | `--enable-automation` chrome.exe | Target VyaparApp.exe by path and title only (already implemented) |

## 14. Features not available or not verified
- **UNAVAILABLE:** public/local API; record search in Open Anything in this configuration (pages only); Bank accounts (none added); Accounting module (OFF); Multi-currency (none); Service reminders (not enabled); godown transfer (OFF).
- **UNVERIFIED (not executed by design):**
  - every save/print/share/e-invoice/e-way-bill action;
  - View/Edit, Delete, Duplicate and Cancel on existing invoices;
  - Sale Return, Delivery Challan, Sale Order, Estimate and Proforma forms (lists seen only); Payment-Out form; POS window; Party-to-Party transfer;
  - Loan accounts; Cheques with data; Bank Statement;
  - 44 of 45 reports (only the Sale report opened);
  - Print, PDF and Tally exports; Backup To Computer/Drive; Restore;
  - Change Company; Sync & Share;
  - SHIFT+2/3/4, CTRL+T, CTRL+Tab, CTRL+Y, F8;
  - item and tax suggestion lists; validation messages; the low-stock dialog;
  - UIA SetValue behaviour; Enter inside autosuggest;
  - SHIFT shortcuts while typing.
- **Inconsistent:** UIA exposure of the "Vyapar"-style discard dialog.

## 15. Recommended architecture for the voice-controlled assistant
```
 Mic ─► Speech-to-text (local, Indian-English/Hindi capable)
        ─► Intent parser (LLM or rules) ─► structured command JSON
            {intent:"create_sale", firm, customer, lines:[{item, qty, rate, tax}], payment:{type, received}}
        ─► Resolver: match customer/item/firm against a CACHE built from Vyapar Excel exports (parties, items)
           ─ exact or confirmed fuzzy match only; ambiguity ⇒ ask the user
        ─► Planner: Vyapar-specific step plan (shortcut + field sequence from the Workflow Reference)
        ─► Executor (Windows service, user session)
             • Target: VyaparApp.exe by path + title (headless Chromium excluded)
             • Navigate: verified shortcuts / Open Anything; confirm the screen via UIA
             • Enter: keystrokes into UIA-verified focused fields (SetValue only if later proven)
             • DENY-LIST: Save/Share/Print/e-Invoice/e-Way bill/Delete/Cancel/Close FY/Settings and CTRL+S/N/P/R/E/I
             • Dialog/popup/overlay detection: UIA + screenshot fallback
        ─► Verifier: re-read every field and total via UIA (VyaparFieldLocator), recompute independently,
           diff against the intent
        ─► Preview UI: shows the form as Vyapar has it, the differences, warnings (stock, firm, auto-message)
        ─► HUMAN APPROVAL ─► the human presses Save in Vyapar (phase 1)
                           ─► later: the executor presses Save only after an explicit, logged approval token
        ─► Audit log: append-only JSONL (command, resolved entities, every action, every read-back, approval, outcome)
 Reporting: scheduled Excel exports ─► parser ─► local DB/dashboard (read-only, Vyapar is the source of truth)
```
Principles: least privilege (normal user); Vyapar stays the source of truth; no database access; every write is human-approved; fail closed on any mismatch, unknown dialog or focus loss.

## 16. Prioritised development roadmap
| # | Milestone | Deliverable | Gate |
|---|---|---|---|
| **M1** | **Locator v2 (read-only)** | Extend VyaparFieldLocator to Purchase, Expense, Payment-In, Add Party, Add Item and Stock Adjustment, plus detection of dialogs, popups, coach-marks and the "Vyapar" dialog (UIA + screenshot fallback) | Offline tests + live read-only run |
| M2 | Safe navigator | Module that navigates with verified SHIFT shortcuts / Open Anything and confirms the landing screen. No data entry. | Live test on the test company |
| M3 | Master-data cache | Scripted Excel exports of parties, items and Sale/Stock reports → parser → local cache | Parser tests on real exports in the test company |
| M4 | **Data-entry experiment (test company only)** | Answer the UNVERIFIED questions: SetValue vs keystrokes, autosuggest selection, validation messages, low-stock dialog. **Still no Save.** | Your explicit approval |
| M5 | Draft-invoice preparer | Fill a sale form from structured JSON, read it back, show the diff and preview; the human saves | Your approval + test company |
| M6 | Voice front end | STT + intent parsing → structured JSON → M5 | — |
| M7 | Reporting dashboard | Scheduled exports → dashboard | — |
| M8 | Controlled save | Executor-pressed Save after an explicit approval token, with auto-message settings decided by the owner | Owner sign-off, backup in place |
| M9 | Billing-PC deployment | Packaging, version check, ID drift check, backup-before-use | After all of the above |

**Recommended next milestone: M1 (Locator v2, read-only).** It builds directly on this audit's ID inventory and closes the biggest technical risk (undetected dialogs) before any input is ever sent.
