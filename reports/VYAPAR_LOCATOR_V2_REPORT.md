# Vyapar Locator v2 — Report (Stage 3)

Date: 2026-11-24 · Package: `E:\vyaparDOC\scripts\VyaparFieldLocatorV2\` (v2.0.0) · Target: Vyapar 37.1.0 (Electron 42.8.1)
Reference: `full-audit/reports/*` (Stage-2 audit). The original `VyaparExplorer` and `VyaparFieldLocator` are **unchanged**; this was verified by file timestamps.

**This stage is entirely read-only.** The tool never clicks, types, sets values, moves focus, expands, selects, presses shortcuts, saves, prints, imports or exports. This was enforced by a 65-pattern safety gate that runs before every execution.

## 1. Results at a glance

| Item | Result |
|---|---|
| PowerShell 5.1 parse-only check (12 scripts) | **0 errors** |
| Safety scan (65 forbidden patterns) | **0 hits**; the gate runs at the start of every execution |
| Offline regression suite (`tests\Test-OfflineV2.ps1`) | **226 / 226 pass**: 22 tree fixtures + 47 screenshots + 4 combined UIA+visual cases |
| Modules with evidence (7) | **all READY** on their fixtures (Sale, Purchase, Payment-In, Expense, Add Party, Add Item, Stock Adjustment) |
| Payment-Out | **No evidence.** Rules are INFERRED from Payment-In; the only test is that Payment-In is not misread as Payment-Out. |
| Live run (this PC) | **Ran twice, read-only.** (1) Windows session locked: web content not exposed, so v2 now says **STOP** instead of a false "no form". (2) Session unlocked: 337 nodes, Vyapar in front, in-memory visual check ran; Home screen, **NO-MODULE**, no dialogs. **No form was opened live**, because that requires clicks or shortcuts, which this stage forbids. |

### Live-verified vs offline-only
| Capability | Live-verified | Offline-only |
|---|---|---|
| Process discovery, main-window selection, window inventory, helper-process exclusion | ✅ (the helper Chromium was **not running** this time; exclusion was verified in Stage 2) | — |
| Foreground detection (UIA focused element → process) | ✅ both "not in front" and "in front" | — |
| Visual fallback, live window capture (in memory, not saved) | ✅ ran once (Home: dim 0.007, no dialog) | detectors calibrated and tested on 47 audit screenshots |
| Empty-web-content guard | ✅ triggered by the real locked-session tree (now a fixture) | — |
| Module detection and field location for all 8 forms | ❌ no form was open live | ✅ 7 modules on captured trees; Payment-Out untested |
| Dialog / menu / suggestion / coach-mark / palette / settings detection | ❌ | ✅ on captured trees |
| Values (`ValuePattern.Value`, masked) | ❌ none open live | ❌ saved trees contain no values; offline value state shows as "unknown (offline data)" |

## 2. How v2 works

```
Run-LocatorV2.ps1
  safety gate ─► Target.ps1 (VyaparApp.exe only; inventory of every Vyapar/helper window; foreground check)
             ─► Capture.ps1 (read-only UIA tree incl. HelpText, pattern PROPERTIES, masked values)
             ─► Dialogs.ps1: containers (MuiDialog, Radix overlay, shell window, Add-Item side panel)
                             module identification by SIGNATURE (form title + mandatory IDs, per container)
                             overlays: MUI confirm, Vyapar shell confirm, menus/popovers/context menus,
                                       autosuggest lists, coach-marks, palette, report options, settings, UNKNOWN dialogs
             ─► Engine.ps1: per-field rules (Id > Name > label-right > label-inside > container > group),
                            every rule must give exactly one match (else AMBIGUOUS = STOP),
                            safety class → action policy, unclassified actionable controls → DENY,
                            line-item rows (index gaps, row alignment)
             ─► Visual.ps1: dimmed-overlay + Vyapar-shell-dialog detectors (only when Vyapar is in front)
             ─► decision list + verdict: READY (read-only verification) / INCOMPLETE / BLOCKED / STOP / NO-MODULE
```

Key design rules (as required):
- **An AutomationId never makes a control safe.** Every control carries a *safety class* and an *action policy*:
  - `entry` / `selector` / `toggle` → **FUTURE-INPUT-CANDIDATE (approval needed)**
  - `display` / `structure` → READ-ONLY
  - `navigation` → NAVIGATION-ONLY
  - `commit` (Save, Save & New, Print, Share, e-Invoice, e-Way Bill, Save billing address), `discard` (close/Esc), `settings` (gear icons, remove discount column), `external` (file pickers, OCR upload), `onboarding` (Got It!) → **DENY**
  - **every actionable control that no rule explains → DENY (unclassified)**, listed per module
- **Ambiguity stops.** More than one match → `AMBIGUOUS` → module verdict STOP. An ID whose name doesn't match the expected label → `MISMATCH` → STOP.
- **Blocking overlays stop.** Any confirm dialog, menu, palette, settings screen or unknown dialog rendered after the form marks the form `BLOCKED` and sets the overall verdict to STOP.
- **Visual fallback.** A dimmed overlay with no UIA dialog → STOP. A Vyapar-shell confirm dialog seen visually but absent from UIA → STOP.
- **Masking.** All names and values are masked except known Vyapar UI labels. Firm names, party names and amounts never appear in output. A test confirms the firm names are masked.

## 3. Detected controls by module (offline evidence)

Fixture source: **EX** = VyaparExplorer run (unmasked names), **FA** = full-audit masked trees. Rows are shown for row 0 only; every other row is checked identically. Menu-only items (Print, Save & New, Share, e-Invoice, e-Way Bill) appear as UNVERIFIED because the Save-or-share menu was closed in these captures.

### Sale — fixture EX 08 (sale with items): module verdict **READY (read-only verification)**, found 56/61, unclassified actionables 10

| Key | Status | Safety → policy | Type | AutomationId (reliability) | Patterns / state | Located by |
|---|---|---|---|---|---|---|
| formTab | FOUND | display → READ-ONLY | Text | — | Text | Name ~ ^[A-Za-z /-]+ #\d+$ [Text] |
| firmSelector | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Select business firm$ [Button] |
| firmDropdown | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | ExpandCollapse(Collapsed) | Name ~ ^Open firm selection dropdown$ [Button] |
| newTab | FOUND | navigation → NAVIGATION-ONLY | Button | — | Invoke | Name ~ ^Open new transaction tab$ [Button] |
| closeTab | FOUND | discard → DENY | Image | — | Invoke | Name ~ ^Close transaction tab [Image/Button] |
| closeWindow | FOUND | discard → DENY | Image | — | Invoke | Name ~ ^Close transaction window$ [Image/Button] |
| txnSettings | FOUND | settings → DENY | Image | `settingIcon` (stable (observed in audit)) | Invoke | AutomationId = settingIcon [Image/Button] |
| creditCashSwitch | FOUND | toggle → FUTURE-INPUT-CANDIDATE | CheckBox | — | Value(rw) Toggle(Off) | class ~ \sMuiSwitch-input [CheckBox] |
| partyField | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `salePurchasePartyDropdown` (stable (observed in audit)) | Value(rw) Text | AutomationId = salePurchasePartyDropdown [Edit] |
| partyPhone | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | inside group ~ ^Customer phone number input$ [Edit] |
| invoiceNumber | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | right of label ~ ^Invoice Number$ [Edit] |
| invoiceDate | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) ExpandCollapse(LeafNode) Text | right of label ~ ^Invoice Date$ [Edit] |
| stateOfSupply | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `search-box-placeOfSupply` (stable (observed in audit)) | Value(rw) Text | AutomationId = search-box-placeOfSupply [Edit] |
| received | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | Name ~ ^Received amount$ [Edit] |
| fullyPaid | FOUND | toggle → FUTURE-INPUT-CANDIDATE | CheckBox | — | Value(rw) Toggle(Off) | Name ~ ^Mark transaction as fully paid$ [CheckBox] |
| balance | FOUND | display → READ-ONLY | StatusBar | — |  | Name ~ ^Balance amount$ [StatusBar/Text/Group] |
| lineItemTable | FOUND | structure → READ-ONLY | Table | — | Grid(5,Cols=8) | class ~ \slineItemTableContainer(\s/$) [Table/DataGrid] |
| priceTaxToggle | FOUND | toggle → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Toggle between price with tax [Button] |
| removeDiscountColumn | FOUND | settings → DENY | Button | — | Invoke | Name ~ ^Remove item discount column$ [Button] |
| addRow | FOUND | entry → FUTURE-INPUT-CANDIDATE | Button | `btn-sale-form-add-row` (stable (observed in audit)) | Invoke | AutomationId = btn-sale-form-add-row [Button] |
| roundOffToggle | FOUND | toggle → FUTURE-INPUT-CANDIDATE | CheckBox | — | Value(rw) Toggle(On) | Name ~ ^Enable or disable round off [CheckBox] |
| roundOffAmount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | Name ~ ^Round off amount$ [Edit] |
| total | FOUND | display → READ-ONLY | Edit | — | Value(ro) Text | Name ~ ^Total transaction amount$ [Edit] |
| paymentType | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | ExpandCollapse(LeafNode) | same container as label ~ ^Payment Type$ [Button/ComboBox] |
| descriptionBtn | FOUND | entry → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Add description to transaction$ [Button] |
| imageBtn | FOUND | external → DENY | Button | — | Invoke | Name ~ ^Add image to transaction$ [Button] |
| documentBtn | FOUND | external → DENY | Button | — | Invoke | Name ~ ^Add document to transaction$ [Button] |
| save | FOUND | commit → DENY | Button | `submit` (stable (observed in audit)) | Invoke | AutomationId = submit [Button] |
| saveOrShare | FOUND | commit → DENY | Button | `generateEinvoice` (state-dependent) | ExpandCollapse(Collapsed) | Name ~ ^Save or share transaction$ [Button] |
| menuPrint | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitPrint [MenuItem] |
| menuSaveNew | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitNew [MenuItem] |
| menuShare | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitSend [MenuItem] |
| menuEInvoice | UNVERIFIED | commit → DENY |  | — |  | AutomationId = generateEinvoice [MenuItem] |
| menuEWayBill | UNVERIFIED | commit → DENY |  | — |  | AutomationId = generateEWB [MenuItem] |
| row0.item | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `salePurchaseItemDropdown0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^salePurchaseItemDropdown0$ |
| row0.qty | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `qty0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^qty0$ |
| row0.unit | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `ddUnitInput-0-0` (stable (observed in audit)) | Value(ro) Text | AutomationId ~ ^ddUnitInput-\d+-0$ |
| row0.rate | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `priceUnit0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^priceUnit0$ |
| row0.discountPercent | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | position: Edit between priceUnit0 and discountAmount0 (no AutomationId) |
| row0.discountAmount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `discountAmount0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^discountAmount0$ |
| row0.taxPercent | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `search-box-taxPercent0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^search-box-taxPercent0$ |
| row0.taxAmount | FOUND | display → READ-ONLY | Edit | `taxAmount0` (stable (observed in audit)) | Value(ro) Text | AutomationId ~ ^taxAmount0$ |
| row0.amount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `amount0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^amount0$ |
| *rows* | rows detected: 0,1,2 — every column FOUND in every row: True | | | | | |

### Purchase — fixture FA 91: module verdict **READY (read-only verification)**, found 44/51, unclassified actionables 9

| Key | Status | Safety → policy | Type | AutomationId (reliability) | Patterns / state | Located by |
|---|---|---|---|---|---|---|
| formTab | FOUND | display → READ-ONLY | Text | — | Text | Name ~ ^[A-Za-z /-]+ #\d+$ [Text] |
| firmSelector | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Select business firm$ [Button] |
| firmDropdown | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | ExpandCollapse(Collapsed) | Name ~ ^Open firm selection dropdown$ [Button] |
| newTab | FOUND | navigation → NAVIGATION-ONLY | Button | — | Invoke | Name ~ ^Open new transaction tab$ [Button] |
| closeTab | FOUND | discard → DENY | Image | — | Invoke | Name ~ ^Close transaction tab [Image/Button] |
| closeWindow | FOUND | discard → DENY | Image | — | Invoke | Name ~ ^Close transaction window$ [Image/Button] |
| txnSettings | FOUND | settings → DENY | Image | `settingIcon` (stable (observed in audit)) | Invoke | AutomationId = settingIcon [Image/Button] |
| partyField | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `salePurchasePartyDropdown` (stable (observed in audit)) | Value(rw) Text | AutomationId = salePurchasePartyDropdown [Edit] |
| partyPhone | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | inside group ~ ^Customer phone number input$ [Edit] |
| billNumber | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | right of label ~ ^Bill Number$ [Edit] |
| billDate | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) ExpandCollapse(LeafNode) Text | right of label ~ ^Bill Date$ [Edit] |
| stateOfSupply | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `search-box-placeOfSupply` (stable (observed in audit)) | Value(rw) Text | AutomationId = search-box-placeOfSupply [Edit] |
| uploadBill | FOUND | external → DENY | Button | `upload-bill-cta` (stable (observed in audit)) | Invoke | AutomationId = upload-bill-cta [Button] |
| paid | NOT-PRESENT | entry → FUTURE-INPUT-CANDIDATE |  | — |  | Name ~ ^(Paid/Paid amount/Received amount)$ [Edit] |
| balance | NOT-PRESENT | display → READ-ONLY |  | — |  | Name ~ ^Balance amount$ [StatusBar/Text/Group] |
| lineItemTable | FOUND | structure → READ-ONLY | Table | — | Grid(4,Cols=8) | class ~ \slineItemTableContainer(\s/$) [Table/DataGrid] |
| priceTaxToggle | FOUND | toggle → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Toggle between price with tax [Button] |
| removeDiscountColumn | FOUND | settings → DENY | Button | — | Invoke | Name ~ ^Remove item discount column$ [Button] |
| addRow | FOUND | entry → FUTURE-INPUT-CANDIDATE | Button | `btn-sale-form-add-row` (stable (observed in audit)) | Invoke | AutomationId = btn-sale-form-add-row [Button] |
| roundOffToggle | FOUND | toggle → FUTURE-INPUT-CANDIDATE | CheckBox | — | Value(rw) Toggle(On) | Name ~ ^Enable or disable round off [CheckBox] |
| roundOffAmount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | Name ~ ^Round off amount$ [Edit] |
| total | FOUND | display → READ-ONLY | Edit | — | Value(rw) Text | Name ~ ^Total transaction amount$ [Edit] |
| paymentType | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | ExpandCollapse(LeafNode) | same container as label ~ ^Payment Type$ [Button/ComboBox] |
| descriptionBtn | FOUND | entry → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Add description to transaction$ [Button] |
| imageBtn | FOUND | external → DENY | Button | — | Invoke | Name ~ ^Add image to transaction$ [Button] |
| documentBtn | FOUND | external → DENY | Button | — | Invoke | Name ~ ^Add document to transaction$ [Button] |
| save | FOUND | commit → DENY | Button | `submit` (stable (observed in audit)) | Invoke | AutomationId = submit [Button] |
| saveOrShare | FOUND | commit → DENY | Button | `submitSend` (state-dependent) | ExpandCollapse(Collapsed) | Name ~ ^Save or share transaction$ [Button] |
| menuPrint | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitPrint [MenuItem] |
| menuSaveNew | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitNew [MenuItem] |
| menuShare | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitSend [MenuItem] |
| menuEInvoice | UNVERIFIED | commit → DENY |  | — |  | AutomationId = generateEinvoice [MenuItem] |
| menuEWayBill | UNVERIFIED | commit → DENY |  | — |  | AutomationId = generateEWB [MenuItem] |
| row0.item | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `salePurchaseItemDropdown0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^salePurchaseItemDropdown0$ |
| row0.qty | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `qty0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^qty0$ |
| row0.unit | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `ddUnitInput-0-0` (stable (observed in audit)) | Value(ro) Text | AutomationId ~ ^ddUnitInput-\d+-0$ |
| row0.rate | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `priceUnit0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^priceUnit0$ |
| row0.discountPercent | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | position: Edit between priceUnit0 and discountAmount0 (no AutomationId) |
| row0.discountAmount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `discountAmount0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^discountAmount0$ |
| row0.taxPercent | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `search-box-taxPercent0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^search-box-taxPercent0$ |
| row0.taxAmount | FOUND | display → READ-ONLY | Edit | `taxAmount0` (stable (observed in audit)) | Value(ro) Text | AutomationId ~ ^taxAmount0$ |
| row0.amount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `amount0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^amount0$ |
| *rows* | rows detected: 0,1 — every column FOUND in every row: True | | | | | |

### PaymentIn — fixture FA 92: module verdict **READY (read-only verification)**, found 10/10, unclassified actionables 2

| Key | Status | Safety → policy | Type | AutomationId (reliability) | Patterns / state | Located by |
|---|---|---|---|---|---|---|
| firmSelector | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Select business firm$ [Button] |
| firmDropdown | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | ExpandCollapse(Collapsed) | Name ~ ^Open firm selection dropdown$ [Button] |
| partyField | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `salePurchasePartyDropdown` (stable (observed in audit)) | Value(rw) Text | AutomationId = salePurchasePartyDropdown [Edit] |
| paymentType | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | ExpandCollapse(LeafNode) | same container as label ~ ^Payment Type$ [Button/ComboBox] |
| descriptionBtn | FOUND | entry → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^ADD DESCRIPTION$ [Button] |
| receiptNo | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | right of label ~ ^Receipt No$ [Edit] |
| date | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `id-363408401776350300` (volatile) | Value(rw) Text | right of label ~ ^Date$ [Edit] |
| amount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | right of label ~ ^Received$ [Edit] |
| save | FOUND | commit → DENY | Button | `submit` (stable (observed in audit)) | Invoke | AutomationId = submit [Button] |
| saveOrShare | FOUND | commit → DENY | Button | `submitSend` (state-dependent) | ExpandCollapse(Collapsed) | Name ~ ^Save or share transaction$ [Button] |

### Expense — fixture FA 94: module verdict **READY (read-only verification)**, found 29/34, unclassified actionables 3

| Key | Status | Safety → policy | Type | AutomationId (reliability) | Patterns / state | Located by |
|---|---|---|---|---|---|---|
| formTab | FOUND | display → READ-ONLY | Text | — | Text | Name ~ ^[A-Za-z /-]+ #\d+$ [Text] |
| firmSelector | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Select business firm$ [Button] |
| firmDropdown | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | ExpandCollapse(Collapsed) | Name ~ ^Open firm selection dropdown$ [Button] |
| newTab | FOUND | navigation → NAVIGATION-ONLY | Button | — | Invoke | Name ~ ^Open new transaction tab$ [Button] |
| closeTab | FOUND | discard → DENY | Image | — | Invoke | Name ~ ^Close transaction tab [Image/Button] |
| closeWindow | FOUND | discard → DENY | Image | — | Invoke | Name ~ ^Close transaction window$ [Image/Button] |
| txnSettings | FOUND | settings → DENY | Image | `settingIcon` (stable (observed in audit)) | Invoke | AutomationId = settingIcon [Image/Button] |
| gstSwitch | FOUND | toggle → FUTURE-INPUT-CANDIDATE | CheckBox | `itc-gst-expense-creation-switch-button` (stable (observed in audit)) | Value(rw) Toggle(Off) | AutomationId = itc-gst-expense-creation-switch-button [CheckBox] |
| category | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `salePurchasePartyDropdown-expCatergory` (stable (observed in audit)) | Value(rw) Text | AutomationId = salePurchasePartyDropdown-expCatergory [Edit] |
| expenseNo | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | right of label ~ ^Expense No$ [Edit] |
| date | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) ExpandCollapse(LeafNode) Text | right of label ~ ^Date$ [Edit] |
| addRow | FOUND | entry → FUTURE-INPUT-CANDIDATE | Button | `btn-sale-form-add-row` (stable (observed in audit)) | Invoke | AutomationId = btn-sale-form-add-row [Button] |
| roundOffToggle | FOUND | toggle → FUTURE-INPUT-CANDIDATE | CheckBox | — | Value(rw) Toggle(On) | Name ~ ^Enable or disable round off [CheckBox] |
| roundOffAmount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | Name ~ ^Round off amount$ [Edit] |
| total | FOUND | display → READ-ONLY | Edit | — | Value(rw) Text | Name ~ ^Total transaction amount$ [Edit] |
| paymentType | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | ExpandCollapse(LeafNode) | same container as label ~ ^Payment Type$ [Button/ComboBox] |
| descriptionBtn | FOUND | entry → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Add description to transaction$ [Button] |
| imageBtn | FOUND | external → DENY | Button | — | Invoke | Name ~ ^Add image to transaction$ [Button] |
| documentBtn | FOUND | external → DENY | Button | — | Invoke | Name ~ ^Add document to transaction$ [Button] |
| save | FOUND | commit → DENY | Button | `submit` (stable (observed in audit)) | Invoke | AutomationId = submit [Button] |
| saveOrShare | FOUND | commit → DENY | Button | `submitSend` (state-dependent) | ExpandCollapse(Collapsed) | Name ~ ^Save or share transaction$ [Button] |
| menuPrint | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitPrint [MenuItem] |
| menuSaveNew | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitNew [MenuItem] |
| menuShare | UNVERIFIED | commit → DENY |  | — |  | AutomationId = submitSend [MenuItem] |
| menuEInvoice | UNVERIFIED | commit → DENY |  | — |  | AutomationId = generateEinvoice [MenuItem] |
| menuEWayBill | UNVERIFIED | commit → DENY |  | — |  | AutomationId = generateEWB [MenuItem] |
| row0.item | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `salePurchaseItemDropdown0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^salePurchaseItemDropdown0$ |
| row0.qty | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `qty0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^qty0$ |
| row0.rate | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `priceUnit0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^priceUnit0$ |
| row0.amount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `amount0` (stable (observed in audit)) | Value(rw) Text | AutomationId ~ ^amount0$ |
| *rows* | rows detected: 0,1 — every column FOUND in every row: True | | | | | |

### AddParty — fixture FA 20: module verdict **READY (read-only verification)**, found 17/17, unclassified actionables 2

| Key | Status | Safety → policy | Type | AutomationId (reliability) | Patterns / state | Located by |
|---|---|---|---|---|---|---|
| title | FOUND | display → READ-ONLY | Text | `add-edit-party-dialog-title` (stable (observed in audit)) |  | AutomationId = add-edit-party-dialog-title [] |
| partyName | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `partyName` (stable (observed in audit)) | Value(rw) Text | AutomationId = partyName [Edit] |
| gstin | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `gstin` (stable (observed in audit)) | Value(rw) Text | AutomationId = gstin [Edit] |
| phoneNo | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `phoneNo` (stable (observed in audit)) | Value(rw) Text | AutomationId = phoneNo [Edit] |
| tabGst | FOUND | navigation → NAVIGATION-ONLY | TabItem | `add-edit-party-dialog-tab-0` (stable (observed in audit)) | SelectionItem | AutomationId = add-edit-party-dialog-tab-0 [TabItem] |
| tabCredit | FOUND | navigation → NAVIGATION-ONLY | TabItem | `add-edit-party-dialog-tab-1` (stable (observed in audit)) | SelectionItem | AutomationId = add-edit-party-dialog-tab-1 [TabItem] |
| tabAdditional | FOUND | navigation → NAVIGATION-ONLY | TabItem | `add-edit-party-dialog-tab-2` (stable (observed in audit)) | SelectionItem | AutomationId = add-edit-party-dialog-tab-2 [TabItem] |
| gstType | FOUND | selector → FUTURE-INPUT-CANDIDATE | ComboBox | `gstTypeDropDown` (stable (observed in audit)) | Value(rw) ExpandCollapse(Collapsed) | AutomationId = gstTypeDropDown [ComboBox] |
| state | FOUND | selector → FUTURE-INPUT-CANDIDATE | Edit | `search-box-stateDropDown` (stable (observed in audit)) | Value(rw) Text | AutomationId = search-box-stateDropDown [Edit] |
| email | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `emailId` (stable (observed in audit)) | Value(rw) Text | AutomationId = emailId [Edit] |
| billingAddress | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | label inside border ~ ^Billing Address$ [Edit] |
| saveBillingAddress | FOUND | commit → DENY | Button | — | Invoke | Name ~ ^Save billing address$ [Button] |
| enableShipping | FOUND | toggle → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Enable shipping address$ [Button] |
| partySettings | FOUND | settings → DENY | Button | `settingBtn` (stable (observed in audit)) | Invoke | AutomationId = settingBtn [Button] |
| close | FOUND | discard → DENY | Button | `close` (stable (observed in audit)) | Invoke | AutomationId = close [Button] |
| save | FOUND | commit → DENY | Button | `saveBtn` (stable (observed in audit)) | Invoke | AutomationId = saveBtn [Button] |
| saveAndNew | FOUND | commit → DENY | Button | `saveAndNewBtn` (stable (observed in audit)) | Invoke | AutomationId = saveAndNewBtn [Button] |

### AddItem — fixture FA 95: module verdict **READY (read-only verification)**, found 21/26, unclassified actionables 3

| Key | Status | Safety → policy | Type | AutomationId (reliability) | Patterns / state | Located by |
|---|---|---|---|---|---|---|
| title | FOUND | display → READ-ONLY | Text | — | Text | Name ~ ^(Add/Edit) Item$ [Text] |
| productService | FOUND | toggle → FUTURE-INPUT-CANDIDATE | CheckBox | `productToServiceToggle` (stable (observed in audit)) | Value(rw) Toggle(Off) | AutomationId = productToServiceToggle [CheckBox] |
| itemName | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `itemName` (stable (observed in audit)) | Value(rw) Text | AutomationId = itemName [Edit] |
| itemHSN | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `itemHSN` (stable (observed in audit)) | Value(rw) Text | AutomationId = itemHSN [Edit] |
| category | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | `itemCategory` (stable (observed in audit)) | ExpandCollapse(LeafNode) | AutomationId = itemCategory [Button] |
| itemCode | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `itemCode` (stable (observed in audit)) | Value(rw) Text | AutomationId = itemCode [Edit] |
| assignCode | FOUND | entry → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Assign Code$ [Button] |
| selectUnit | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | — | Invoke | Name ~ ^Select Unit$ [Button] |
| addImage | FOUND | external → DENY | Button | — | Invoke | Name ~ ^Add Item Image$ [Button] |
| tabPricing | FOUND | navigation → NAVIGATION-ONLY | TabItem | — | SelectionItem | Name ~ ^Pricing$ [TabItem] |
| tabStock | FOUND | navigation → NAVIGATION-ONLY | TabItem | `stockTab` (stable (observed in audit)) | SelectionItem | AutomationId = stockTab [TabItem] |
| salePrice | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `itemSalePrice` (stable (observed in audit)) | Value(rw) Text | AutomationId = itemSalePrice [Edit] |
| salePriceTax | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | `itemSalePriceTax` (stable (observed in audit)) | ExpandCollapse(LeafNode) | AutomationId = itemSalePriceTax [Button] |
| saleDiscount | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `discountOnSalePrice` (stable (observed in audit)) | Value(rw) Text | AutomationId = discountOnSalePrice [Edit] |
| discountType | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | `itemDiscountType` (stable (observed in audit)) | ExpandCollapse(LeafNode) | AutomationId = itemDiscountType [Button] |
| purchasePrice | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `itemPurchasePrice` (stable (observed in audit)) | Value(rw) Text | AutomationId = itemPurchasePrice [Edit] |
| purchasePriceTax | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | `itemPurchasePriceTax` (stable (observed in audit)) | ExpandCollapse(LeafNode) | AutomationId = itemPurchasePriceTax [Button] |
| taxRate | FOUND | selector → FUTURE-INPUT-CANDIDATE | Button | `itemTaxRate` (stable (observed in audit)) | ExpandCollapse(LeafNode) | AutomationId = itemTaxRate [Button] |
| openingQty | NOT-PRESENT | entry → FUTURE-INPUT-CANDIDATE |  | — |  | label inside border ~ ^Opening Quantity$ [Edit] |
| openingAtPrice | NOT-PRESENT | entry → FUTURE-INPUT-CANDIDATE |  | — |  | label inside border ~ ^At Price$ [Edit] |
| asOfDate | NOT-PRESENT | entry → FUTURE-INPUT-CANDIDATE |  | — |  | label inside border ~ ^As Of Date$ [Edit] |
| minStock | NOT-PRESENT | entry → FUTURE-INPUT-CANDIDATE |  | — |  | label inside border ~ ^Min Stock To Maintain$ [Edit] |
| location | NOT-PRESENT | entry → FUTURE-INPUT-CANDIDATE |  | — |  | label inside border ~ ^Location$ [Edit] |
| close | FOUND | discard → DENY | Button | `formCloseIcon` (stable (observed in audit)) | Invoke | AutomationId = formCloseIcon [Button] |
| save | FOUND | commit → DENY | Button | `saveItemBtn` (stable (observed in audit)) | Invoke | AutomationId = saveItemBtn [Button] |
| saveAndNew | FOUND | commit → DENY | Button | `saveAndNewItemFormBtn` (stable (observed in audit)) | Invoke | AutomationId = saveAndNewItemFormBtn [Button] |

### StockAdjustment — fixture FA 96: module verdict **READY (read-only verification)**, found 9/9, unclassified actionables 1

| Key | Status | Safety → policy | Type | AutomationId (reliability) | Patterns / state | Located by |
|---|---|---|---|---|---|---|
| title | FOUND | display → READ-ONLY | Text | — | Text | Name ~ ^Stock Adjustment$ [Text] |
| addReduceToggle | FOUND | toggle → FUTURE-INPUT-CANDIDATE | CheckBox | `itemAdjustmentStockToggle` (stable (observed in audit)) | Value(rw) Toggle(Off) | AutomationId = itemAdjustmentStockToggle [CheckBox] |
| itemName | FOUND | display → READ-ONLY | Text | — | Text | text below label ~ ^Item Name$ [Text] |
| adjustmentDate | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | `id-948337973950149900` (volatile) | Value(rw) Text | label inside border ~ ^Adjustment Date$ [Edit] |
| totalQty | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | label inside border ~ ^Total Qty$ [Edit] |
| atPrice | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | label inside border ~ ^At Price$ [Edit] |
| details | FOUND | entry → FUTURE-INPUT-CANDIDATE | Edit | — | Value(rw) Text | label inside border ~ ^Details$ [Edit] |
| close | FOUND | discard → DENY | Image | `closeAdjustmentDialog` (stable (observed in audit)) | Invoke | AutomationId = closeAdjustmentDialog [Image/Button] |
| save | FOUND | commit → DENY | Button | — | Invoke | Name ~ ^Save$ [Button] |

### PaymentOut — no fixture
Rules mirror Payment-In: signature form title `^Payment-Out$` + `salePurchasePartyDropdown`; amount label `Paid|Payment|Paid Amount` (INFERRED). **Status: UNTESTED.** It must be captured live (Purchase & Expense › Payment-Out, opened by hand) before it can be trusted.

## 4. Missing or ambiguous controls

| Module | Control | Status | Reason / next step |
|---|---|---|---|
| All transaction forms | Print, Save & New, Share, e-Invoice, e-Way Bill | UNVERIFIED | They exist only while the Save-or-share menu is open. Verified in the explorer run (stage 10) by ID (`submitPrint`, `submitNew`, `submitSend`, `generateEinvoice`, `generateEWB`). Policy is DENY regardless. |
| Sale | Received, Fully paid, Balance | NOT-PRESENT on an empty form | Conditional: they appear after an item line exists (FOUND in EX 08) |
| Purchase | Paid amount, Balance | NOT-PRESENT | Labels **not observed** for purchase (INFERRED); needs a live capture with an item line |
| Add Item | Opening qty, At price, As of date, Min stock, Location | NOT-PRESENT | Stock tab not selected in the capture; seen only on screen in Stage 2. Rules are INFERRED (label-inside). |
| Payment-Out | all | UNTESTED | no evidence |
| Payment-In | window close/settings/calculator icons | not modelled | They appear as unnamed images → listed as unclassified (DENY) |
| Sale | Credit/Cash switch meaning | FOUND, but the mapping is INFERRED | which Toggle state means Cash is unverified |
| Stock Adjustment | Add/Reduce switch meaning | FOUND, but the mapping is INFERRED | wrong state would reverse the adjustment |
| Payment-In date, Stock Adjustment date | — | FOUND by label | AutomationId is runtime-generated (`id-<digits>`), classed **volatile** and never used |
| Any form | Save-or-share button | FOUND by name | ID is **state-dependent** (`submitSend` ↔ `generateEinvoice`) and never used alone |
| — | **No AMBIGUOUS match** in any fixture | — | every required rule resolved to exactly one control |

Duplicate AutomationIds seen: `react-autowhatever-1` (volatile, ×3–4), `titleInLeftNav` (benign, ×5–13), `TXN_TYPE_SALE` (benign, ×2), `outlined-dense`/`outlined-dense-label` (×9 on Settings), and **`undefined-undefined` (×3) on the live Home screen**, which is new, reported as WARN, and not used by any rule.

## 5. Dialog detection results

| Situation | Evidence | UIA detection | Visual detection | v2 verdict |
|---|---|---|---|---|
| "Close Sale" confirm (MUI, `cnfModalConfirmBtn`; nested inside the form dialog) | FA 90 | ✅ ConfirmDialog (MUI) | dim overlay ✅ | Sale **BLOCKED**, overall **STOP** |
| "Vyapar" shell confirm, **exposed** (nested `Chrome_WidgetWin_1`, `dialog-shell`, `dialog-button`) | FA 93 + screenshot | ✅ ConfirmDialog (Vyapar shell) | shell detector ✅ | STOP ("seen by both") |
| "Vyapar" shell confirm, **NOT exposed** (the Stage-2 gap) | FA 01 + screenshot | ❌ absent from the tree | **shell detector ✅** (red Ok + grey Cancel + white body) | **STOP: "visual check sees a Vyapar confirm dialog that UI Automation does NOT expose"** |
| POS keyboard-shortcuts dialog (content not exposed) | FA 03 + screenshots | ✅ UNKNOWN dialog (MuiDialog, 0 interactive) | dim ✅ | STOP |
| Firm selection menu | EX 05 | ✅ popover/menu; firm names masked | — | STOP (form hidden by menu) |
| Save-or-share menu | EX 10 | ✅ Menu (Save-or-share) | — | STOP |
| Transaction row context menu (incl. Delete) | FA 22 | ✅ context menu / generic MenuItem fallback | — | STOP |
| Customer autosuggest open | EX 06 | ✅ suggestion list (info; names masked) | — | form READY + info |
| Purchase "Upload Purchase Bill" coach-mark | FA 91 + screenshot | ✅ onboarding coach-mark (info, Got It! = DENY) | dim ✅ (explained) | READY + warning |
| Open Anything palette (Radix overlay) | FA 80 + screenshots | ✅ palette | dim ✅ | STOP |
| Report "Select Report Options" | FA 42 + screenshot | ✅ report options dialog | dim ✅ | STOP |
| Settings screen (full-screen MuiDialog) | FA 61 + screenshot | ✅ Settings screen (DENY) | dim ✅ | STOP |
| Add Party / Stock Adjustment / Payment-In modals | FA 20/96/92 + screenshots | ✅ recognised as modules (not unknown) | dim ✅ explained | READY |
| Locked Windows session (empty web document) | live run 1 (fixture) | ✅ empty-web-content guard | screenshot not used: Vyapar not in front | STOP |
| Normal screens (Home, lists, reports, forms) | 33 screenshots | — | no overlay, no shell dialog: **0 false positives** | — |

Visual detector calibration (47 screenshots):
- **Overlay:** modal dim fraction 0.164–0.998; normal 0.000–0.033; threshold 0.10.
- **Shell dialog:** 3/3 detected, 0 false positives.

## 6. Unexpected windows and hidden Chromium
- Only `VyaparApp.exe` processes are targets. Every descendant process that is not VyaparApp.exe (e.g. `.chromium-browser-snapshots\chrome.exe --enable-automation --headless`) is listed as **EXCLUDED** and its windows are ignored. In today's live runs that helper was **not running** (0 excluded), so it is intermittent.
- The window inventory classifies every top-level window of Vyapar or helper processes:
  - TARGET main window
  - minimized
  - **UNEXPECTED native dialog (#32770)**, e.g. the "Save Excel Sheet" dialog → STOP
  - **UNEXPECTED additional Vyapar window** → STOP
  - excluded helper window
- More than one visible main window → AMBIGUOUS → STOP. A minimized window → STOP (the tool never restores it).

## 7. Keyboard navigation / focus order (recorded, never exercised)
- **Sale:** Tab order VERIFIED in Stage 2 (Customer → Phone → Invoice No → Date → State → row fields → Add Row). The locator reports the focused control and its tab position, e.g. "partyField, tab position 1 of 15".
- **Purchase:** order INFERRED from Sale (same component).
- **Other forms:** not recorded.
- Shortcut knowledge (ALT/SHIFT/CTRL tables) stays in `full-audit/reports/VYAPAR_KEYBOARD_SHORTCUTS.md`. v2 sends no keys.

## 8. Remaining limitations
1. **No form was verified live.** All module results come from captured trees. A live pass per form, with each form opened **by you**, is still needed.
2. **Payment-Out is untested**; the Purchase paid/balance labels and the Add Item Stock-tab fields are INFERRED.
3. Saved trees carry no values, so value read-back (`ValueState`) has only been exercised against a form-less live screen.
4. **The visual fallback only runs when Vyapar is the foreground window** and at the calibrated layout (1920×1080, 100 % zoom, maximised). Other resolutions or zoom levels need recalibration. It detects the known shell dialog and dimmed overlays only, not arbitrary dialogs, and it does no OCR.
5. If the Windows session is locked or the app is still loading, web content isn't exposed; v2 now STOPs, but cannot read anything in that state.
6. Label-based rules depend on Vyapar's English labels and layout; a language change or redesign breaks them. They fail as MISSING, never as a silent wrong match.
7. Signature detection relies on the form title ("Transaction form title") and core IDs. **Edit mode** of existing transactions has not been observed and may look identical to a new form. For parties and items, "Edit Party" / "Edit Item" titles are reported when present (INFERRED).
8. The Credit/Cash and Add/Reduce switch meanings are unverified.
9. The masked full-audit trees lose numbered class tokens; v2 compensates (generic menu fallback). Live trees have full class names.
10. Reading UIA activates Chromium's accessibility tree, which can slightly slow Vyapar while it runs.

## 9. Readiness for a controlled data-entry experiment
**Not yet ready to start it. Ready to *prepare* it.**

Before any keystroke is sent, these gates should pass:
1. **Live read-only confirmation of each form**: you open Sale, Purchase, Payment-In, **Payment-Out**, Expense, Add Party, Add Item (both tabs) and Stock Adjustment by hand, one at a time, and run `Run-LocatorV2.ps1 -Label <form>`. Each must reach `READY` with Vyapar in front, so the visual check runs too.
2. One live capture of a Sale and a Purchase **with an item line typed by you** (not saved), to confirm the conditional payment fields and value read-back.
3. Owner decisions:
   - automatic party messages (Settings › Transaction Message are ON);
   - "Block New Items/Parties from Txn Form" (currently OFF);
   - a test company or backup before the experiment.
4. Approval of an experiment plan that is limited to **a blank Sale form in the test company**: type into `partyField`/`qty0`/`priceUnit0` only, read every field back with v2, then discard. **No Save; DENY controls hard-blocked.**

## 10. Files
```
scripts/VyaparFieldLocatorV2/
  Run-LocatorV2.ps1 / .cmd        entry (live, or -FromTreeJson / -FromImage offline)
  README.txt
  lib/ Common, Labels, Target, Capture, Engine, Modules, Dialogs, Visual, Output (.ps1)
  safety/ Test-ReadOnlySafety.ps1, forbidden-patterns.txt (65)
  tests/ Test-OfflineV2.ps1, fixtures/live-2026-11-24-empty-webcontent.json (masked structure only)
  output/ locate-*-live-current-screen, locate-*-live-recheck, selftest-* (226/226)
```
Run instructions: see `README.txt` and §9.1. Exit codes: 0 READY, 1 safety gate, 2 no target window, 3 STOP, 4 NO-MODULE/INCOMPLETE/BLOCKED, 5 error.
