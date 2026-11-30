# Vyapar Automated Sale Test

Date: 2026-11-24 23:35 → 2026-11-25 00:00 · Machine: development/test PC · **TEST company only**

## Result: **PASS**

Automation opened a new Sale, kept the default test firm, **selected** the existing customer and the existing item from Vyapar's own suggestion lists (proved as selections, not just typed text), set the quantity, and read back rate, tax, line amount and total. **The independently calculated total (200) equals Vyapar's total (200).** The bill was left **populated and UNSAVED**. Save, Print, Share, e-Invoice and Send were never touched.

```
SALE ENTRY TEST
Customer   Entered: <existing test party> (typed lowercase)  Read back: same name   Match: PASS  Selection confirmed: YES
Item       Entered: "sample item" (typed lowercase)          Read back: "Sample Item" Match: PASS  Selection confirmed: YES
Quantity   Entered: 2                                         Read back: 2             Match: PASS
Rate       (supplied by item master)                          Read back: 100           Match: PASS (item sale price 100)
Tax        (item tax)                                         Read back: NONE / tax amount empty
Amount     Read back: 200        Expected: 2 x 100 = 200       Match: PASS
Total      Read back: 200        Expected: 200                 Match: PASS
```

## Environment
| Item | Value |
|---|---|
| Vyapar | VyaparApp 37.1.0 (Electron 42.8.1), per-user install, PID 4048 (restarted since the audit) |
| Company / firm | the local TEST company (one company file, 2 firms). The form used the firm marked **DEFAULT**; its name is masked in the evidence. |
| Test data | the company's only party (balance 1000) and the item **Sample Item** (sale price 100, purchase price 0, stock −10). Both already existed. |
| Automation | Locator **VyaparFieldLocatorV2 2.0.0** (+ 2 fixes, below) · read-only probe `experiments/exp2-automated-sale/Probe.ps1` · read-only screen capture `Snap-Screen.ps1` · **input = Claude computer-use** (keystrokes and clicks), with every action verified by the probe before and after |
| Safety gate | `safety\Test-ReadOnlySafety.ps1` (65 patterns) on v2 and the exp2 scripts, before execution and after every code change: always 0 hits |

## Workflow (every automated step)
Each step was followed by a read-only probe: UIA tree, field values via ValuePattern, focus, suggestion list, overlays, window inventory and the visual check. Evidence: `experiments/exp2-automated-sale/evidence/S*.json` (masked).

| # | Action (input) | Verification (read-back) | Result |
|---|---|---|---|
| 0 | none; probe Home | Vyapar in front, focus on Home nav button (not a text field), no overlays, visual dim 0.008 | OK |
| 1 | **ALT+S** (verified shortcut from the audit) | module **Sale**, tab "Sale #1", verdict READY, **focus = `salePurchasePartyDropdown`**, invoice no. 2, date 24/11/2026 | **PASS** |
| 2 | none (verify firm) | firm selector shows the DEFAULT firm (read from the selector's text); the company is the only TEST company | **PASS**. No change needed; changing the firm was not required. |
| 3a | type the party name **in lowercase** | field value = typed text; suggestion list open with **2 items**: item-0 = "**Add Party** / Party Balance" (header row), item-1 = "<party> / 1000" | typed state recorded |
| 3b | click the **single** suggestion whose first text equals the target exactly (excluding the "Add …" row), at the centre of its UIA rectangle | suggestions closed; focus moved to Phone No.; **tab title changed from "Sale #1" to the party name**; "**BAL: 1000**" appeared; Billing Address block appeared; field label "Customer *" | **PASS: selection proven** |
| 4a | click the row-1 Item field (UIA rectangle) | focus = `salePurchaseItemDropdown0` | OK |
| 4b | type "sample item" (lowercase) | value "sample item"; **probe saw no suggestion list** | **problem 2** (fixed) |
| 4c | (after the fix) re-probe | 2 suggestions: item-0 = "**Add Item** / SALE PRICE / PURCHASE PRICE / STOCK" (header row), item-1 = "Sample Item / 100 / 0 / −10"; exactly 1 exact candidate | OK |
| 4d | click the "Sample Item" text of item-1 | field value became "**Sample Item**" (canonical case); **rate auto-filled 100**; qty defaulted to 1; tax "NONE"; amount 100; **Total 100, now read-only**; payment section appeared (Cash, Received, Balance 100) | **PASS: selection proven** |
| 5a | click Qty (UIA rectangle) | focus = `qty0`, value "1" | OK |
| 5b | End, Backspace, type "2" | qty "2"; amount **200**; total **200**; balance 200; no dialog (no low-stock warning) | **PASS** |
| 6 | none; final probe + v2 live run | module Sale READY; no overlays; visual clean; invoice no. still 2; Save / Save-or-share present and **not activated** | **PASS** |

## Input verification

| Field | How it was entered | How it was read | Typed vs **selected**: distinguishing evidence |
|---|---|---|---|
| Customer | keystrokes (lowercase), then a click on the exact suggestion | `ValuePattern.Value` of `salePurchasePartyDropdown` | typed only: suggestions open, tab "Sale #1", no balance. **Selected:** list closed, tab renamed to the party, "BAL: 1000" shown, billing-address block present. |
| Item | keystrokes, then a click on the exact suggestion | `salePurchaseItemDropdown0` | typed only: value as typed, rate/qty/amount empty. **Selected:** value normalised to "Sample Item", rate 100 and qty 1 auto-filled, totals computed, payment block shown. |
| Quantity | End + Backspace + "2" | `qty0` | — |
| Rate | not changed (supplied by the item: sale price 100) | `priceUnit0` | — |

## Calculation verification
| Quantity | Value |
|---|---|
| Quantity | 2 |
| Rate | 100 (price/unit "Without Tax" column) |
| Discount | % empty, amount empty → 0 |
| Tax | `search-box-taxPercent0` = NONE, `taxAmount0` empty → 0 |
| **Expected line amount** | 2 × 100 − 0 + 0 = **200** |
| Vyapar line amount (`amount0`) | **200**: PASS |
| Round-off | checkbox ON, amount empty (nothing to round) |
| **Expected total** | **200** |
| Vyapar total ("Total transaction amount") | **200**: PASS |
| Balance (display) | 200 (received empty), consistent |

## Problems encountered

| # | Symptom | Root cause (diagnosed) | Classification | Fix | Worked? | Remaining limitation |
|---|---|---|---|---|---|---|
| 1 | Every computer-use screenshot fully masked ("lockapp.exe / systemsettings.exe hidden"); the same blocker stopped Experiment 1 | UIA z-order showed **full-screen windows above Vyapar**: the Claude app window (pid 27364, 0,0 1920×1080) and the touch-keyboard handwriting canvas (`TabTip`, ShellHandwritingCanvas). Computer-use masks every non-allowlisted window, so the whole screenshot went dark. Vyapar itself **was** focused (UIA FocusedElement pid = Vyapar). | tooling / environment | (a) wrote the read-only `Snap-Screen.ps1` (CopyFromScreen → PNG in a TEMP folder, never in the project) to see the screen; (b) computed click positions from **UIA rectangles** (physical × 1456/1920 → computer-use frame) instead of from screenshots; (c) verified focus and values with the probe after every action | **Yes**: all clicks landed on the intended controls (proved by focus read-back) | The Claude window still covers Vyapar's right half (x ≥ 1100). Only left-side controls were clicked; right-side values were read via UIA. Computer-use screenshots remain unusable while those overlay windows exist. |
| 2 | After typing the item name, the probe and v2 reported **no suggestion list**, though one was visible on screen | **Locator bug:** the customer list's container has class `react-autosuggest__suggestions-container`, but the **item list's container has no class** (the class `…container--open` sits on its parent). Detection keyed on that class. | locator bug | Suggestions are now recognised by item IDs `react-autowhatever-*-section-*-item-*` (palette entries excluded), and "Add Party/Item" rows are flagged as never-select. Changed in the **probe** and in **v2 `lib/Dialogs.ps1`**. | **Yes**: list found, exact candidate isolated; v2 regression still 226/226 | — |
| 3 | v2 output contained the party name 3 times ("Close transaction tab to <party>") | After a party is selected **the tab is renamed to the party**. The allow-list regex `^Close transaction tab to ` let that label through unmasked. | locator (privacy) bug | regex narrowed to generic tab names (`… to Sale #1` etc.); the 3 occurrences redacted; 2 privacy regression tests added | **Yes**: re-run 0 leaks; tests **228/228** | — |
| 4 | Both autosuggest lists put an **"Add Party" / "Add Item" row first** (item-0) | Vyapar behaviour | Vyapar behaviour (risk) | selection rule: exact first-text match, "Add …" rows excluded, exactly one candidate required; **keyboard Down+Enter deliberately not used** (it could pick item-0) | n/a (avoided) | keyboard-only selection would need its own highlight-verified rule |

No unexpected dialog, popup, navigation change or state mismatch occurred. The feared low-stock dialog (stock −10, "Show Low Stock Dialog" ON) **did not appear** at qty 1 or 2 in the unsaved form.

## Automation changes
| File | Change | Why |
|---|---|---|
| `scripts/VyaparFieldLocatorV2/lib/Dialogs.ps1` | autosuggest detection by item IDs; flags "Add Party/Item" rows; excludes palette | problem 2 |
| `scripts/VyaparFieldLocatorV2/lib/Labels.ps1` | narrowed `Close transaction tab to …` allow-list | problem 3 (privacy) |
| `scripts/VyaparFieldLocatorV2/tests/Test-OfflineV2.ps1` | +2 privacy assertions (228 total) | regression for problem 3 |
| `experiments/exp2-automated-sale/Probe.ps1` (new, from the exp1 probe) | JSON on the success stream; suggestion detection by ID; first-text and its rectangle per suggestion | parseable read-back; problem 2 |
| `experiments/exp2-automated-sale/Snap-Screen.ps1` (new) | read-only screen capture to TEMP | problem 1 |

All changed and new scripts pass the PowerShell 5.1 parser and the 65-pattern safety gate. **No input code was added to the scripts.** All input came from computer-use, one verified action at a time.

## Safety
- **Not done:** Save, Save & New, Print, Share, e-Invoice, e-Way Bill, Send/SMS/WhatsApp/email, Add Party, Add Item, item/party edits, settings changes, stock changes, deletes, edits to existing invoices, company changes.
- **Final state:** Sale tab open, **populated, UNSAVED**; invoice number still 2 (not consumed); `submit` / `generateEinvoice` present but never activated; no dialogs.
- The only keys sent were ALT+S, End, Backspace and lowercase text. Clicks: 4 (the customer suggestion, the Item field, the item suggestion, the Qty field), each verified by read-back.
- Evidence is masked: 0 private-name occurrences in `experiments/exp2-automated-sale/evidence` and in the v2 outputs. Screen captures stayed in the session TEMP folder.
- **You need to discard the unsaved bill manually**: press Esc (or the tab ×), then **OK** in "Close Sale – Current changes will be discarded". Don't press Save.

## Final recommendation (next engineering step)
1. **Package this proven chain as a scripted "draft builder" with a hard deny-list.** That means turning the manual loop used here (locate → act → probe → compare) into code: a gated input module that sends keystrokes/clicks only to a UIA-verified, focused, allow-listed control of the verified Vyapar window. It must refuse `submit`, `submitSend`, `generateEinvoice`, `generateEWB`, `submitPrint`, `submitNew`, close/discard, settings and "Add …" rows, and stop on any overlay, dialog, ambiguity or read-back mismatch. This needs your approval, since it puts input capability into the codebase.
2. Before that, fix the environment: **keep the Claude window off Vyapar** (other monitor or minimised) and disable the touch-keyboard handwriting overlay (TabTip), so screenshots and clicks are unobstructed.
3. Extend the same test to **2 item rows** and a **changed rate**, and add tax-bearing items when they exist in the test company, so the calculation check covers tax and round-off.
4. Keep Save out of scope until an explicit human-approval step and the auto-message decision (Settings › Transaction Message) are in place.
