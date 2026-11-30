# Vyapar 37.1.0 — Automation Feasibility

Audit date: 2026-11-24 · Evidence: `full-audit/ui-trees/*` (32 masked captures), `full-audit/logs/focus-*.csv`, earlier work in `reports/VYAPAR_EXPLORER_RESULTS_ANALYSIS.md` and `reports/VYAPAR_FIELD_LOCATOR_REPORT.md`
Legend: **VERIFIED** · **INFERRED** · **UNVERIFIED** · **UNAVAILABLE**

## 1. Verdict

| Approach | Verdict | Why |
|---|---|---|
| **Windows UI Automation (read / locate / verify)** | **Strong. Use it as the primary channel.** | Almost every screen, form, menu, report list, context menu and most dialogs are exposed, with stable AutomationIds on the key controls (§2). Values can be read back. |
| **Keyboard (shortcuts + typing)** | **Use for navigation and data entry.** | 47 documented shortcuts; 18 navigation/open-form shortcuts verified by execution. A deterministic Tab order was recorded. Autosuggest fields need real keystrokes (INFERRED from React). |
| **UIA ValuePattern.SetValue for entry** | **UNVERIFIED. Do not rely on it until tested.** | React-controlled inputs often ignore programmatic value changes. Never tested (the audit forbids it). Needs a test-company experiment. |
| **Mouse coordinates** | Avoid | The layout depends on resolution, zoom (Settings › Customize Your View 70–130%) and scrolling |
| **OCR / visual** | **Fallback only, for specific gaps** | Needed only for surfaces UIA misses: the POS shortcut dialog, and one occurrence of the "Vyapar" discard dialog (§4) |
| **Direct database access** | **Rejected** | The company `.vyp` is exclusively locked while Vyapar runs (VERIFIED); the schema is private; it would bypass business logic |
| **Remote debugging / DevTools / editing app.asar** | **Rejected** | It modifies or instruments the app; possibly against the terms of use; brittle across updates |
| **Official API** | **UNAVAILABLE** | No API was found in the UI or install files |

## 2. UI Automation findings (VERIFIED)

### 2.1 Tree shape
- There is one top-level window: `VyaparApp.exe`, class `Chrome_WidgetWin_1`, title "VyaparApp". The UIA content lives in `Chrome Legacy Window` › `Document "VyaparApp"`.
- There is also an embedded `Document` with class **`WebView`** that has no size and no children. [I] It is an Electron `<webview>` whose content is not exposed. The POS shortcut dialog and one discard dialog appear to render there.
- Forms (Sale/Purchase/Expense) and dialogs (Add Party, Stock Adjustment, Payment-In, confirmations) are `Window` nodes with class `MuiDialog-paper` inside the main document.
- Menus and popovers render as portals **outside** the form dialog and, while open, **hide the form from the UIA tree** (aria-hidden). Seen in explorer stages 05/09/10.

### 2.2 Stable AutomationIds by area (all VERIFIED in this audit or the explorer run)

| Area | IDs |
|---|---|
| Sidebar | `navHome`, `viewPartiesAccordion`, `viewItems`, `LEFT_NAV_SALE_ACCORDION`, `LEFT_NAV_TXN_TYPE_SALE`, `LEFT_NAV_TXN_TYPE_ESTIMATE`, `LEFT_NAV_TXN_TYPE_PROFORMA`, `LEFT_NAV_TXN_TYPE_CASHIN`, `LEFT_NAV_TXN_TYPE_SALE_ORDER`, `deliveryChallanTab`, `LEFT_NAV_posBilling`, `LEFT_NAV_PURCHASE_ACCORDION`, `LEFT_NAV_GROW_YOUR_BUSINESS_ACCORDION`, `LEFT_NAV_CASH_AND_BANK_ACCORDION`, `reportsTab`, `syncTab`, `LEFT_NAV_UTILITIES_ACCORDION`, `settingsTab`, `plansAndPricing`; Utilities: `importItems`, `setUpMyBusiness`, `accountantAccess`, `barcodeGenerator`, `bulkUpdateItems`, `ImportTally`, `importParties`, `trackYourSalesmen`, `TallyExport`, `exportItems`, `verifyMyData`, **`closeFinancialYear`** |
| Top bar | `TXN_TYPE_SALE`, `TXN_TYPE_PURCHASE`, `addMoreButton` |
| Sale / Purchase / Payment-In forms (**shared IDs**) | `salePurchasePartyDropdown`, `salePurchaseItemDropdown{N}`, `qty{N}`, `ddUnitInput-0-{N}`, `priceUnit{N}`, `discountAmount{N}`, `search-box-taxPercent{N}`, `taxAmount{N}`, `amount{N}`, `search-box-placeOfSupply`, `btn-sale-form-add-row`, `submit` (Save), `submitSend` (Save-or-share **or** Share), `submitPrint`, `submitNew`, `generateEinvoice`, `generateEWB`, `settingIcon`, `upload-bill-cta` (purchase) |
| Expense form | `salePurchasePartyDropdown-expCatergory` (category; typo is Vyapar's), `itc-gst-expense-creation-switch-button` (GST), `qty{N}`, `priceUnit{N}`, `amount{N}`, `submit`, `submitSend` |
| Add Party dialog | `partyName`, `gstin`, `phoneNo`, `gstTypeDropDown`, `search-box-stateDropDown`, `emailId`, tabs `add-edit-party-dialog-tab-0/1/2`, `saveBtn`, `saveAndNewBtn`, `settingBtn`, `close` |
| Add Item panel | `productToServiceToggle`, `itemName`, `itemHSN`, `itemCategory`, `itemCode`, `stockTab`, `itemSalePrice`, `itemSalePriceTax`, `discountOnSalePrice`, `itemDiscountType`, `itemPurchasePrice`, `itemPurchasePriceTax`, `itemTaxRate`, `saveItemBtn`, `saveAndNewItemFormBtn`, `formCloseIcon` |
| Items screen | `item_tab_PRODUCTS/SERVICES/CATEGORY/UNITS`, `firstProductAddBtn`, `moreItemFormBtn`, `searchBox` |
| Stock Adjustment | `itemAdjustmentStockToggle` (Add/Reduce), Save (no ID) |
| Parties screen | `firstPartyAddBtn`, `moreOptionsTrigger`, `importPartiesContainer` |
| Transaction row menu | `edit`, `cancelInvoice`, **`delete`**, `duplicate`, `openPDF`, `preview`, `print`, `printDeliveryChallanpreview`, `rtn`, `receivePayment`, `viewHistory` |
| Reports | section ids (`transactionReportSection`, `partyReportSection`, `gstReportSection`, `itemReportSection`, `businessStatusReportSection`, `taxesReportSection`, `expenseReportSection`, `orderReportSection`, `loanReportSection`); report ids (`SaleReport`, `balancesheet`, `GSTR1Report`, `stockSummaryReportOption`, `lowStockSummaryReportOption`, `stockDetailReportOption`, `itemDetailReportOption`, `bankStatementOption`, …; some reports have no id); `saleInvoice-tableSection-tableHeader-excel/print`; Excel options `checkbox-list-label-<field>` |
| Confirm dialog (MUI style) | `alert-dialog-title`, `alert-dialog-description`, `cnfModalConfirmBtn` (OK, **focused by default**), `cnfModalCancelBtn` |
| Open Anything palette | entries `react-autowhatever-1-section-0-item-<i>` (index-based, so **position-dependent**, not stable) |

**Unreliable or volatile IDs (VERIFIED):**
- `radix-###` (e.g. `radix-313`, `radix-685`), `react-autowhatever-1` (repeated), runtime ids like `id-363408401776350300` (Payment-In date), `id-948337973950149900` (stock-adjustment date), and `jss####`/`Mui…-####` class names.
- `submitSend` / `generateEinvoice` change meaning with form state.

### 2.3 Patterns
| Need | Pattern support (VERIFIED) |
|---|---|
| Read field values | ValuePattern on all `Edit`s. Chromium also mirrors the current value into `Name` for many inputs. |
| Buttons / menu items / row actions | InvokePattern |
| Dropdowns, accordions, split buttons | ExpandCollapsePattern (state readable) |
| Checkboxes / switches | TogglePattern (state readable). Settings checkboxes have **no accessible name**; their labels are sibling Text nodes. |
| Lists, suggestions, palette, report list | ListItem with Invoke + SelectionItem (palette/suggestions); report items have ScrollItem only and need a click/keyboard (INFERRED) |
| Grids | `Table`/`DataGrid` with Grid + Table; cells are `DataItem` with GridItem/TableItem/SelectionItem |
| Tabs | `TabItem` with SelectionItem (Add Party) or `ListItem` + Invoke (Items tabs) |

### 2.4 Can dropdown suggestions be read?
**VERIFIED yes.** Customer suggestions appear as `ListItem`s under `react-autosuggest__suggestions-container` (explorer stage 06). The palette lists all 120 entries. Item suggestions were not captured open (UNVERIFIED).

### 2.5 Can menus and dialogs be detected?
- **MUI dialogs, menus and popovers:** VERIFIED yes (class `MuiDialog-paper`, `MuiPopover-root`, `MuiMenu-paper`, `action-menu`).
- **The "Vyapar"-titled discard dialog** (class `dialog-button`, buttons `Ok`/`Cancel`, no IDs): **inconsistent**. It was **missing from two captures** when triggered via menu bar › Shortcuts, but **present** when triggered by Esc in Payment-In and by × in Add Item. Automation must therefore also detect it visually (screenshot/OCR of the centred dialog) or by its blocking effect.
- **POS Keyboard Shortcuts dialog:** **not exposed** (visual only).
- **Native Windows "Save Excel Sheet" dialog:** a standard common dialog (VERIFIED visually; UIA support is standard for common dialogs, INFERRED).
- **Toasts** ("Success – Downloaded Successfully"): visible on screen; UIA exposure UNVERIFIED.
- **Onboarding coach-marks** (e.g. "Upload Purchase Bill … Got It!"): exposed as buttons. They overlay forms and may intercept clicks.

## 3. Keyboard automation feasibility
- **Navigation:** VERIFIED and reliable through SHIFT/ALT shortcuts and the CTRL+F palette (see `VYAPAR_KEYBOARD_SHORTCUTS.md`).
- **Data entry:** the Tab order is deterministic and starts at Customer (VERIFIED). [I] Typing into autosuggest fields then picking a suggestion with arrows + Enter is the natural path. Enter inside autosuggest is UNVERIFIED and must be confirmed in a test company, because Enter elsewhere can confirm dialogs.
- **Focus traps:** focus can leave Vyapar (it moved to another window during the audit). Every keystroke batch must first confirm through UIA that Vyapar is foreground and the expected element has focus.
- **Conflicts:** SHIFT+letter navigation vs typing capitals is UNVERIFIED. SHIFT+P opened an extra Add Party dialog.

## 4. Fields that UIA cannot settle without interaction (UNVERIFIED)
- Whether SetValue updates React state and recomputes totals.
- The item and tax-% suggestion lists while open.
- Validation messages (empty customer, zero qty, negative stock prompt "Show Low Stock Dialog" = ON).
- What happens after Save: the invoice preview ("Do not Show Invoice Preview" = OFF), the automatic SMS/WhatsApp to the party (Transaction Message settings ON), print dialogs.
- Behaviour of the duplicate-invoice-number warning, date-picker keyboard input, and the multi-firm switch inside a form.

## 5. Safety-relevant configuration observed (Settings, read-only)
| Setting | State | Impact on automation |
|---|---|---|
| Transaction Message › Send Message to Party (Sales, Purchase, Returns, Payment In/Out, Sale Order, Cancelled Invoice) | **ON** | A save may **message the customer automatically**. Highest-impact side effect. |
| Do not Show Invoice Preview | OFF | A preview appears after saving; automation must handle or close it |
| Block New Items / Parties from Txn Form | **OFF** | Typing an unknown name could **create a new party or item** at save. Recommend turning these ON for deployment (needs owner approval). |
| Stop Sale on Negative Stock | OFF | Sales can drive stock negative (the sample item is at −10) |
| Multi Firm | ON (2 firms) | Every transaction must verify the selected firm |
| Audit Trail | ON | Good: Vyapar keeps its own change history (`viewHistory`) |
| Cash Sale by default | OFF | New sales default to Credit |
| Enable Passcode / Passcode for edit/delete | OFF | No app-level protection against accidental edits or deletes |
| Auto Backup | OFF | Recommend backup before any automation trial |

## 6. Recommended technical stack
- **Language/runtime:** Windows PowerShell 5.1 + .NET UIAutomationClient (proven in this project), or C#/.NET for production. The UIA wrapper should expose **read** functions and a **separately gated** input module.
- **Locator layer:** extend `scripts/VyaparFieldLocator`, whose rules already pass 61/61 offline. Add the Purchase/Expense/Payment-In/Party/Item IDs from §2.2 and dialog detection from §2.5.
- **Input layer (future, gated):** SendInput keystrokes only into a UIA-verified focused element of the verified VyaparApp window. Hard deny-list: `submit`, `submitSend`, `submitPrint`, `submitNew`, `generateEinvoice`, `generateEWB`, `delete`, `cancelInvoice`, `closeFinancialYear`, `settingIcon`, `settingsTab`, plus CTRL+S/N/P/R/E/I.
- **Verification layer:** after every field, re-read it (Name/Value). Before handing over, read all line amounts, tax and Total, and compare with the assistant's own calculation.
- **Visual fallback:** a small screenshot-based detector for the "Vyapar" discard dialog and unexpected overlays.
