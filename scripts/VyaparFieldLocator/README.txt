VYAPAR FIELD LOCATOR  v1.0.0   (READ-ONLY diagnostic)
=====================================================

PURPOSE
  Reports whether every control of the Vyapar New Sale Invoice form can be located reliably
  through Windows UI Automation: firm selector, customer, invoice number/date, item rows,
  qty, rate, discount, tax, line amount, round-off, total, received, payment type, balance,
  Save, Print (and the other Save-menu actions), close buttons.

WHAT IT NEVER DOES
  - no mouse clicks, no keyboard input, no typing or setting values
  - no keyboard-focus changes, no expanding/selecting/toggling, no window activation
  - no Save, Print, Share, Delete or any other action; no Vyapar settings or data touched
  - it ignores the hidden automation-flagged Chromium that Vyapar starts as a helper
  - it scans its own code before every run and refuses to start if a forbidden construct
    is found (safety\forbidden-patterns.txt)

HOW TO RUN
  1. Start Vyapar with the TEST company. Open a New Sale Invoice yourself and arrange the
     screen as you want it inspected (e.g. empty form, or after you added a test item).
     Close any open dropdown/menu first (Esc) - open popups hide the form from UI Automation.
     The Vyapar window must not be minimized.
  2. Double-click Run-FieldLocator.cmd
     or in PowerShell:  powershell -NoProfile -ExecutionPolicy Bypass -File .\Run-FieldLocator.ps1 -Label empty-form
  3. Read output\locate-<timestamp>-<label>\summary.txt

  Useful runs (take one per state, each with a -Label):
     empty-form          New Sale Invoice just opened
     with-item           after YOU added one test item line by hand
     save-menu-open      after YOU opened the "Save or share" arrow menu (do not pick anything)

OPTIONS
  -Label name          name of the run folder
  -RevealValues        show real names/values instead of masking (private; avoid)
  -ExePath path        exact VyaparApp.exe path if several installs exist
  -FromExplorerJson f  analyse a VyaparExplorer ui-tree JSON instead of the live app (offline)

EXIT CODES
  0 all required controls found exactly once   2 no usable Vyapar window
  1 safety self-check failed                   3 form not visible / missing / duplicate controls
  4 unexpected error

STATUS VALUES
  FOUND        exactly one match            DUPLICATE   more than one match (ambiguous)
  MISSING      required/expected but absent NOT-PRESENT  conditional control absent in this state
  UNVERIFIED   cannot be inspected without interaction (menu closed / hidden by popup)
  NO-FORM      no sale form detected

OFFLINE SELF-TEST (no Vyapar needed)
  powershell -NoProfile -File .\tests\Test-OfflineFixtures.ps1
