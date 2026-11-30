# Vyapar Live Data-Entry Experiment 1 — Blank Sale Form

Date: 2026-11-24, ~23:30–23:45 · Machine: development/test PC · Vyapar 37.1.0, TEST company · Locator: VyaparFieldLocatorV2 2.0.0

## Outcome: **STOPPED before any input. Nothing was typed, clicked, selected or saved in Vyapar.**

The read-only half worked: a baseline locate and read-back of the blank Sale form passed. The input half could not start. The only approved input channel, the Claude desktop computer-use tool, returned **fully masked screenshots** throughout. It reported the Windows lock-screen process (`lockapp.exe`) as covering the screen, even though Vyapar was visibly in front and the probe's own screen capture showed the form normally. Under the experiment rules, a blind click or keystroke is not allowed, so the experiment was halted and the state recorded.

```
SALE ENTRY EXPERIMENT

Customer
Entered: NOT RUN (input channel unavailable)
Read back: "" (empty, baseline)
Match: n/a
Selection confirmed: NOT TESTED

Item
Entered: NOT RUN
Read back: "" (empty, baseline)
Match: n/a
Selection confirmed: NOT TESTED

Quantity
Entered: NOT RUN
Read back: "" (empty, baseline)
Match: n/a

Rate
Read back: "" (empty, baseline)
Match: n/a

Amount
Read back: "" (empty, baseline)
Match: n/a

Total
Read back: "" (empty, baseline)
Expected: n/a (no line entered)
Match: n/a
```

## 1. Exact steps performed

| # | Step | Tool | Result |
|---|---|---|---|
| 1 | Wrote a read-only probe `experiments/exp1-sale-entry/Probe-SaleEntry.ps1`. It uses the v2 libraries, reads values through ValuePattern **properties** and lists open suggestion items. | — | parse OK |
| 2 | **Ran the existing safety scanner** on the v2 package (12 scripts) and on the probe | `safety\Test-ReadOnlySafety.ps1` | 0 hits / 0 hits |
| 3 | You opened a blank Sale form by hand in the TEST company | you | confirmed |
| 4 | Baseline probe `P0-baseline` | probe (read-only) | Sale module **READY**; Vyapar in front; visual check dim 0.005, no hidden dialog; no overlays; all three target fields located and empty (details §2) |
| 5 | Computer-use screenshot, to map the UIA rectangle to a click position on the Customer field | computer-use | **fully masked screen**; tool reported `lockapp.exe` hidden |
| 6 | Re-screenshot; `open_application VyaparApp` (brings the window forward only; no field touched); re-screenshot | computer-use | still masked |
| 7 | Probe `P0b-after-tool-block` | probe | form unchanged, READY, no overlays |
| 8 | You clicked the Vyapar title bar; retried | you / computer-use | still masked |
| 9 | `switch_display auto`; retried | computer-use | still masked |
| 10 | You locked (Win+L) and signed back in; retried | you / computer-use | still masked |
| 11 | **Experiment stopped.** Final probe `P0c-final-state` | probe | form unchanged and empty; Vyapar no longer in front |

**Not done:** any click or keystroke into Vyapar, autocomplete selection, Save, Print, Share, discard. The blank form is still open; **please discard it manually** (Esc, or the tab ×, then OK). It contains no data.

## 2. Controls located (live, read-only, via v2)

| Field | v2 key | Control | AutomationId | Located by | Baseline value (ValuePattern) | Policy |
|---|---|---|---|---|---|---|
| Customer / Party | `partyField` | Edit | `salePurchasePartyDropdown` | AutomationId | `""` (Name = "Search by Name/Phone *") | selector → future input candidate |
| Item (row 0) | `row0.item` | Edit | `salePurchaseItemDropdown0` | AutomationId | `""` | selector |
| Quantity | `row0.qty` | Edit | `qty0` | AutomationId | `""` | entry |
| Rate | `row0.rate` | Edit | `priceUnit0` | AutomationId | `""` | entry |
| Unit | `row0.unit` | Edit (read-only) | `ddUnitInput-0-0` | AutomationId | `"NONE"` | selector |
| Amount | `row0.amount` | Edit | `amount0` | AutomationId | `""` | entry |
| Tax amount | `row0.taxAmount` | Edit (read-only, disabled) | `taxAmount0` | AutomationId | `""` | display |
| Total | `total` | Edit | — | Name "Total transaction amount" | `""` | display |
| Invoice no. | `invoiceNumber` | Edit | — | label "Invoice Number" | `"2"` | entry (not touched) |
| Invoice date | `invoiceDate` | Edit | — | label "Invoice Date" | `"24/11/2026"` | entry (not touched) |
| Firm | `firmSelector` | Button | — | Name | default firm shown (masked in evidence) | selector (not touched) |

Not present on the blank form, as expected: Received, Balance, Payment Type.

**Read-back verified (baseline):** `ValuePattern.Value` returns the real field contents. Invoice number `"2"` and date `"24/11/2026"` were read correctly; empty fields return `""`. So value read-back works live on this form. What remains untested is read-back **after** input.

**Selected vs typed: what we can already say (from evidence, not from this run):**
- On a blank form the header shows only static labels: "Sale #1", "Credit", "Cash", "Search by Name/Phone", "Phone No.". The probe records these header texts at every step, so a selection that adds party details (balance, phone) will show up as a diff.
- The explorer run (stage 06) showed the customer suggestions as `ListItem`s with **Invoke + SelectionItem** under `react-autosuggest__suggestions-container`, IDs `react-autowhatever-1-section-0-item-<n>`. The probe lists each suggestion's exact text, rectangle and highlight state. This is what a deterministic selection rule would check: exactly one suggestion whose text equals the target name.
- For the item, the expected selection signal is that `priceUnit0` (rate) and `ddUnitInput-0-0` (unit) change after selection, while plain typed text leaves them empty. **INFERRED, not tested.**

## 3. Input and read methods (planned, not executed)
| Purpose | Method | Why |
|---|---|---|
| Focus a field | computer-use click at the centre of the UIA rectangle, physical → screenshot coordinates (×1456/1920) | no keyboard shortcut needed; the target is verified by UIA |
| Enter text | computer-use keystrokes, **lowercase only**, after the probe confirms that field has keyboard focus | lowercase avoids SHIFT+letter navigation shortcuts (SHIFT+P etc.) |
| Select a suggestion | click the single suggestion whose text exactly equals the target, verified by the probe | deterministic. Enter/arrows were avoided because Enter can confirm dialogs. |
| Read back | probe: UIA `ValuePattern.Value`, focus, suggestion list, header texts, overlays, visual check | read-only, independent of the input tool |
| Stop rule | any overlay, dialog, suggestion ambiguity, focus mismatch, or verdict ≠ READY | — |

Planned test values were **existing** records only: the single test party (name masked in evidence) and "Sample Item". Planned quantity: 1. Expected rate 100 (the item's sale price) → amount 100, total 100.

## 4. Failures
1. **Input channel failure (blocking).** After the Windows session had been locked (live v2 run #1 found it locked at 23:04), computer-use screenshots stayed fully masked. It listed `lockapp.exe` / `systemsettings.exe` as hidden windows, even after you clicked the title bar, after `open_application`, after `switch_display`, and after a fresh lock/unlock. Without a usable screenshot, the tool can't safely map or confirm clicks, so no input was sent. [I] The likely fix is restarting the Claude desktop app, which resets its computer-use helper. That has not been verified.
2. A cosmetic probe issue: the probe prints JSON with `Write-Host`, so piping it to `ConvertFrom-Json` fails. Evidence files are written correctly; read them from `evidence\*.json`.

## 5. Unexpected behaviour
- Vyapar itself behaved normally: the form stayed READY, with no dialogs, overlays or focus changes caused by the probe.
- The probe's in-memory screen capture worked while computer-use's did not. This shows the masking is specific to the computer-use helper, not to Windows.

## 6. Safety observations
- The safety scanner passed before execution, on both the v2 package and the probe.
- Every probe run was read-only. Evidence is masked (party and firm names replaced; leak scan 0 hits).
- The **stop rule worked as intended**: when the environment became uncertain, nothing was attempted.
- The blank Sale tab is still open; you need to close it manually without saving.
- Planned risks that remain for the rerun:
  - **Low-stock dialog:** "Sample Item" stock is −10 and "Show Low Stock Dialog" is ON, so entering a quantity may raise a dialog. That would be a STOP point.
  - **Automatic party messages:** they only fire on Save, which is never done.

## 7. Evidence
`E:\vyaparDOC\experiments\exp1-sale-entry\`
- `Probe-SaleEntry.ps1`: read-only probe (passes the safety gate)
- `evidence/P0-baseline.json`, `evidence/P0b-after-tool-block.json`, `evidence/P0c-final-state.json`: field values, focus, overlays, visual check, header texts (masked)

## 8. Recommendation for the next attempt
1. **Restart the Claude desktop app** (or reboot), unlock, open a fresh blank Sale form by hand, and confirm that a computer-use screenshot shows Vyapar *before* starting. Add this as a mandatory pre-flight check: a screenshot must show the Sale form and the probe must say READY.
2. Rerun Experiment 1 unchanged, in this order. The probe runs after every single action, and any deviation means STOP.
   1. Customer: focus check, type lowercase, probe the suggestions, exact single match, click the suggestion, probe for the selection signal.
   2. Item: the same steps.
   3. Qty: type `1`, then probe rate, amount and total.
3. If computer-use stays unreliable, consider the alternative of a **separately reviewed, gated input module**: SendInput keystrokes only into a UIA-verified focused element of the verified VyaparApp window, with the v2 deny-list enforced. It needs your explicit approval because it adds input capability to this codebase for the first time.
4. Keep Save, Print and Share out of scope. No voice parser yet.

The v2 report was **not changed**: nothing in this run contradicted it. The one new fact, that the input channel can be lost after a session lock, belongs to the experiment layer.
