# Vyapar Commands: installing on a new computer

**What it does:** you speak a sale in Wispr Flow. Wispr types the sentence into a small *Vyapar Commands* window,
which fills the bill in Vyapar for you. **It never saves, prints, shares or deletes a bill.** You check the bill
and press **Save** in Vyapar yourself.

**What you need on the computer:**

| Needed | Why | Notes |
|---|---|---|
| Windows 10 or 11 | | |
| **Vyapar desktop** (tested: 37.1.0) with your company opened at least once | the bills are made in Vyapar | Your existing company is used. Nothing is copied in or out. |
| **Wispr Flow** + your own Wispr account | the only speech recognizer | Your Wispr account and settings do **not** come with this folder. |
| **Python 3.10 or newer** (python.org) | runs the command window | `Setup.cmd` offers to install Python 3.13 for you (for this Windows user only, no administrator rights). |

No administrator rights are needed. No Python packages are downloaded: the one extra library (comtypes 1.5.0) is
already inside the folder.

---

## 1. Copy the folder

Copy the whole `vyaparDOC` folder (or unzip `vyaparDOC-<date>.zip`) anywhere you like, for example
`C:\vyaparDOC` or `D:\Shop\vyaparDOC`. The drive and folder name don't matter, and neither does the Windows user.

## 2. Install Wispr Flow (once per computer)

`Setup.cmd` does this for you if Wispr Flow is missing. It offers the official installer
(`https://dl.wisprflow.ai/windows/latest`), checks it is complete and signed by Wispr, and starts it for you to
click through. Then it guides you through sign-in and a dictation test (see **NEW_PC_SETUP.md**). To do it by hand:

1. Go to **https://wisprflow.ai**, sign in (or create your account) and download **Wispr Flow for Windows**.
2. Install it and follow its first-run steps:
   - allow the **microphone**, and pick the microphone you will use;
   - do the short tutorial, so that dictation works in, for example, Notepad.
3. In Wispr **Settings → Shortcuts → Push to talk**, note the key (for example **Caps Lock** or **Ctrl + Win**).
   You hold this key while you speak. `CheckSystem.cmd` also shows it.
4. Recommended settings:
   - language **English**;
   - turn **off** any "press Enter after dictation" option;
   - in **Dictionary**, add your customer and item names so Wispr spells them the way Vyapar does.

## 3. Run Setup.cmd (once)

Double-click **`Setup.cmd`**. It:

1. checks Windows;
2. finds Python 3.10+, or offers to install Python 3.13 (answer **Y**; winget shows Python's licence);
3. creates the project's own Python environment `voice\.venv`. A copied `.venv` never works on another PC, so it
   is always made fresh;
4. finds **Vyapar** and your **company file** (`%APPDATA%\Vyaparapp\BusinessNames\*.vyp`). If there are several
   companies, it lists their firm names and asks which one to use;
5. writes the local settings `voice\config.json` and the firm guard `automation\config\test_guard.json`. From then
   on the automation only works when Vyapar shows one of **your company's firms**;
6. checks Windows UI Automation, Vyapar, Wispr Flow and its shortcut, and runs an offline self-test;
7. ends with **SETUP COMPLETE** or a list of `[FAIL]` lines.

Run it again any time: after adding a firm, after switching company, or after moving the folder.

**Business Index.** Setup also builds `data\` (firms.json, customers.json, items.json, business-index.json). It's a
local list of your firms, customers and items, read from the company file **read-only**, so spoken names are
matched to your real names (for example "Ramraju" → "Ram Raju"). It is refreshed automatically every time
StartVoice.cmd starts. After adding customers or items in Vyapar while the window is open, run
**`RefreshBusinessIndex.cmd`**. Extra spoken names go in `data\aliases.json`, for example
`{"customers": {"Ram Raju": ["ramu"]}}`, and are kept across refreshes. The `data\` folder stays on this computer:
it is never part of the package, and UNINSTALL removes it.

## 3b. Set the password for sensitive operations (once)

Double-click **`SetPassword.cmd`** and type a password twice (at least 6 characters). It protects operations that
change saved records the most, such as deleting a bill. Only a salted hash is stored, in `voice\auth.json` on this
computer; the password itself is never saved, logged or copied with the folder. Run it again to change the password.
`CheckSystem.cmd` shows whether a password is set.

The password is always **typed by hand** in the yellow password box of the command window. A spoken, dictated or
pasted password is never used.

## 4. Start and use it every day

1. Open **Vyapar** with your company.
2. Double-click **`StartVoice.cmd`**. It starts Wispr Flow if needed and opens the *Vyapar Commands* window at the
   top right.
3. The line above the box must be green: **"● Ready - Wispr will type into this box"**. If it is orange, click
   once in the box.
4. Hold Wispr's key, say for example *"Make a sale for Ram Raju, add two dhoti at three hundred fifty each"*, and
   let go. Wispr types the sentence into the box and the bill is filled in Vyapar.
5. Carry on with *"Add one more dhoti"*, *"Check the bill"*, *"Read total"*, *"That's all"*. The full list is in
   `VOICE_COMMAND_GUIDE.md`, or say *"Help"*.
6. **Check the bill in Vyapar and press Save yourself.**

Things to know:
- **Items not in Vyapar yet** are offered first ("... Create it as a new item ...? Yes or no"). Only after you say
  yes is the item created, with IGST 5%, Pieces, HSN 5407, the name you said and the rate you said. Similar or
  unclear names are asked about, never guessed.
- If a sentence has two quantities or two rates for one item, or a number it can't place, **nothing** is added and
  it asks you to say that item again.
- **New customers** are only created after you approve them.
- **New bill rows** get IGST 5% unless you say another rate (*"GST 12%"*).
- **Wispr types wherever the keyboard is.** If you clicked into Vyapar, click back in the box (green line)
  before dictating.
- You can also **type** a command in the box and press **Enter**.
- **Questions about saved bills** (*"How much is pending on bill 25?"*, *"Show unpaid bills"*, *"Today's sales"*,
  *"How much does Ram Raju owe?"*) are answered from your company file, read-only. Nothing is changed.
- **Creating an item or customer on its own** (*"Create item Woollen Cap, price 150"*, *"Create customer Ravi
  Traders, no GST"*) needs no bill to be open in Vyapar and asks **yes or no** first.
- The window shows the **Command** it understood, the **Firm**, the **Status** and what was **Verified** in Vyapar.
- **Saving a new item or customer needs your click.** Saying "yes" only fills Vyapar's form; a green panel shows what will be saved and you click **APPROVE** (or **Reject**). Speaking never saves anything.
- A red bar appears if the **emergency stop** was used (click **RESUME** when it is safe) or if a change has an **unknown result** (check Vyapar, then click **I checked - reconcile**). Nothing else is changed until you do.
- Before a supervised test, double-click **`BackupCompany.cmd`**: a verified, read-only copy of the company file goes to `voice\backups`. It never restores anything. See `SECURITY_POLICY.md`.
- **Not switched on yet:** changing the firm, opening a saved bill, marking bills paid / unpaid and deleting bills.
  They are understood, the bill is shown, and the window says they aren't switched on. They stay off until each one
  has passed a supervised test (`voice\config.json` → `live_operations`, all `false`).

## 5. Check that real dictation works (first day)

1. Open Vyapar.
2. Double-click `StartVoice.cmd` and wait for the green line.
3. Hold Wispr's key and say **"Show items"**, then let go. The window should show your item list. This changes
   nothing.
4. For a practice bill, say *"Make a sale for <a customer>, add 1 <an item> at 100"*, then *"Check the bill"*,
   then *"Cancel this bill"*, then *"Yes"*. Nothing is saved.

5. Say **"How much is outstanding?"** and compare the answer with Vyapar's own report. This reads only.
6. Say **"Which firm?"** while a Sale form is open: the answer must match the firm shown in Vyapar.

If the text doesn't appear in the box, see the table below.

## If something is wrong: run CheckSystem.cmd

`CheckSystem.cmd` checks everything again and changes nothing. Its report is saved in `voice\logs\system-check.txt`.

| Message | What to do |
|---|---|
| `Python ... not found` | Run `Setup.cmd` and answer **Y**, or install Python 3.13 from python.org with **tcl/tk** ticked. |
| `Vyapar desktop app: not found` | Install Vyapar and open your company once. |
| `version X - automation was tested on 37.1.0` | Make a practice bill and check every field before real use. |
| `no company file configured` / `does not exist` | Run `Setup.cmd` again. |
| `Wispr Flow not installed` / `not running` | Step 2 above. Sign in to Wispr if it asks. |
| Text doesn't reach the box | The box must be green. Test Wispr in Notepad first. Make sure Wispr's key is held while you speak. |
| `Vyapar shows firm X ... not allowed` | You opened another company. Open the right one, or run `Setup.cmd` to switch. |
| `password for sensitive operations: not set` | Run `SetPassword.cmd` (only needed once deleting bills is switched on). |
| *"Vyapar is saving right now. Ask again in a moment."* | Vyapar was writing its file during a question. Ask again. |
| *"A Sale bill is open in Vyapar…"* when creating an item | Finish or cancel the bill first; a new item is created with no bill open. |

Logs stay on this computer: `voice\logs` and `voice\runs`.

## Uninstall

`UNINSTALL.cmd` removes `voice\.venv`, the local settings and caches, and optionally the logs. It **never**
touches Vyapar, your company data, Wispr Flow or Python. Delete the folder afterwards if you want it completely
gone.

## What is in the folder

| Path | What |
|---|---|
| `Setup.cmd`, `StartVoice.cmd`, `CheckSystem.cmd`, `RefreshBusinessIndex.cmd`, `SetPassword.cmd`, `BackupCompany.cmd`, `UNINSTALL.cmd` | the things you click |
| `PRODUCTION_SETUP.md`, `VOICE_COMMAND_GUIDE.md`, `COMMANDS.md`, `README.md`, `ACCEPTANCE_CHECKLIST.md` | this guide, what to say, the full command reference, the overview, and the first-day acceptance test |
| `dashboard\connector\` | the read-only reader of the company file used for questions about saved bills |
| `voice\vvoice\` | command window, command understanding, safety and state |
| `automation\vyapar_operator\`, `automation\vendor\` | Vyapar UI automation, and the bundled comtypes library |
| `voice\config.template.json`, `automation\config\guard.template.json` | setting templates; Setup writes the real files |
| `requirements.txt` | the exact software requirements |

**Not included, by design:** company files (`.vyp`), anyone's settings, passwords or tokens, logs, test data,
the development tools, and the old local speech recognizer (removed).
