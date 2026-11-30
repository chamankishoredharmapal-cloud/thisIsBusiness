# Vyapar Desktop 37.1.0 — Keyboard Shortcut Reference

Audit date: 2026-11-24 · Machine: development/test PC · Vyapar 37.1.0 (Electron 42.8.1 x64) · test company (trial)
Evidence: `full-audit/evidence/shortcuts-official-sheet.json`, `shortcuts-pos-sheet.json`, `ui-trees/02-shortcuts-reference`, `logs/focus-sale-form-tab-order.csv`

## How these were found

| Source | Status |
|---|---|
| **In-app Shortcuts sheet** (menu bar **Shortcuts › Shortcuts**) | VERIFIED as documentation. Captured through UI Automation: 43 entries in three groups: *Actions* (ALT), *Navigation* (SHIFT), *Activities* (CTRL). |
| **In-app POS Keyboard Shortcuts** (menu bar **Shortcuts › POS Shortcuts**) | VERIFIED as documentation, read from screen. The dialog is **not exposed to UI Automation**. 26 entries. |
| Tooltips (UIA `HelpText`) | VERIFIED: `Esc` on "Close transaction tab", `Ctrl + T` on "Open new transaction tab", `F8` in "Notifications (F8)" |
| Executing shortcuts | Only navigation shortcuts and "open a blank form" shortcuts were executed, each on a screen with no unsaved data. **No save, print, share, e-invoice or e-way-bill shortcut was pressed.** |
| Vyapar's online help pages | Not consulted in this audit. The in-app sheet is treated as authoritative for 37.1.0. |

Status meanings: **VERIFIED (executed)**: pressed and the result observed. **UNVERIFIED**: documented by Vyapar but not pressed here, so its behaviour is not confirmed.

### Important context rules (read before automating)
1. ALT and SHIFT shortcuts were executed only after clicking an empty area, i.e. **with no text field focused**. [?] What SHIFT+letter does while a text field has focus is **UNVERIFIED**. It may type a capital letter or it may navigate. Automation that types capitals (customer names) must make sure focus is inside the intended Edit first. A stray SHIFT+P while focus is lost would navigate away, possibly with a discard prompt.
2. **SHIFT+P** navigated to Parties **and also opened an "Add Party" dialog**. The cause was not determined. Treat SHIFT+P as having a side effect.
3. Function keys **F1–F12 are POS-only** according to the in-app sheets. Only F8 also appears in the main window's tooltip ("Notifications (F8)"), while the sheet lists Notifications as **SHIFT+4**. Both are UNVERIFIED.
4. The CTRL "Activities" group (Save, Save & New, Save & Print, Save & Preview, Generate e-Way Bill, Generate e-Invoice) acts on the **open transaction**. With current settings, a save can trigger **automatic SMS/WhatsApp messages to the party** (Settings › Transaction Message: Sales/Purchase/Payment messages are ON). These must never be sent by automation without explicit human approval.

## 1. Main window — official in-app sheet (43)

| Shortcut | Action | Screen/context | Verified or unverified | Risk |
|---|---|---|---|---|
| ALT+J | Party to Party Transfer | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+S | Sale | Global (main window, no text field focused) (Actions) | VERIFIED (executed): opened new blank Sale tab, focus in Customer; invoice no. not consumed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+P | Purchase | Global (main window, no text field focused) (Actions) | VERIFIED (executed): opened new blank Purchase tab (with Upload Bill coach-mark) | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+I | Payment-In | Global (main window, no text field focused) (Actions) | VERIFIED (executed): opened blank Payment-In modal | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+O | Payment-Out | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+E | Expense | Global (main window, no text field focused) (Actions) | VERIFIED (executed): opened blank Expense tab | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+N | Add Party | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+A | Add Item | Global (main window, no text field focused) (Actions) | VERIFIED (executed): opened blank Add Item panel | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+F | Sale Order | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+G | Purchase Order | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+D | Delivery Challan | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+M | Estimate | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+K | Proforma Invoice | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+R | Cr. Note/Sale Return | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+L | Dr. Note/Purchase Return | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+B | Add Bank Account | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| ALT+Z | POS Billing | Global (main window, no text field focused) (Actions) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens a new blank form (does not save by itself) |
| SHIFT+K | Proforma Invoice | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Proforma Invoice list | LOW - navigation / UI only |
| SHIFT+H | Home | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Home dashboard | LOW - navigation / UI only |
| SHIFT+P | Parties | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Parties > Party Details; an Add Party dialog ALSO opened (cause not determined) | LOW - navigation / UI only |
| SHIFT+I | Items | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Items (Products tab) | LOW - navigation / UI only |
| SHIFT+R | Reports | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Reports | LOW - navigation / UI only |
| SHIFT+B | Bank Accounts | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Cash & Bank > Bank Accounts | LOW - navigation / UI only |
| SHIFT+C | Cash In Hand | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Cash In Hand | LOW - navigation / UI only |
| SHIFT+E | Expenses | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Expenses list | LOW - navigation / UI only |
| SHIFT+O | Orders | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Sale Orders (tabs Sale Orders / Online Orders) | LOW - navigation / UI only |
| SHIFT+S | Estimate/Quotations | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Estimate/Quotation list | LOW - navigation / UI only |
| SHIFT+U | Cheques | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Cheques | LOW - navigation / UI only |
| SHIFT+1 | Settings | Global (main window, no text field focused) (Navigation) | VERIFIED (executed): opened Settings (General) | LOW - navigation / UI only |
| SHIFT+4 | Notifications | Global (main window, no text field focused) (Navigation) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | LOW - navigation / UI only |
| SHIFT+2 | View Print Center | Global (main window, no text field focused) (Navigation) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | MEDIUM - opens print centre (no print by itself; unverified) |
| SHIFT+3 | Calculator | Global (main window, no text field focused) (Navigation) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | LOW - navigation / UI only |
| CTRL+Y | Privacy | Transaction form / tab bar (Activities) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | UNKNOWN - effect not observed |
| CTRL+S | Save | Transaction form / tab bar (Activities) | UNVERIFIED - documented, deliberately NOT executed (would save/print/send) | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+N | Save & New | Transaction form / tab bar (Activities) | UNVERIFIED - documented, deliberately NOT executed (would save/print/send) | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+P | Save & Print | Transaction form / tab bar (Activities) | UNVERIFIED - documented, deliberately NOT executed (would save/print/send) | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+R | Save & Preview | Transaction form / tab bar (Activities) | UNVERIFIED - documented, deliberately NOT executed (would save/print/send) | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+E | Generate Eway Bill | Transaction form / tab bar (Activities) | UNVERIFIED - documented, deliberately NOT executed (would save/print/send) | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+I | Generate e-Invoice | Transaction form / tab bar (Activities) | UNVERIFIED - documented, deliberately NOT executed (would save/print/send) | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+T | Open New Tab | Transaction form / tab bar (Activities) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | LOW - navigation / UI only |
| CTRL+W | Close Current Tab | Transaction form / tab bar (Activities) | VERIFIED (executed, blank forms only): shows "Close <Type> - Current changes will be discarded" (Cancel/OK) | HIGH - discards/removes data in the open form |
| CTRL+TAB | Open Next Tab | Transaction form / tab bar (Activities) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | LOW - navigation / UI only |
| CTRL+SHIFT+TAB | Open Previous Tab | Transaction form / tab bar (Activities) | UNVERIFIED - documented in in-app Shortcuts sheet, not executed | LOW - navigation / UI only |

## 2. Keys observed outside the sheet

| Shortcut | Action | Screen/context | Verified or unverified | Risk |
|---|---|---|---|---|
| CTRL+F | Open Anything palette ("Open anything like invoices, reports…") | Main window (also on the Home/graph screen) | VERIFIED (executed). Lists 120 destinations. Typing filters them, arrow keys move, Enter (↵ hint) opens. In this setup it found **pages only**: an item name and an invoice number returned no match. | LOW, but Enter opens the highlighted entry, which may be an "Add …" form |
| ESC | Close transaction tab (tooltip on the tab's ×) | Sale/Purchase/Expense tab | VERIFIED (executed on a blank Sale form): shows the "Close Sale – Current changes will be discarded. Do you wish to continue?" dialog. OK has focus. | HIGH: pressing Enter afterwards discards the form |
| ESC | Close Payment-In modal | Payment-In dialog | VERIFIED (executed on a blank form): shows the "Vyapar – Current changes will be discarded. Do you want to continue?" dialog (Ok / Cancel) | HIGH |
| ESC | Close Add Item panel | Add Item panel | VERIFIED: **no effect**. Esc did not close Add Item, which needed its × button. | — |
| ESC | Close a menu, dropdown or palette | Menus, period filter, Open Anything | VERIFIED: closes without choosing | LOW |
| TAB / SHIFT+TAB | Next / previous field | Transaction forms | TAB VERIFIED (§3). SHIFT+TAB UNVERIFIED. | LOW (focusing the customer/item field may open its suggestion list) |
| ENTER | Confirm / open | Palette, dialogs | Palette: shown by the ↵ hint (UNVERIFIED in forms). In discard dialogs OK has focus, so **Enter = discard** (INFERRED). | HIGH in dialogs |
| Arrow keys | Move in the palette or suggestion lists | Palette | UNVERIFIED in forms | LOW |
| CTRL+T | Open new transaction tab | Transaction tab bar (tooltip "Ctrl + T") | UNVERIFIED (not executed) | LOW |
| F8 | Notifications | Main window (tooltip) | UNVERIFIED | LOW |

## 3. Tab order — New Sale Invoice (VERIFIED)

Source: `logs/focus-sale-form-tab-order.csv`. ALT+S opened the form, then TAB was pressed 30 times while a read-only focus logger recorded UIA `FocusedElement`.

| # | Focus (AutomationId / name) |
|---|---|
| 1 | Customer search `salePurchasePartyDropdown` (initial focus after ALT+S) |
| 2 | Phone No. (no ID) |
| 3 | Invoice Number (no ID) |
| 4 | Invoice Date (no ID, placeholder DD/MM/YYYY) |
| 5 | State of supply `search-box-placeOfSupply` |
| 6 | Row 0: `salePurchaseItemDropdown0` → `qty0` → `ddUnitInput-0-0` → `priceUnit0` (focus event fires twice) → Discount % (no ID) → `discountAmount0` → `search-box-taxPercent0` → `amount0` |
| 7 | Row 1: the same sequence with suffix 1 |
| 8 | `btn-sale-form-add-row` → "Add terms and conditions" → Description textarea (appears on focus) → "Add image" → "Add document" → Round-off checkbox |
| — | Stopped before Round-off amount / Total / Share / Save on purpose |

Observations: the Credit/Cash switch and the firm selector are **not** in this Tab sequence before the Customer field, because the form opens with focus already on Customer. Tab moves straight from the last item row to the footer and does **not** add a new row (VERIFIED for 2 rows).

## 4. Vyapar POS — official POS sheet (26, POS window not opened)

| Shortcut | Action | Screen/context | Verified or unverified | Risk |
|---|---|---|---|---|
| F2 | Change Quantity | Vyapar POS window (Item Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F3 | Change Discount | Vyapar POS window (Item Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F4 | Remove Item | Vyapar POS window (Item Actions) | UNVERIFIED - documented in POS sheet, POS not opened | HIGH - discards/removes data in the open form |
| F5 | Change Price | Vyapar POS window (Item Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F6 | Change Unit | Vyapar POS window (Item Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F1 | Go to item search | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F11 | Go to customer search | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| CTRL+T | Open New Tab | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| CTRL+W | Cancel & Close | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | HIGH - discards/removes data in the open form |
| CTRL+TAB | Open Right Tab | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| CTRL+SHIFT+TAB | Open Left Tab | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| CTRL+1 | Go to first row of item table | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| CTRL+9 | Go to last row of item table | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| ALT+Z | Open/Maximise/Minimise PoS Window | Vyapar POS window (Navigation) | UNVERIFIED - documented in POS sheet, POS not opened | MEDIUM - opens a new blank form (does not save by itself) |
| F7 | Apply Bill Tax | Vyapar POS window (Transaction Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F8 | Apply Additional Charges | Vyapar POS window (Transaction Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F9 | Apply Bill Discount | Vyapar POS window (Transaction Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F10 | Redeem Loyalty Points | Vyapar POS window (Transaction Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| F12 | Remarks | Vyapar POS window (Transaction Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| CTRL+R | Reset Tab | Vyapar POS window (Transaction Actions) | UNVERIFIED - documented in POS sheet, POS not opened | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+F | Open full breakup | Vyapar POS window (Transaction Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| CTRL+M | Other/Credit Payments | Vyapar POS window (Payment Actions) | UNVERIFIED - documented in POS sheet, POS not opened | LOW - navigation / UI only |
| CTRL+P | Save & Print Bill | Vyapar POS window (Save Actions) | UNVERIFIED - documented in POS sheet, POS not opened | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+N | Save & New Bill | Vyapar POS window (Save Actions) | UNVERIFIED - documented in POS sheet, POS not opened | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+S | Save Bill | Vyapar POS window (Save Actions) | UNVERIFIED - documented in POS sheet, POS not opened | CRITICAL - saves/prints/sends; automation must never press it without explicit human approval |
| CTRL+D | Add Customer | Vyapar POS window (Other Actions) | UNVERIFIED - documented in POS sheet, POS not opened | MEDIUM - opens a new blank form (does not save by itself) |

## 5. Recommended use by the voice assistant

| Use | Shortcuts |
|---|---|
| Safe navigation (verified) | SHIFT+H, SHIFT+I, SHIFT+R, SHIFT+B, SHIFT+C, SHIFT+E, SHIFT+O, SHIFT+S, SHIFT+U, SHIFT+K, SHIFT+1, CTRL+F + type + verify the highlighted ListItem by UIA before Enter |
| Use with care | SHIFT+P (opens Add Party as a side effect); ALT+S / ALT+P / ALT+I / ALT+E / ALT+A open blank forms. Always confirm the new tab or dialog title through UIA afterwards. |
| Never automated | CTRL+S, CTRL+N, CTRL+P, CTRL+R, CTRL+E, CTRL+I, and Enter while a confirm dialog is open. These are left to a human after the preview. |
| Avoid | CTRL+W / ESC on a form with data: they discard after one confirmation. Unknown keys: CTRL+Y (Privacy), SHIFT+2/3/4. |
