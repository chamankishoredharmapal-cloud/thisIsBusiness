# Vyapar 37.1.0 — Workflow Reference

Audit date: 2026-11-24. Every workflow was walked **up to, but never including,** any save, submit, print, share or delete. Steps past that point are marked UNVERIFIED.
Legend: **[V]** verified · **[I]** inferred · **[U]** unverified (not safely testable) · IDs refer to UIA AutomationIds

---

## W1. Create Sale Invoice

| # | Step | How (verified path) | Field / ID | Notes |
|---|---|---|---|---|
| 1 | Open a new sale | **ALT+S** [V], or top bar **+ Add Sale** (`TXN_TYPE_SALE`) [V], or Sale › Sale Invoices › Add Sale [V] | — | Opens tab "Sale #1"; focus lands in Customer [V]. The invoice number is not consumed by opening [V]. |
| 2 | Check transaction type | header text "Sale"; **Credit/Cash** switch | CheckBox `MuiSwitch-input` (no ID) | The default is **Credit** because "Cash Sale by default" is OFF [V]. Which switch state means Cash is UNVERIFIED (CheckBox is unlabelled). |
| 3 | Select company/firm | "Select business firm" button + "Open firm selection dropdown" (ExpandCollapse) | name-based | 2 firms exist, with one as DEFAULT [V]. The firm menu items are `MenuItem`s [V]. **The firm selector was absent from one explorer snapshot** [V], so its presence must be checked. |
| 4 | Select customer | type into `salePurchasePartyDropdown`, pick from the suggestions (`ListItem`s under `react-autosuggest__suggestions-container`) | `salePurchasePartyDropdown` | Suggestions are readable [V]. Picking by Enter/arrow is [U]. **Block New Parties from Txn Form = OFF**, so an unmatched name may create a party at save [I]. |
| 5 | Phone (optional) | Tab | Edit in "Customer phone number input" | [V] |
| 6 | Invoice number / date | Tab to Invoice Number, then Invoice Date (DD/MM/YYYY, date picker) | no IDs | The number is pre-filled with the next number (2) [V]. Overwriting the number and duplicate warnings are [U]. |
| 7 | State of supply | `search-box-placeOfSupply` | | GST Place of Supply is ON [V] |
| 8 | Add item | type into `salePurchaseItemDropdown0`, pick a suggestion | | Item suggestion list [U]. Block New Items = OFF, so there is a risk of creating an item [I]. |
| 9 | Qty, unit, rate | `qty0`, `ddUnitInput-0-0` (read-only unit), `priceUnit0`; header toggle "price with/without tax" | | Item-wise discount and tax are ON. Low-stock dialog ON may pop up [I/U]. |
| 10 | Discount | Discount % (no ID, position-based), `discountAmount0` | | |
| 11 | Tax | `search-box-taxPercent0` (dropdown); `taxAmount0` is computed and read-only | | Tax options [U] |
| 12 | Verify totals | read `amount{N}`, Round-off checkbox (ON) + "Round off amount", **"Total transaction amount"** | | Total becomes read-only/disabled once items exist [V] |
| 13 | Payment type / received | "Payment Type" button (Cash by default), "Received amount", "Mark transaction as fully paid", "Balance amount" | name-based | These appear only after an item line exists [V] |
| 14 | Save | **Save** `submit` / CTRL+S | | **[U] never executed.** Expected side effects per settings: invoice preview, **automatic message to the party**, audit-trail entry. |
| 15 | Save & New / Print / Share / e-Invoice / e-Way bill | "Save or share" ▾ menu: `submitNew`, `submitPrint`, `submitSend`, `generateEinvoice`, `generateEWB`; CTRL+N/P/R/I/E | | **[U] never executed** |
| — | Abandon | **Esc** or **CTRL+W** or tab × → dialog "Close Sale – Current changes will be discarded" → OK (`cnfModalConfirmBtn`, focused) [V] | | Enter would confirm the discard |

Failure points:
- an autosuggest picks the wrong party or item;
- a new party or item is created implicitly;
- the wrong firm is selected;
- the low-stock dialog or onboarding coach-marks steal focus;
- a popup hides the form from UIA;
- focus leaves Vyapar;
- an auto-message is sent on save;
- the post-save preview blocks the next step.

## W2. Create Purchase Bill
Same engine and the **same IDs** as Sale [V], with these differences:
- Open with **ALT+P** [V] or **+ Add Purchase** (`TXN_TYPE_PURCHASE`) [V].
- The field is labelled **Party** instead of Customer, the **Bill Number is empty** (not auto-numbered) [V], and State of supply is pre-filled with the firm's state [V].
- The **Payment Type** selector is shown immediately [V].
- The coach-mark "Upload Purchase Bill … Got It!" overlays the form [V]. An OCR bill upload (`upload-bill-cta`) exists [V].
- Close with CTRL+W → "Close Purchase" dialog [V]. Save [U].

## W3. Payment-In (receive payment)
1. Open with **ALT+I** [V]; Sale › Payment-In; or the transaction row menu › **Receive payment** (`receivePayment`) [V, not clicked]. It opens as a **modal dialog** [V].
2. Firm selector [V] → Party `salePurchasePartyDropdown` [V] → Payment Type ("Cash", + Add Payment type) [V] → Description / image [V] → Receipt No (pre-filled 1, no ID) [V] → Date (runtime ID, unreliable) [V] → **Received** amount (no ID) [V].
3. Save `submit` / Share `submitSend` [U].
4. Esc → "Vyapar – Current changes will be discarded" (Ok/Cancel) [V].

Setting "Link Payments to Invoices" is OFF [V], so payments are not allocated to specific invoices [I].

## W4. Payment-Out (pay supplier)
Open with ALT+O [U, documented]; Purchase & Expense › Payment-Out [V present]. A form mirroring Payment-In is [I].

## W5. Record Expense
1. **ALT+E** [V] or Purchase & Expense › Expenses › Add Expenses. It opens as tab "Expense #1" [V].
2. GST switch `itc-gst-expense-creation-switch-button` [V] → **Expense Category\*** `salePurchasePartyDropdown-expCatergory` [V] → Expense No / Date [V] → item rows (`salePurchaseItemDropdown{N}`, `qty{N}`, `priceUnit{N}`, `amount{N}`) [V] → Payment Type [V] → Round off / Total [V].
3. Save [U]. CTRL+W → "Close Expense" dialog [V].

## W6. Customer / supplier lookup (read-only)
1. **SHIFT+P** [V] opens Parties › Party Details. **Side effect: an Add Party dialog opened**; close it with × (`close`) [V].
2. "Search Party Name" box; the party list (grid) shows name + amount (receivable/payable) [V].
3. Select a party; the right pane shows its transactions grid (Type, Number, Date, Total, Balance) with Search, Print and **Export transactions to Excel** [V].
4. ⋮ menu (`moreOptionsTrigger`): Import from Excel / Phone / Google Contacts, **Party Statement (Report)**, **All Parties (Report)** [V].
5. Outstanding: the Home "Total Receivable / Total Payable" cards [V]; Reports › Party Statement / All parties [V present].

## W7. Stock lookup (read-only)
1. **SHIFT+I** [V] opens Items (tabs PRODUCTS/SERVICES/CATEGORY/UNITS, ids `item_tab_*`) [V].
2. The item list shows name + quantity. The detail pane shows Sale Price, Purchase Price, **Stock Quantity**, Stock Value and a transactions grid [V].
3. Negative stock is possible (Sample Item = −10) [V].
4. Reports: Stock summary, Low Stock Summary, Stock Detail, Item Detail [V present].
5. Category tab: "Items not in any Category" with **Move To This Category** [V]. Units tab: 22+ default units with conversions [V].

## W8. Add party / add item (inspection only, never saved)
- **Add Party** (Parties › + Add Party, or ALT+N [U]): Party Name\*, GSTIN, Phone; tabs GST & Address (GST type, State, Email, Billing/Shipping address), Credit & Balance, Additional Fields; Save / Save & New [V].
- **Add Item** (ALT+A [V]): Product/Service switch, Item Name\*, HSN, Unit, Category, Item Code (+Assign Code), image; **Pricing** tab (Sale Price ± tax, discount, Wholesale price, Purchase Price, Tax Rate) and **Stock** tab (Opening Quantity, At Price, As Of Date, Min Stock To Maintain, Location); Save / Save & New are **disabled until required fields are filled** [V]. **Esc does not close Add Item**; × asks "Vyapar – Current changes will be discarded" [V].

## W9. Stock adjustment (inspection only)
Items › select item › **ADJUST ITEM** opens the "Stock Adjustment" modal [V]:
- Add Stock / Reduce Stock switch (`itemAdjustmentStockToggle`), Item Name, Adjustment Date, Total Qty, At Price, Details, Save [V].
- Save [U]. Stock transfer between godowns is disabled in settings [V].

## W10. Run a report and export
1. **SHIFT+R** [V] or CTRL+F › report name [V].
2. Click the report in the left list (45 reports) [V].
3. Filters: Period ComboBox (Today … Custom), From/To dates, Firm ComboBox [V for Sale].
4. Read the grid through UIA, or click the Excel icon → Select Report Options → Generate Report → Windows "Save Excel Sheet" → Save [V]. Vyapar then opens File Explorer [V].
5. Print icon [U].

## W11. Edit / view an existing sale (inspection only)
Parties or Sale list › row ⋮ menu [V]:
- `edit` View/Edit, `cancelInvoice`, **`delete`**, `duplicate`, `openPDF`, `preview`, `print`, `printDeliveryChallanpreview`, `rtn` Convert To Return, `receivePayment`, `viewHistory`.

Nothing was clicked. **View/Edit opens the invoice in edit mode [I]**, so any change plus Save alters a posted invoice; the Audit Trail records this [I].

## W12. Navigation / search
- **CTRL+F** "Open Anything" [V] lists 120 destinations (pages, "Add X" forms, all reports, settings sections, Change/Rename Company). It finds **pages only**, not items, parties or invoice numbers, in this configuration [V].
- Top "Search Transactions" box [V present, not used].

## W13. Company switching (inspection only)
Menu bar **Company › Change Company / Rename Company Name** [V]. Firms within the company: Settings › General › Multi Firm (2 firms, one DEFAULT) and the firm selector on forms [V]. Change Company was not clicked [U].
