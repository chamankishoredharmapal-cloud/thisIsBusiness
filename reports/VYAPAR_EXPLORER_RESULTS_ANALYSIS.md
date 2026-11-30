# VyaparExplorer — Results Analysis (run-20261124-182858)

Analysis date: 2026-11-24. The analysis was read-only: no automation ran, nothing in Vyapar was touched, and the explorer was not re-run.
Private data is not reproduced here. Firm names, customer/item names and amounts seen in the raw output are deliberately omitted.

Legend: **[V]** = verified directly in the output files · **[I]** = inference from evidence · **[?]** = unknown

---

## 0. Two things to confirm before anything else

1. **This run did not come from a separate billing PC.** [V] `run-info.json` records `Machine = <dev-pc>`, and `hostname` on this development PC also returns `<dev-pc>`. Vyapar 37.1.0 is installed per-user here (`C:\Users\<user>\AppData\Local\Programs\Vyaparapp`). Either this PC *is* the billing PC, or this PC has its own Vyapar install. The findings describe Vyapar 37.1.0 **on this machine**. A different PC may run a different version or settings.
2. **The "empty" invoice form was no longer empty by stage 08.** [V] At stages 04, 06 and 07, the `qty0`, `priceUnit0`, `qty1` and `priceUnit1` elements have empty names. At stage 08 they show small numeric values. Several other things also changed at stage 08: the grid grew from 4 to 5 rows, `Total` became read-only/disabled, and `Received`, `Balance`, `Payment Type (Cash)` and `Mark transaction as fully paid` appeared. The secondary save button's AutomationId changed from `submitSend` to `generateEinvoice`. [I] Item rows were filled in between stages 07 and 08, by the user or by the app. [?] Whether that invoice was later **saved** is not recorded anywhere in the output. Please check the Sale Invoices list in Vyapar.

---

## 1. Files inspected

Output root: `E:\vyaparDOC\scripts\VyaparExplorer\output\`

| Item | Status |
|---|---|
| `run-20261124-182858\` (latest) | 50 files, all read |
| `VyaparExplorer-20261124-182858.zip` (287,703 bytes) | 51 entries: all 50 files with matching sizes, plus the empty `screenshots/` directory entry. **ZIP verified complete.** |
| `run-20261124-182626\` (earlier) | **Incomplete:** environment files and log only. The log ends at "Stage 02-sale-menu skipped by user", with no summary, no ui-tree and no ZIP. [I] The window was closed or interrupted before the `finally` block ran. |

Files in the latest run:
- `run-info.json`, `summary.txt`, `logs\explorer.log`
- `environment\` (`processes.json`, `executables.json`, `installed-programs.json`, `install-folder.json`, `install-folder-candidates.json`, `win32-windows.json`, `technology-hints.json`)
- `ui-tree\<stage>\` × 10 stages, each with `w1_Chrome_WidgetWin_1.json`, `.csv`, `candidates.csv` and `stage-summary.json`
- `screenshots\`: **empty**, as expected (run with `Screenshot=false`)

Run settings [V]: Interactive mode, Raw view, redaction ON, not admin. No stage hit MaxNodes or the time limit (`StopReason` empty everywhere). The log shows no errors, and no node has an `Error` value.

---

## 2. Findings and evidence

### 2.1 Process and technology
- [V] Main process: `VyaparApp.exe` 37.1.0, "Simply Vyapar Apps Pvt Ltd" (PID 22248), plus 4 `VyaparApp.exe` child processes with `--type=` flags (GPU, utility, renderer, crashpad).
- [V] Install folder contents include `resources\app.asar`, `app.asar.unpacked`, `LICENSE.electron.txt`, `*.pak`, `v8_context_snapshot.bin`, `icudtl.dat` and `libEGL/libGLESv2.dll`. Window classes include `Electron_NotifyIconHostWindow`, `Chrome_WidgetWin_1` and `Chrome_RenderWidgetHostHWND`.
- [V] In the UIA tree, 452 of 455 nodes (stage 04) report `FrameworkId = Chrome`. The tree has `RootWebArea`, a "Chrome Legacy Window", and CSS-style class names such as `MuiInputBase-input-…`, `react-autosuggest__…`, `radix-…`, `tw-button` and `jss####`.
- [I] Taken together, this is strong evidence of an Electron shell with a React + Material-UI front end, and the UIA provider is Chromium's built-in accessibility. It is still an inference: nothing inside `app.asar` was read, and it should not be.
- [V] **An extra Chromium is running.** A VyaparApp child (PID 4468) launched `chrome.exe` from `C:\Users\<user>\AppData\Local\.chromium-browser-snapshots\chromium\win64-1753096\` (Chromium 160), with `--enable-automation` and `--headless`-style flags. It has 9 processes and a hidden `about:blank - Chromium` window. [I] This looks like a bundled headless browser, possibly used for PDF/print rendering. [?] Its real purpose is unknown. **Any automation must exclude these processes.** The explorer matched them only because they are children of Vyapar.
- [V] At environment-scan time the main window was minimized (rect `-32000,-32000`). During every stage it was maximized (UIA rect `-11,-11,1942×1030`, web viewport `1920×1008`).

### 2.2 Navigation (left menu / top bar)
- [V] Stable-looking AutomationIds: `navHome`, `viewPartiesAccordion`, `viewItems`, `LEFT_NAV_SALE_ACCORDION` (ExpandCollapse), `LEFT_NAV_TXN_TYPE_SALE` ("Sale Invoices"), `LEFT_NAV_TXN_TYPE_ESTIMATE`, `…_PROFORMA`, `…_CASHIN`, `…_SALE_ORDER`, `deliveryChallanTab`, `LEFT_NAV_posBilling`, `reportsTab`, `syncTab`, `settingsTab`, `TXN_TYPE_SALE` ("Add Sale from top navigation"), `TXN_TYPE_PURCHASE` and `addMoreButton`.
- [V] There is a global search: "Open Anything (Ctrl+F)".
- [V] Sale Invoices list (stage 03): a `DataGrid` with Grid/Table/Selection patterns; row and cell `DataItem`s are present (names redacted). Toolbar AutomationIds: `saleInvoice-tableHeader-search…` and `saleInvoice-tableSection-table…`.

### 2.3 New Sale Invoice form (stages 04, 06, 07, 08)
- [V] The form opens as a full-screen **MUI dialog** (`Window` node with class `MuiDialog-paper`) with a transaction tab bar ("Sale #1"). The page header is "Transaction form title".

| Field | UIA evidence | AutomationId | Notes |
|---|---|---|---|
| Customer / party | `Edit`, Value pattern, Name "Search by Name/Phone *" (stage 06: "Customer *") | **`salePurchasePartyDropdown`** | react-autosuggest. Suggestions appear as `ListItem`s (Invoke + SelectionItem) under `react-autowhatever-1`. Names redacted. |
| Customer phone | `Edit` inside Group "Customer phone number input" | none | label "Phone No." |
| Credit / Cash toggle | `CheckBox` (MuiSwitch), Toggle.State=Off | none | [I] the texts "Credit" and "Cash" sit next to it; mapping not verified |
| Business / firm selector | `Button` "Select business firm" + `Button` "Open firm selection dropdown" (ExpandCollapse) | none | Stage 05: the opened menu shows **2 firms** as `MenuItem`s (Invoke) |
| Invoice number | `Edit`, label "Invoice Number" | none | |
| Invoice date | `Edit` + ExpandCollapse, placeholder "DD/MM/YYYY" | none | date picker |
| State of supply | `Edit` "Select" | `search-box-placeOfSupply` | |
| Line-item table | `Table` with Grid/Table patterns, 8 columns (#, ITEM, QTY, UNIT, PRICE/UNIT, DISCOUNT %/AMOUNT, TAX %/AMOUNT, AMOUNT) | — | rows are indexed N = 0,1,2… |
| Item (row N) | `Edit` "Item name field" | **`salePurchaseItemDropdown{N}`** | autosuggest; the item suggestion list was **not** captured open (stage 07 list has no rectangle) |
| Qty | `Edit` | **`qty{N}`** | |
| Unit | `Edit`, IsReadOnly=True | `ddUnitInput-0-{N}` | |
| Rate | `Edit` | **`priceUnit{N}`** | button "Toggle between price with tax / without tax" in the header |
| Discount % | `Edit` | none | position only (column under "%") |
| Discount amount | `Edit` | `discountAmount{N}` | |
| Tax % | `Edit` "Select" | **`search-box-taxPercent{N}`** | dropdown options not captured |
| Tax amount | `Edit`, read-only, disabled | `taxAmount{N}` | computed |
| Line amount | `Edit` "Amount" | `amount{N}` | |
| Add row | `Button` "Add a new invoice item" | `btn-sale-form-add-row` | |
| Round off | `CheckBox` "Enable or disable round off" (On) + `Edit` "Round off amount" | none | |
| Total | `Edit` "Total transaction amount" | none | editable when empty; read-only/disabled once items exist |
| Payment type | `Button` "Cash" (MuiSelect) | none | Stage 09: opened menu with 3 options (names redacted); "Add Payment type" text present |
| Received | `Edit` "Received amount" | none | appears only after items exist |
| Fully paid | `CheckBox` "Mark transaction as fully paid" | none | |
| Balance | `StatusBar` "Balance amount" | none | read-only display |

### 2.4 Save / Print / Share / Cancel
- [V] **Save**: `Button` "Save transaction", AutomationId **`submit`**, Invoke pattern.
- [V] Secondary split button "Save or share transaction" (ExpandCollapse). Its AutomationId is `submitSend` on the empty form and `generateEinvoice` once items exist, so **this ID is not stable**. Stage 10 shows the opened menu (`action-menu`) with these items:
  - `generateEinvoice`: "Generate e-Invoice"
  - `generateEWB`: "Generate e-Way Bill"
  - `submitSend`: Share
  - **`submitPrint`**: Print
  - **`submitNew`**: Save & New
- [V] **There is no "Cancel" button.** Closing is done with the `Image` "Close transaction window" (Invoke, top-right) or the `Image` "Close transaction tab to Sale #1". [?] Whether closing a dirty form shows a "discard changes?" confirmation was **not captured**.
- [V] There is also an `Image` "Open transaction settings from tab bar" (`settingIcon`). Automation must never use it.

---

## 3. UI Automation accessibility assessment

**Overall: good. The UIA tree exposes the full invoice form with meaningful names, roles and patterns.** [V]

Strengths [V]:
- Every field needed for a sale invoice is present as a proper `Edit`, `ComboBox`, `CheckBox`, `Button` or `MenuItem`, with Value, Toggle, ExpandCollapse, Invoke and SelectionItem patterns.
- The most important fields have meaningful, **index-patterned AutomationIds**: `salePurchasePartyDropdown`, `salePurchaseItemDropdown{N}`, `qty{N}`, `priceUnit{N}`, `search-box-taxPercent{N}`, `amount{N}`, `submit` and `submitPrint`.
- Fields without IDs mostly have descriptive accessible names ("Received amount", "Total transaction amount", "Round off amount", "Select business firm", "Mark transaction as fully paid").
- Captures were fast (3–6 s for about 250–520 nodes) and never truncated. Disabled and read-only states are exposed.

Limitations [V]:
1. **Popups hide the rest of the dialog.** Whenever a MUI menu or popover is open (firm selector at stage 05, payment type at 09, save menu at 10), the node count drops to about 250 and **every form field disappears from the tree**. Only the menu remains. [I] This is the standard aria-hidden behaviour of modal popovers. Automation must open a popup, act on it, close it, and only then read fields.
2. **Unstable identifiers:** `radix-###`, `react-autowhatever-1` (shared by every row), `jss####` / `Mui…-####` class names (these change between renders, e.g. `jss8509` → `jss9779`) and `submitSend`/`generateEinvoice` (changes with form state). None of these should be used as locators.
3. Several fields have **no AutomationId**: invoice number, invoice date, discount %, round off, total, received, payment type, firm selector, phone and the Credit/Cash switch. They must be located by Name, or by label proximity within the dialog.
4. **No access keys or accelerator keys** are exposed (`AccessKey`/`AcceleratorKey` empty for every node). Keyboard shortcuts other than "Ctrl+F" are unknown.
5. **Element names expose field contents.** [V] At stage 08 the `Name` of the qty and price edits contained the typed values, and the invoice number edit's Name is the number itself. This means values *can* be read back for verification. It also means the explorer's claim that it never reads values is **not fully true**, because Chromium places them in `Name`. Values with fewer than 4 digits are not redacted.
6. Privacy gap in the explorer [V]: `MenuItem` names (the 2 firm names) and some short labels were **not redacted**. Meanwhile the left-menu `ListItem`s were masked unnecessarily.

---

## 4. Recommended automation architecture (evidence-based)

**Primary: UI Automation for locating, reading and verifying elements. Keyboard input for data entry, routed through UIA-located elements. No OCR in the main path.**

| Concern | Approach | Evidence / reason |
|---|---|---|
| Find window | Find `VyaparApp.exe` by **exact executable path** and **main window title "VyaparApp"**, class `Chrome_WidgetWin_1`. Exclude the `.chromium-browser-snapshots` Chromium and every non-visible window. | §2.1: the extra headless Chromium is a child of Vyapar |
| Locate fields | AutomationId where stable (table above). Otherwise Name, scoped inside the `MuiDialog-paper` Window. Never use class names or radix/jss IDs. | §3 |
| Enter text | [?] **Must be tested.** Option A: UIA `ValuePattern.SetValue`. Option B: give the field focus through UIA, then type with keyboard input. [I] React-controlled inputs and autosuggest lists usually need real key events, so B is the likely winner. A must be proven to update React state (check a computed `amount{N}`/Total afterwards) before it can be trusted. | Inputs are React/MUI (class names) |
| Customer / item choice | Type the search text, wait for `ListItem`s under the autosuggest list, choose by **exact full Name match** (Invoke/SelectionItem or arrow keys + Enter), then read back the field Name. If zero or several items match, stop. | Stage 06 suggestions are exposed as ListItems |
| Firm, payment type, tax % | Expand the popup, choose the `MenuItem`/`ListItem` by exact Name, confirm it closed, re-read the field. | Stages 05 and 09 |
| Verify | After entry, read back qty/price/tax/amount/Total/Balance **through UIA** (Name or Value) and compare with the expected values before any save. | §3 item 5 |
| Save / Print | **A human presses Save at first.** Later, only `submit` (Save) may be invoked, and only after verification passes and the operator confirms. Print (`submitPrint`) and Share/e-Invoice/e-Way Bill are out of scope. | §2.4 |
| OCR / visual | Fallback for **diagnostics only**, e.g. when the tree comes back unexpectedly small. Not needed on current evidence. | §3: the tree is complete |
| Rejected | Remote debugging / DevTools protocol, modifying `app.asar`, reading the Vyapar database, mouse-coordinate clicking | These change the app or are brittle. The rejection is a judgement call, not tested. |

---

## 5. Safety risks and safeguards

| Risk | Safeguard |
|---|---|
| Accidental save, print, share or e-invoice | Allowlist of actionable AutomationIds. Anything with `submit*`, `generateE*`, a Print/Share name or `settingIcon` is blocked unless a confirmed step explicitly allows it. Keep `forbidden-patterns.txt` scanning for builds without save. |
| Wrong firm (2 firms exist) | Read the firm selector's Name before and after entry, and abort if it is not the expected firm. |
| Wrong customer or item from fuzzy suggestions | Accept only an exact full-name match. Abort on zero or several matches. |
| Popup hiding fields → actions on stale elements | Re-query after every step. Assert that no `MuiPopover`/`action-menu` node is present before reading fields. |
| Targeting the hidden headless Chromium | Match by exe path, title and visibility. Require exactly one visible VyaparApp window. |
| React state not updated by SetValue | Verify computed fields. Never save on a mismatch. |
| Unstable IDs (`submitSend` ↔ `generateEinvoice`) | Locate by Name plus control type for state-dependent buttons, and never by ID alone. |
| Leftover dirty forms and the unknown discard dialog | Capture that dialog read-only first. Automation must never answer it by itself. |
| Testing on real books | All input testing happens in a **separate test company/firm**, never the live one. |
| Private data in logs | Fix the explorer's redaction (MenuItem names, short numeric values in Edit Names). Keep logs under `E:\vyaparDOC` only. |

---

## 6. Unresolved questions

1. Is <dev-pc> the billing PC? If not, does the billing PC run Vyapar 37.1.0 with the same settings?
2. Were item rows entered between stages 07 and 08, and was that invoice saved? (Check the Sale Invoices list.)
3. Does UIA `SetValue` update React state, or is keyboard input required? (Needs a test company.)
4. Item and tax-% dropdowns while open: their structure and option names were not captured.
5. Does closing a dirty form show a confirmation, and what does it look like?
6. Keyboard focus/Tab order and Vyapar shortcuts: not exposed in UIA; unknown.
7. What is the bundled headless Chromium used for, and does it appear or disappear during Print/PDF?
8. Are AutomationIds stable across Vyapar updates? (Re-capture after the next update.)
9. Does the tree differ when the window is not maximized, or with a different DPI/resolution?

---

## 7. Exact next development step (pending your approval)

Build **`VyaparFieldLocator`**, a read-only verifier. It would be a new script under `E:\vyaparDOC\scripts\`, reusing the explorer's read-only safety gate. When run against an open New Sale form, it would:
1. Find the single visible VyaparApp window by exe path and title, excluding the headless Chromium.
2. Report whether a popup is open (popover/menu present).
3. Resolve each target field from §2.3 by its AutomationId or Name rule. For each it would print found / not found / duplicate, ControlType, IsEnabled, IsReadOnly and rectangle, with values masked.
4. Exit non-zero if any required field cannot be resolved uniquely.

It performs **no** input, focus, invoke or expand operations. Alongside it, the explorer would get a small redaction fix (MenuItem names, short numerics). A short follow-up explorer capture would cover the item dropdown open, the tax-% dropdown open and the close-confirmation dialog. Data entry (step 2) comes only after that, in a test company.
