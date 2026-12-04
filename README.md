# vyaparDOC — voice commands for Vyapar

Speak a command in **Wispr Flow**; a small command window turns the sentence into a strict, validated command and
carries it out through Vyapar's own screens. Nothing writes to the Vyapar company file directly.

```text
Wispr Flow  (hold Wispr's own shortcut, speak, release — the only speech recognizer)
    ↓
Voice transcript  (typed by Wispr into the command box)
    ↓
Command interpreter  (deterministic rules + Business Index names; never guesses — asks instead)
    ↓
Strict command JSON  →  validator (operation registry: fields, types, consistency)
    ↓
Safety  (security level from the registry: SAFE · CONFIRM = manual APPROVE click · AUTH + CONFIRM = typed password + manual CONFIRM click;
         activation switches for Phase 2 operations; audit trail)
    ↓
Vyapar UI automation  (the existing deterministic engine, through its InputGate)  ·  read-only company-file reads
    ↓
Verification  (read back from Vyapar; success only when verified)  →  command window result
```

| Start here | |
|---|---|
| Install on a computer | [`PRODUCTION_SETUP.md`](PRODUCTION_SETUP.md) |
| What you can say | [`VOICE_COMMAND_GUIDE.md`](VOICE_COMMAND_GUIDE.md) (short) · [`COMMANDS.md`](COMMANDS.md) (complete, with status of every command) |

**What works today** (see `COMMANDS.md` for the exact status of each command):
- Building sale bills by voice — never saved automatically; you press Save in Vyapar.
- Questions about saved bills, payments, outstanding amounts, today's sales and customer balances — read-only from
  the company file.
- Creating items and customers (with a manual APPROVE click), searching and showing them.

**Designed but not switched on** (refused until a supervised live test and the owner's authorization): changing the
firm, opening a saved bill in Vyapar, marking bills paid / partly paid / unpaid, deleting bills (typed password + manual CONFIRM click).

**Local data & retention:** `data/`, `voice/logs/`, `voice/runs/`, `voice/backups/`, `dashboard/data/` and
`%LOCALAPPDATA%\VyaparDOC\state\` stay local to this PC and are never committed, zipped or shared. See
`SECURITY_POLICY.md` §9 for retention and safe cleanup.

**Folders:** `voice\vvoice` (command window, interpreter, registry, executor, security) · `automation\vyapar_operator`
(Vyapar UI engine) · `dashboard` (read-only reporting dashboard and connector) · `voice\test`, `automation\test`,
`dashboard\test` (offline tests).

**Tests (offline, simulated Vyapar):**
```
cd voice
.venv\Scripts\python.exe test\test_operations.py
```
The other suites in `voice\test` and `automation\test` run the same way; `dashboard` uses
`python -m unittest test.test_dashboard`. Offline tests prove the logic, not live Vyapar behaviour.
