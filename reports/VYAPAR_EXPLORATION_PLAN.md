# Vyapar Exploration Plan

Status: **tooling built, NOT yet run.** Nothing in this document describes the real Vyapar installation. Everything about Vyapar below is a question to be answered by running the package on the billing PC.

## 1. Setup

| | |
|---|---|
| Development PC | Claude Code runs here. Vyapar is **not** installed here. |
| Billing PC | Windows 11 with Vyapar Desktop. Not connected to the dev PC. |
| Transfer | USB / pen drive only. |
| Package | `E:\vyaparDOC\scripts\VyaparExplorer\` (copy this folder to the billing PC) |
| All research output | `E:\vyaparDOC` only. Nothing is written to `E:\HOP`. |

## 2. What the package does

`Run-Explorer.ps1` (Windows PowerShell 5.1, built-in, no installs, no internet) performs:

1. **Safety self-check.** Scans its own scripts for any construct that could click, type, save, print, delete, send input or touch the network. Aborts if one is found.
2. **Environment discovery (read-only).** Vyapar process names and PIDs, executable path and file version, uninstall-registry entry, install-folder file *names* (not contents), Win32 top-level windows and child-window classes, and technology hints (e.g. Chromium/Electron, WPF, WinForms, Qt, Java) taken from window classes, install-folder markers and loaded module names.
3. **UI Automation tree capture** for each workflow screen. The user navigates Vyapar by hand; the tool only reads. Per element it records: control type, AutomationId, name, class, framework id, enabled/offscreen/focusable, bounding rectangle, supported patterns, and read-only pattern properties (`Value.IsReadOnly`, expand state, grid row/column counts).
4. **Candidate classification** (`candidates.csv`): editable fields, read-only fields, buttons, dropdowns, tables/lists, tabs, menus, checkboxes, Save/Print-looking controls. Each field gets the nearest left/above label and keyword hints (customer, item, qty, rate, tax, payment, ...).
5. **Optional screenshots** (`-Screenshot`, off by default, flagged private).
6. Writes `summary.txt` and a ZIP of the run for transfer.

### Workflow stages the guided mode asks for

01 Home, 02 Sale menu expanded, 03 Sale Invoices list, 04 New Sale Invoice (empty), 05 Business/company selector, 06 Customer dropdown open, 07 Item area, 08 Tax and totals, 09 Payment area, 10 Save/Print footer, plus any extra labelled screens (for example an item dropdown that is open).

### How this covers the 17 discovery items

| # | Item | Where it is answered in the output |
|---|---|---|
| 1-2 | Process names, executable path | `environment/processes.json`, `executables.json` |
| 3-4 | Main window, hierarchy | `environment/win32-windows.json`, `ui-tree/<stage>/w*.json` (Id/ParentId/Depth) |
| 5-9 | UIA elements, control types, AutomationIds, names, patterns | `ui-tree/<stage>/w*.csv` |
| 10-13 | Editable fields, buttons, dropdowns, tables/lists | `ui-tree/<stage>/candidates.csv` (Category column) |
| 14-16 | Invoice screens, customer/company/item selection, qty/rate/tax/payment | stages 04-09, `FieldHints`, `LeftLabel`, `AboveLabel` |
| 17 | Save/Print detectable | stage 10, category `SaveOrPrintLabel` (detection by label only; never invoked) |

## 3. Safety design

The tool cannot invoke Save or Print, because it contains no code that invokes anything.

- Reads only element properties and pattern *properties*. No pattern action method is called anywhere. No mouse or keyboard synthesis. No focus change. No window messages.
- Never reads field text values. Names of list/grid/tree rows and any text containing 4 or more digits are masked. Tables are sampled (first 12 rows).
- Never reads the Vyapar database, company files or AppData.
- The only native calls are `user32` window queries (enumerate, title, class, rectangle).
- No network, no installs, no registry/file writes outside its own `output` folder.
- The user must type `YES` before an interactive run, and is told never to press Save/Print/Delete and to leave the empty invoice form with Cancel/Back.

### Known side effects and risks (disclosed, not hidden)

- **Accessibility mode.** If Vyapar is built on Chromium/Electron (unconfirmed), reading UI Automation can make it enable its accessibility tree. Harmless, but the app may feel slower while the tool runs.
- **Opening "New Sale Invoice".** Opening an empty form should not create data, but we do not know whether Vyapar reserves an invoice number on open. The user should leave via Cancel/Back and check the invoice list afterwards.
- **Window titles** are recorded and may contain the business name. Plain labels and button names are kept.
- **Administrator mismatch.** If Vyapar runs elevated and the tool does not, Windows hides its controls and the result will look falsely empty.
- **Hints are not conclusions.** Technology hints come from class names and file names and may be wrong.

## 4. Verification status of this tooling

| Check | Result |
|---|---|
| ASCII-only source (avoids PS 5.1 encoding problems) | Done, passed |
| Bracket / here-string balance | Done, passed |
| Forbidden-construct scan (same pattern list the tool uses at startup) | Done, 0 hits |
| No PS 7-only syntax (`?.`, `??`, `&&`, ternary) | Done, none found |
| Real PowerShell parse (`Parser::ParseFile`) | **Not done.** My workspace has no PowerShell, the dev PC's local shell could not start (low free disk space), and running a downloaded PowerShell was blocked. |
| Execution of any script | **Not done** |
| Behaviour against Vyapar | **Not possible** (Vyapar is on the other PC) |

The first run on the billing PC is therefore also the first real test of the scripts. If PowerShell reports a syntax error, bring back the message; do not edit the files.

## 5. Procedure

1. Copy `E:\vyaparDOC\scripts\VyaparExplorer\` to the USB drive.
2. On the billing PC: copy it to e.g. `C:\VyaparExplorer`; run `Get-ChildItem -Recurse | Unblock-File` in that folder if Windows blocked the files.
3. Open Vyapar, load the company, show Home.
4. Run `Run-Explorer.cmd` and follow the prompts (details in `README.txt`).
5. Bring back `output\VyaparExplorer-<timestamp>.zip`.
6. On the dev PC, unzip into `E:\vyaparDOC\findings\run-<timestamp>\` (move any screenshots into `E:\vyaparDOC\screenshots\`).

## 6. Next step after the run

Analysis produces `E:\vyaparDOC\reports\VYAPAR_UI_AUTOMATION_REPORT.md`, which will answer, from evidence only:

- Can Vyapar be controlled through UI Automation?
- Which invoice controls are accessible, and which fields can be identified reliably or not?
- Does it expose useful AutomationIds and names?
- Are dropdown selections accessible?
- Can Save/Print be detected safely?
- Where would keyboard automation be needed, and where OCR/vision?
- What is the safest automation strategy?

None of these is answered yet.

## 7. Folder structure under `E:\vyaparDOC`

```
E:\vyaparDOC\
  reports\       this plan, later the UI automation report
  screenshots\   private screenshots brought back from the billing PC
  ui-tree\       curated UI tree extracts
  logs\          explorer logs
  scripts\       VyaparExplorer package (source of what goes on the USB drive)
  findings\      raw returned runs (run-<timestamp>)
```
