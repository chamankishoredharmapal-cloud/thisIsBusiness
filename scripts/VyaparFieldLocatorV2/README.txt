VYAPAR FIELD LOCATOR v2  (2.0.0, READ-ONLY)
===========================================

Locates and classifies the controls of Vyapar 37.1.0 forms: Sale, Purchase, Payment-In, Payment-Out (inferred),
Expense, Add Party, Add Item, Stock Adjustment. Detects dialogs, menus, suggestion lists, coach-marks, the
Open Anything palette, Settings, unknown dialogs, unexpected windows and hidden helper processes, and runs a
screenshot-based fallback for dialogs that UI Automation does not expose.

NEVER: clicks, types, sets values, moves focus, expands, selects, presses shortcuts, saves, prints, imports,
exports or changes settings. A safety gate (safety\forbidden-patterns.txt, 65 patterns) scans the package
before every run and aborts on any hit.

RUN (live)
  1. Open the form in Vyapar YOURSELF (test company). Close dropdowns/menus. Leave Vyapar in front.
  2. powershell -NoProfile -ExecutionPolicy Bypass -File .\Run-LocatorV2.ps1 -Label sale-empty
     (or double-click Run-LocatorV2.cmd)
  3. Read output\locate-<timestamp>-<label>\summary.txt
  If Vyapar is not the foreground window the visual check is skipped (reported as WARN).

RUN (offline)
  .\Run-LocatorV2.ps1 -FromTreeJson <tree.json> [-FromImage <screenshot>]
  Self-test:  powershell -NoProfile -File .\tests\Test-OfflineV2.ps1 [-ImageDir <folder with audit screenshots>]

OPTIONS  -Label, -OutputRoot, -ExePath, -NoVisual, -RevealValues (shows private values - avoid), -Quiet

VERDICTS
  READY (read-only verification)  module identified, all required controls found exactly once, nothing blocking
  INCOMPLETE                      required control missing / pattern missing / row problem
  BLOCKED / STOP                  ambiguous match, ID-name mismatch, any confirm dialog, menu, palette,
                                  settings, unknown dialog, unexplained visual overlay, unexpected window,
                                  or web content not exposed (locked session / loading)
  NO-MODULE                       no known form open
EXIT CODES  0 READY, 1 safety gate, 2 no target window, 3 STOP, 4 NO-MODULE/INCOMPLETE/BLOCKED, 5 error

ACTION POLICY (per control; an AutomationId never makes a control safe)
  entry/selector/toggle  FUTURE-INPUT-CANDIDATE (approval needed)
  display/structure      READ-ONLY
  navigation             NAVIGATION-ONLY (approval needed)
  commit/discard/settings/external/onboarding/unclassified   DENY
