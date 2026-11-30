VYAPAR EXPLORER  v1.0.0   (READ-ONLY reconnaissance tool)
=========================================================

PURPOSE
  Find out how Vyapar Desktop exposes itself to Windows UI Automation: process, window,
  control types, AutomationIds, names, supported patterns, and whether the invoice screen
  is readable. It does NOT automate anything.

WHAT IT NEVER DOES
  - never clicks, types, saves, prints, edits or deletes anything in Vyapar
  - never reads Vyapar's database, company files or AppData
  - never reads the TEXT VALUE typed in any field
  - never uses the network, never installs anything, never changes settings
  - the package scans its own code before every run and refuses to start if any
    click/type/save/print/delete construct is found.

WHAT IT DOES CHANGE (be aware)
  - It writes files into the "output" folder next to this README (and nowhere else).
  - Reading the UI Automation tree can make a Chromium/Electron-based app switch on its
    accessibility mode and build its accessibility tree. This is harmless but may make the
    app slightly slower while the tool runs. Close the tool when finished.

REQUIREMENTS ON THE BILLING PC
  - Windows 11 with built-in Windows PowerShell 5.1 (nothing to install).
  - Vyapar Desktop running, a company open, the same Windows user that runs Vyapar.
  - If Vyapar was started "as administrator", start this tool as administrator too,
    otherwise Windows hides Vyapar's controls from it.

HOW TO RUN (billing PC)
  1. Copy the whole VyaparExplorer folder from the pen drive to the billing PC,
     e.g. C:\VyaparExplorer  (or run from the pen drive).
  2. If Windows blocked the files (copied from another PC), open PowerShell in that folder and run:
         Get-ChildItem -Recurse | Unblock-File
  3. Start Vyapar, log in, open the company, show the HOME screen.
  4. Double-click  Run-Explorer.cmd
     (or in PowerShell:  powershell -NoProfile -ExecutionPolicy Bypass -File .\Run-Explorer.ps1 )
  5. Follow the prompts. For each stage YOU navigate Vyapar by hand, then press Enter in the
     tool window to capture. Never press Save / Print / Delete. On the New Sale Invoice
     form, do not type anything; leave with Cancel/Back without saving.
  6. When finished, bring back the ZIP created in the "output" folder:
         output\VyaparExplorer-<timestamp>.zip     (also the unzipped run-<timestamp> folder)

USEFUL OPTIONS
  .\Run-Explorer.ps1 -Mode Environment            only find process/install/window info
  .\Run-Explorer.ps1 -Mode Snapshot -Stage name   capture the screen Vyapar shows right now
  -Screenshot          also save window screenshots (MAY CONTAIN PRIVATE DATA; off by default)
  -MaskAllText         also mask the names of plain text/labels (strictest privacy)
  -NoRedaction         do not mask names (not recommended)
  -View Control        smaller tree (default Raw = everything)
  -MaxNodes 8000       allow bigger trees if the default (4000) says "MaxNodes reached"
  -TargetPid 1234      use a specific process id if the name filter finds nothing
  -ProcessNamePattern  regex for the process name (default: vyapar)

PRIVACY
  Control names of list/grid/tree rows and any text with 4+ digits are masked, and large
  tables are only sampled (first 12 rows). Plain labels, button names, AutomationIds and
  window titles are kept - window titles may include your business name. Review the output
  before sharing and store it only under E:\vyaparDOC. Do not upload it anywhere.

OUTPUT LAYOUT (inside output\run-<timestamp>\)
  summary.txt              overview and counts
  run-info.json            machine / PowerShell / options
  logs\explorer.log        full log
  environment\             processes, executables, install info, Win32 windows, technology hints
  ui-tree\<stage>\         w<N>_<class>.json / .csv  = full node list,  candidates.csv = fields/buttons/dropdowns/tables
  screenshots\             only if -Screenshot was used (private!)

IF SOMETHING GOES WRONG
  - "No Vyapar process found": start Vyapar first, or use -TargetPid / -ProcessNamePattern.
  - Tree has very few nodes: bring back the output anyway - that is itself an important finding.
  - Script will not start / safety check fails: do not edit the files; bring back the message.
