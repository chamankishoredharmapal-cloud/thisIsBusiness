# Vyapar Automation – Performance Fix

Date: 2026-11-25 · Engine: `E:\vyaparDOC\automation\` (Python, local UIA + keyboard, no cloud, no screenshots)

## Result

| | |
|---|---|
| **Original total runtime** | Single-item test **did not complete**. It failed at customer verification after **7.8 s**. The part it did finish (start → customer selected) took **2,539 ms**. |
| **New total runtime** | Single item (Sample Item 2 × 100): **2.2 s** · two rows (total 500): **2.8 s** · three rows incl. add-row (total 650): **3.7 s**. All end at READY_FOR_APPROVAL, all unsaved. |
| **Improvement** | Same span (start → customer selected): 2,539 ms → **940 ms (2.7× faster)**. Per safety-checked poll: ~166 ms → ~16 ms (**10×**). Per field read: ~150 ms → **0.2–2.5 ms**. The full bill now finishes; before, it never did. |
| **Slowest operation (before)** | Every wait and verify. Each poll did a **full raw UIA tree walk** of the Vyapar window (`observe()`: ~230 nodes, 118 ms walk + 39 ms native-window scan ≈ 166 ms). Every step polled it several times. |
| **Root cause** | My own implementation, not Vyapar and not sleeps: (1) full-tree rescans to read one value; (2) native-dialog detection enumerated *every desktop window* through UIA (39 ms) on every poll; (3) a wrong "customer selected" signal (Billing Address), which made the run wait out its timeout and fail. No fixed sleep ≥ 1 s existed (largest was 50 ms). No screenshots or coordinates are used. |
| **Fix applied** | Targeted UIA instead of tree walks: held element references verified live (AutomationId + rect re-read, re-resolved if stale), single-element `FindFirst` by AutomationId, one `ListItem` query for suggestions, one `Window` query for in-page dialogs, Win32 `EnumWindows` for native dialogs (0.4 ms). Polls every 20 ms. The full tree walk was removed from the normal path. The customer check now uses the real proof: list closed + exact value, then the **tab renamed to the party** after blur. The final total waits for Vyapar's total to settle on the independently computed figure. Normal mode prints one timing table; `--debug` prints the step log. |
| **Why it is safe** | No check was removed. Each one is now done with a cheaper read. The full check (foreground, native dialogs, in-page dialogs, Sale form still present, emergency stop) still runs on **every poll**. Exact-match / exactly-one / no "Add Party/Item" rules, the verified highlight before a gated Enter, focus verification before every key, deny-list (Save/Print/Share/e-Invoice/Add Party/Add Item/Settings), the SAVED block, and the independent line + total calculation are unchanged. The final step re-reads every line and every existing row and confirms no extra rows were filled. Offline tests: **42/42 pass** (incl. static checks: only `safety_guard` can send keys, one gated Enter, no mouse, no SAVED transition, no sleeps ≥ 1 s). The dialog detector was proven live on Vyapar's "changes will be discarded" prompt. The total check caught a real race (total read before Vyapar had recalculated) before the settle-wait was added. |
| **Remaining bottleneck** | **Vyapar itself**, measured: Sale form render after Alt+S ≈ 270 ms until the customer field exists, plus ≈ 350 ms until rows/total are ready. Autosuggest filtering ≈ 140 ms (customer) and 150–200 ms (item). Customer commit (tab rename on blur) ≈ 210 ms. Footer total recalculation ≈ 350–400 ms after the last change. Together that is ~1.4 s of the 2.2 s run. My own queries are ~11–16 ms each. |

## Measured single-item run (final code)

```
OPERATION                             START      END   DUR ms  METHOD
detect Vyapar                             0       60       60  toolhelp + UIA root windows
bring Vyapar foreground                  60       60        0  SetForegroundWindow / verify
open Sale                                60      328      267  safety check, ALT+S, poll party field (FindFirst)
verify Sale form                        328      681      353  poll rows + total field, safety check
type customer                           698      702        4  SendInput unicode (gated)
wait customer suggestions               702      841      139  poll field value + ListItem query
select customer                         841      940       99  exact match + verified Down highlight + gated Enter
commit + verify customer                969     1181      211  UIA focus item0, wait tab renamed to party
type item                              1253     1257        4  SendInput unicode (gated)
wait item suggestions                  1257     1440      183  poll field value + ListItem query
select item                            1440     1545      105  exact match + verified Down highlight + gated Enter
enter quantity row 0                   1579     1672       93  UIA focus + End/Backspace + SendInput, wait amount
enter rate row 0                       1672     1687       15  (already 100: read-back only)
read + verify line row 0               1687     1717       30  targeted reads + calc
read total                             1717     2137      420  waits for Vyapar's footer total to settle
verify total                           2137     2198       61  re-verify all lines/rows + independent calc
```
(Small steps omitted. The full table is printed on every run and saved in `automation\runs\run-*.json`.)

Against the targets: Open Sale 0.62 s (<2) · Customer 0.50 s (<2) · Item 0.40 s (<2) · Qty/rate 0.11 s (<1) · Verification 0.51 s (<1) · **Total 2.2 s** (<10).

## Bugs found and fixed on the way
1. Text nodes are only exposed in the UIA **raw** view, so suggestion texts were invisible → the raw view is now used for suggestion reads.
2. Highlight detection: Vyapar marks the active row with a generated `jss` class → it is now read from UIA `IsSelected` (aria-selected).
3. Item list: Chromium reports the highlighted row (aria-activedescendant) as the UIA focus → the guard accepts exactly that row of the target list, nothing else.
4. A 45×25 transparent no-activate Vyapar overlay was flagged as a dialog → transparent/no-activate windows are ignored, because they cannot take input.
5. The UIA Invoke pattern call was broken (it would have broken add-row) → fixed. Add-row is now proven live (row 2 created and verified).

## Run a bill
```powershell
E:\vyaparDOC\automation\run-sale.cmd E:\path\to\invoice.json
```
Add `--debug` for the detailed step log. Input format: `automation\examples\invoice.example.json`. Emergency stop: Pause key, Scroll Lock ON, Ctrl+C, or clicking any other window. The engine never saves.
