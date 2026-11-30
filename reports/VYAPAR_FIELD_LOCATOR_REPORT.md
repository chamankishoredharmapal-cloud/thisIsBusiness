# Vyapar Field Locator: Stage 2 Report

Date: 2026-11-24 · Package: `E:\vyaparDOC\scripts\VyaparFieldLocator\` (v1.0.0) · Target: Vyapar 37.1.0 (Electron/Chromium UI)
Evidence base: VyaparExplorer run `run-20261124-182858` (10 stages).

Status: **built and validated offline, not yet run against live Vyapar.**
- All `.ps1` files pass PowerShell 5.1 parse-only checks.
- The forbidden-construct scan finds 0 hits.
- The offline self-test against the explorer's recorded trees passes **61/61** checks.
- The live UI Automation code (`Target.ps1`, `Capture.ps1`) has only been parse-checked. **It has not been executed.**

---

## 1. What it does

It takes one read-only snapshot of the visible Vyapar window. For every control on the New Sale Invoice form it reports:
- status: `FOUND` / `DUPLICATE` / `MISSING` / `NOT-PRESENT` / `UNVERIFIED` / `NO-FORM`
- control type and AutomationId, with an **ID reliability** class
- supported UIA patterns (Value read-only/writable, Invoke, ExpandCollapse state, Toggle state, Selection, Grid…)
- enabled/offscreen/focus flags, rectangle, and a **masked** current value

It also reports the form state (form visible / hidden by an open popup / no form), the open popups, line-item rows (with gap and same-row alignment checks), duplicate AutomationIds in the tree, and ID or status drift since the previous run.

### Safety design
| Restriction | How it is enforced |
|---|---|
| No clicks, keys, typing, value setting, focus changes, expand/select/toggle, window activation | The code calls only `Current.*` properties and pattern **properties** (`IsReadOnly`, `Value`, `ExpandCollapseState`, `ToggleState`, `RowCount`, `CanSelectMultiple`). No native code: `DllImport` and `Add-Type -TypeDefinition` are themselves forbidden. |
| Fails closed | `safety\Test-ReadOnlySafety.ps1` scans every package `.ps1` against **65 forbidden patterns** (for example `.Invoke(`, `InvokePattern`, `SelectionItemPattern`, `SetValue`, `SetFocus`, `SendKeys`/`SendInput`, `ShowWindow`, `.Expand(`, `.Toggle(`, `Remove-Item`, `Start-Process`, the network cmdlets). It runs before every run, and the run aborts on any hit. |
| Excludes the hidden automation-flagged Chromium | `Target.ps1` accepts only `VyaparApp.exe` processes. Every other descendant (e.g. `chrome.exe` under `.chromium-browser-snapshots`, `--enable-automation`/`--headless`) is listed as *excluded* and its windows are ignored. |
| Targets the real visible window | It requires exactly one `Chrome_WidgetWin_1` window of VyaparApp.exe that is not minimized and at least 200×200. If the window is minimized, missing or ambiguous, it stops with a message and does **not** restore or activate anything. |
| Privacy | Names and values are masked (`<masked len=N>`) unless they are known Vyapar UI labels. Firm, customer and item names, amounts and typed values are therefore hidden by default. `-RevealValues` turns masking off; it is not recommended. |
| Writes | Only to `VyaparFieldLocator\output\locate-<timestamp>-<label>\`. |

---

## 2. Package contents

```
VyaparFieldLocator\
  Run-FieldLocator.ps1        entry point (live, or -FromExplorerJson offline)
  Run-FieldLocator.cmd        double-click launcher (process-only ExecutionPolicy Bypass)
  README.txt                  run instructions, options, exit codes, status meanings
  lib\Common.ps1              logging, output, privacy masking, stable class tokens
  lib\FieldRules.ps1          control specifications (evidence-derived), known-ID lists, UI label allowlist
  lib\Target.ps1              Vyapar process/window discovery + Chromium exclusion
  lib\Capture.ps1             read-only UIA tree snapshot (same record format as VyaparExplorer)
  lib\Locate.ps1              pure matching engine (no UIA calls): form state, popups, rules, rows, duplicates, drift
  lib\Output.ps1              summary.txt, locator-result.json, controls.csv, tree-masked.json
  safety\Test-ReadOnlySafety.ps1, safety\forbidden-patterns.txt
  tests\Test-OfflineFixtures.ps1   offline regression test on explorer JSON (no Vyapar, no UIA)
  output\                     run results
```

Exit codes: `0` PASS · `1` safety check failed · `2` no usable Vyapar window · `3` form not visible or a control is missing/duplicate · `4` error.

---

## 3. How to run (on this PC, test company only)

1. Start Vyapar, open the **test** company, then open **Sale > Add Sale** yourself. Make sure no dropdown or menu is open (press Esc), and don't minimize the window.
2. Run:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File E:\vyaparDOC\scripts\VyaparFieldLocator\Run-FieldLocator.ps1 -Label empty-form
   ```
   Or double-click `Run-FieldLocator.cmd`.
3. Read `output\locate-<timestamp>-empty-form\summary.txt`.
4. Optional extra snapshots. Do each state change **by hand**, then run again with a new `-Label`:
   - `with-item`: after you add one test item line (this verifies Payment Type, Received, Balance and Fully paid)
   - `save-menu-open`: after you click the arrow on "Save or share" so the menu is open, without choosing anything (this verifies Print, Save & New, Share, e-Invoice and e-Way Bill)

Offline self-test, which needs no Vyapar:
```powershell
powershell -NoProfile -File E:\vyaparDOC\scripts\VyaparFieldLocator\tests\Test-OfflineFixtures.ps1
```

---

## 4. Control inventory

These results come from the offline runs on the explorer stages (04 = empty form, 08 = form with items, 10 = Save menu open). "Stable (observed)" means the ID was identical in every explorer stage where the form was visible.

### Header, customer, invoice
| Control | Located by | Control type | AutomationId | ID reliability | Patterns (observed) | Status (04 / 08) |
|---|---|---|---|---|---|---|
| Firm / company selector | Name `Select business firm` | Button | — | none | Invoke | NOT-PRESENT / FOUND ¹ |
| Firm dropdown | Name `Open firm selection dropdown` | Button | — | none | ExpandCollapse | NOT-PRESENT / FOUND ¹ |
| Credit/Cash switch | class token `MuiSwitch-input` | CheckBox | — | none | Toggle, Value | FOUND (meaning unverified) |
| Customer (party) | **ID** | Edit | `salePurchasePartyDropdown` | stable | Value (writable), Text | FOUND |
| Customer phone | inside Group `Customer phone number input` | Edit | — | none | Value | FOUND |
| Invoice number | right of label `Invoice Number` | Edit | — | none | Value | FOUND |
| Invoice date | right of label `Invoice Date` | Edit | — | none | Value, ExpandCollapse | FOUND |
| State of supply | **ID** | Edit | `search-box-placeOfSupply` | stable | Value | FOUND |

¹ The firm selector was absent from the empty-form stage (04) but present at 06–08, so it is treated as conditional. The current firm name is reported masked.

### Line items (row N = 0, 1, 2…)
| Column | Located by | Type | AutomationId | Reliability | Patterns |
|---|---|---|---|---|---|
| Table | class token `lineItemTableContainer` | Table | — | none | Grid (rows/cols), Table |
| Item selector | ID | Edit | `salePurchaseItemDropdown{N}` | stable | Value (writable) |
| Quantity | ID | Edit | `qty{N}` | stable | Value (writable) |
| Unit | ID | Edit | `ddUnitInput-0-{N}` | stable ² | Value (read-only) |
| Rate | ID | Edit | `priceUnit{N}` | stable | Value (writable) |
| Discount % | **position** (between rate and discount amount on the same row) | Edit | — | none | Value (writable) |
| Discount amount | ID | Edit | `discountAmount{N}` | stable | Value (writable) |
| Tax % | ID | Edit | `search-box-taxPercent{N}` | stable | Value (writable) |
| Tax amount | ID | Edit | `taxAmount{N}` | stable | Value (read-only), disabled |
| Line amount | ID | Edit | `amount{N}` | stable | Value (writable) |
| Add row | ID | Button | `btn-sale-form-add-row` | stable | Invoke |

² The meaning of the middle `0` is unknown, so the rule accepts any digit there.

Per-row checks: all 9 columns were found in every row (rows 0–1 at stage 04, rows 0–2 at stage 08), all on the same visual row, with no index gaps.

### Totals and payment
| Control | Located by | Type | AutomationId | Patterns | Status (04 / 08) |
|---|---|---|---|---|---|
| Round-off enable | Name `Enable or disable round off…` | CheckBox | — | Toggle (On) | FOUND |
| Round-off amount | Name `Round off amount` | Edit | — | Value | FOUND |
| Total | Name `Total transaction amount` | Edit | — | Value: writable at 04, **read-only and disabled at 08** | FOUND |
| Payment type | Button in the same container as label `Payment Type` | Button | — | ExpandCollapse | NOT-PRESENT / FOUND ³ |
| Received | Name `Received amount` | Edit | — | Value | NOT-PRESENT / FOUND |
| Fully paid | Name `Mark transaction as fully paid` | CheckBox | — | Toggle | NOT-PRESENT / FOUND |
| Balance | Name `Balance amount` | StatusBar | — | none (value read from child Text, masked) | NOT-PRESENT / FOUND |

³ The payment-type Button's Name is the current selection (e.g. "Cash"), so it is located through its label instead.

### Actions (reported only, never operated)
| Control | Located by | Type | AutomationId | Reliability | Patterns | Status |
|---|---|---|---|---|---|---|
| Save | ID, with name check `Save transaction` | Button | `submit` | stable | Invoke | FOUND |
| Save or share (menu button) | Name | Button | `submitSend` (04) / `generateEinvoice` (08) | **state-dependent** | ExpandCollapse | FOUND |
| Print | ID `submitPrint`, MenuItem only | MenuItem | `submitPrint` | stable | Invoke | **UNVERIFIED** unless the menu is open (FOUND at 10) |
| Save & New | ID `submitNew` | MenuItem | `submitNew` | stable | Invoke | UNVERIFIED / FOUND at 10 |
| Share | ID `submitSend`, MenuItem only | MenuItem | `submitSend` | state-dependent | Invoke | UNVERIFIED / FOUND at 10 |
| e-Invoice / e-Way Bill | ID | MenuItem | `generateEinvoice` / `generateEWB` | state-dependent / stable | Invoke | UNVERIFIED / FOUND at 10 |
| Close window (acts as Cancel) | Name `Close transaction window` | Image | — | none | Invoke | FOUND |
| Close tab | Name `Close transaction tab…` | Image | — | none | Invoke | FOUND |
| Transaction settings (never use) | ID | Image | `settingIcon` | stable | Invoke | FOUND |

---

## 5. Automation ID reliability

| Class | IDs | Use as locator? |
|---|---|---|
| **Stable (observed)** | `salePurchasePartyDropdown`, `salePurchaseItemDropdown{N}`, `qty{N}`, `priceUnit{N}`, `discountAmount{N}`, `search-box-taxPercent{N}`, `taxAmount{N}`, `amount{N}`, `ddUnitInput-0-{N}`, `search-box-placeOfSupply`, `btn-sale-form-add-row`, `submit`, `submitPrint`, `submitNew`, `generateEWB`, `settingIcon` | Yes. Always pair with a control-type check, plus a Name check for action buttons. |
| **State-dependent** | `submitSend`: the split button on the empty form, **and** the Share MenuItem. `generateEinvoice`: the split button once items exist, **and** the e-Invoice MenuItem. | **No**, not alone. Use Name plus control type. |
| **Volatile** | `radix-###`, `react-autowhatever-1` (shared by every autosuggest list; ×3–4 per tree), `jss####` / `Mui…-####` class names | Never. |
| **None** | Invoice number/date, discount %, round-off, total, received, payment type, balance, firm selector, phone, Credit/Cash switch, close buttons | Name, label or position rules (§4). These are less robust to layout or wording changes. |

Benign duplicate IDs seen in every tree: `titleInLeftNav` (×5–13), `TXN_TYPE_SALE` (×2: Button + Group). Inside the Save menu, `submitPrint`/`submitNew`/`submitSend` appear twice each (the MenuItem plus an inner Button). The locator restricts these to `MenuItem`. Any other duplicate ID is reported as a problem.

Drift detection: every run saves `locator-result.json`, and the next run of the same mode lists **"AutomationId changed"** and **"Status changed"** for each control. Run it after a Vyapar update to catch renamed IDs.

---

## 6. Validation performed (this PC)

| Check | Result |
|---|---|
| PowerShell 5.1.26100 parser on all 9 `.ps1` files | **0 errors** |
| Forbidden-construct scan (65 patterns, inline and via the package's own gate during the offline runs) | **0 hits** |
| Encoding | all files pure ASCII |
| Offline self-test on explorer stages 03, 04, 05, 06, 08, 10 | **61 / 61 PASS** (results: `output\selftest-20261124-191059\test-results.txt`) |
| Live run against Vyapar | **Not done.** It needs you to run it (§3). |

A bug was found and fixed during testing. In `Get-RowRecords` the row index variable `$N` collided with the node loop variable `$n`, because PowerShell variable names are case-insensitive. It is now `$rowNum`. The first self-test run (12 failures, `output\selftest-20261124-191027`) shows the bug; the second run passes.

---

## 7. Unresolved limitations

1. **Live capture is unexercised.** The process/window discovery and UIA capture code has only been parse-checked. The offline tests use the explorer's recorded trees, which lack live `ValuePattern.Value`, so `ValueState` shows "unknown (offline data)".
2. **Menu-only controls** (Print, Save & New, Share, e-Invoice, e-Way Bill) are `UNVERIFIED` unless you open the Save-or-share menu by hand before running.
3. **Dropdown contents are not inspected:** customer/item suggestions, tax-% options, payment-type options, state list, date picker. They exist only while open. With redaction on, option names are masked and only counts are shown.
4. **Open popups hide the form.** Whenever a MUI menu or popover is open, the form fields vanish from the UIA tree, and the locator reports `FormHiddenByPopup` with fields `UNVERIFIED`.
5. **Rules without IDs depend on layout.** Invoice number/date use label proximity, discount % uses position, and payment type uses label containment. A different resolution, DPI, zoom or column setup (e.g. the discount column removed) could break them. That would show up as MISSING, never as a wrong silent match.
6. **The Credit/Cash switch meaning is unverified**, i.e. which Toggle state is Credit.
7. **The firm selector is conditional.** It was absent from the explorer's empty-form stage, and the reason is unknown.
8. **Popup detection relies on MUI class names** (`MuiPopover`, `MuiMenu-paper`, `react-autosuggest…`). A Vyapar UI rewrite would need new rules.
9. **The close-confirmation dialog** (closing a dirty form) has never been observed. If another dialog is open, the locator reports more than one dialog and scopes to the last one.
10. **Evidence covers only Vyapar 37.1.0 on this PC**, with the window maximized at 1920×1008.
11. **Accessibility side effect.** Reading the tree makes Chromium build its accessibility tree, which can slightly slow the app while the tool runs. Launching the tool also brings the PowerShell window to the front (your action, not the tool's). Vyapar's own focused field is not changed.
12. Reading `ValuePattern.Value` is a read, but it is private data. Values are masked to `empty` / `set (len=N)` by default.

---

## 8. Next step (awaiting your approval)

1. You run the locator live in the test company: `empty-form`, then `with-item` (one line added by hand), then `save-menu-open`. Share the three `summary.txt` files.
2. I review the live results, adjust any rule that misses, and confirm that the IDs match the explorer evidence.
3. Only after that, and with your separate approval, do I start designing Stage 3 (a data-entry prototype in the test company, with verification before any save). Invoice creation has **not** been implemented.
