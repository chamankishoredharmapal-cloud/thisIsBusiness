# Installing Vyapar Commands on a new computer

> **OBSOLETE / UNSAFE:** the `vyaparDOC-TRANSFER` folder and `vyaparDOC-TRANSFER.zip` described below were
> built before the Phase 2.5 security hardening. They are quarantined under
> `release/_QUARANTINE_OBSOLETE_2026-12-01/` and must not be used or shared. Do not follow this transfer
> procedure until a new release is rebuilt from the current HEAD and approved by the owner. See
> `PROJECT_STATE.md`.

This guide is for anyone setting up the voice assistant for Vyapar on another Windows computer. It takes about
15–20 minutes. You need to be at the computer, because some steps need your own Wispr account and your own clicks.

**What the assistant does:** you speak a sale into **Wispr Flow**. Wispr types the sentence into a small
*Vyapar Commands* window, and the bill is filled in **Vyapar** for you. **It never saves, prints, shares or
deletes a bill.** You check the bill and press **Save** in Vyapar yourself.

---

## 1. Before you start

| You need | Notes |
|---|---|
| Windows 10 or 11 | |
| **Vyapar desktop**, with your company opened at least once on this computer | Tested with Vyapar 37.1.0. Your company data stays in Vyapar; nothing is copied from the other computer. |
| Internet connection | Only for installing Python and Wispr Flow if they are missing. |
| A **Wispr Flow** account | Sign in with your own account. Accounts and settings are never copied from another computer. |
| A microphone | The one Wispr Flow will use. |

You do **not** need administrator rights. Setup installs Python (if missing) and Wispr Flow (if missing) for your
Windows user only, after asking you.

## 2. Receive the folder with Nearby Share

1. On **both** computers open **Settings → System → Nearby sharing** and choose **Everyone nearby** (or **My devices
   only** if both computers use the same Microsoft account). Bluetooth and Wi-Fi must be on.
2. On the old computer, right-click the folder **`vyaparDOC-TRANSFER`** → **Share** → pick the new computer.
   If Windows won't share a folder directly, right-click it → **Compress to ZIP file** and share the ZIP instead.
3. On the new computer, click **Save** when the notification appears. Files arrive in your **Downloads** folder.

## 3. Put the folder in its place, and unblock it (Smart App Control)

Files received from another computer are marked by Windows as "from another device". With **Smart App Control**
switched on, Windows then refuses to run `.cmd` files such as `Setup.cmd`. You see *"Smart App Control blocked a
file that may be unsafe"*, or *"Dangerous file extension from the web"*. This was reproduced and fixed on the
development PC. The fix keeps Smart App Control **on**: you tell Windows these are your own files with its
**Unblock** step. Do this only for the folder you sent yourself.

**If you received a ZIP (recommended):**
1. Move the ZIP to where you want the program, for example `C:\`.
2. Right-click the ZIP → **Properties** → at the bottom, tick **Unblock** → **OK**.
3. Right-click the ZIP → **Extract All…** → for example `C:\VyaparCommands`. Everything extracted is unblocked.

**If you received the folder:**
1. Move the folder to a simple place, for example **`C:\VyaparCommands`**. Avoid OneDrive-synced folders like
   Desktop and Documents.
2. Click **Start**, type **PowerShell**, and open **Windows PowerShell**. Paste this line (change the path if your
   folder is elsewhere) and press **Enter**:

   ```powershell
   Get-ChildItem -LiteralPath "C:\VyaparCommands" -Recurse | Unblock-File
   ```

   Nothing is printed when it works.

Then open the folder. You should see `Setup.cmd`, `StartVoice.cmd`, `CheckSystem.cmd`, `RefreshBusinessIndex.cmd`,
`UNINSTALL.cmd` and the folders `voice` and `automation`.

Do **not** turn off Smart App Control: once it is off, Windows does not let you turn it back on without
reinstalling Windows, and the program doesn't need it off.

## 4. Open Vyapar

Start **Vyapar** and open **your company**: the one the voice assistant should work on. Leave Vyapar open.

## 5. Run Setup.cmd

Double-click **`Setup.cmd`**. A black window opens and works through these steps. Read what it says and answer
when it asks.

| Step | What Setup does | What you do |
|---|---|---|
| **A/B Windows and Python** | Checks Windows and looks for Python 3.10 or newer. If Python is missing, it offers to install **Python 3.13** from python.org for your user only. | Press **Y**. Windows may show Python's licence. |
| | Creates the assistant's own Python environment inside the folder. | Nothing. |
| **C Vyapar** | Finds the Vyapar program and its version. | If it says *not found*, install Vyapar first. |
| **D/E Company** | Lists the Vyapar companies on **this** computer by their firm names, and asks which one to use (or asks you to confirm if there is only one). | Type the number, or **Y**. If none is found, open/create your company in Vyapar and run Setup again. |
| **F Business Index** | Reads your customers, items and firms from Vyapar in **read-only** mode into the folder `data\`. It never changes Vyapar. | Nothing. |
| **G Wispr Flow** | Checks whether Wispr Flow is installed. If it is, it is left alone. If it is missing, Setup asks whether to download the **official** installer (`https://dl.wisprflow.ai/windows/latest`), checks it is complete and digitally signed by Wispr, and then starts it. | Press **Y**, then click through the Wispr installer yourself. If Windows asks *"Do you want to allow this app…"*, that question is for you. When the installer has finished, go back to the black window and press **Enter**. |
| **H Wispr sign-in** | Starts Wispr Flow and pauses with a list of things to do in Wispr. | In Wispr Flow: **sign in with your account** · **allow the microphone** and pick it · language **English** · open **Settings → Shortcuts → Push to talk** and note the key (for example **Caps Lock**) · try it once in **Notepad** (hold the key, speak, release; the words must appear). Then press **Enter** in the black window. Setup then shows the shortcut it found. |
| **I Dictation test** | Opens a small test window with a text box. | Hold the Wispr key, say *"testing one two three"*, and release. Setup shows **"Wispr typed into the box"**. If nothing arrives within 2 minutes or you press *Skip*, Setup marks dictation as **not verified**. |
| **J/K Checks** | Checks UI Automation, the Vyapar screen, Wispr and the Business Index, and runs an offline self-test. Nothing is typed into Vyapar. | Nothing. |
| **L Result** | Ends with **READY** or **NOT READY** and a list of `[OK]`, `[WARN]` and `[FAIL]` lines. | Fix every `[FAIL]` (see section 8) and run Setup again. Read every `[WARN]`. |

The result is also saved in `voice\logs\system-check.txt`.

## 6. Start the voice assistant (every day)

1. Open Vyapar with your company.
2. Double-click **`StartVoice.cmd`**. It starts Wispr Flow if needed, and opens the small **Vyapar Commands
   (Wispr)** window at the top right.
3. The line above the box must be **green: "● Ready - Wispr will type into this box"**. If it is orange, click once
   inside the box.
4. Hold the **Wispr key**, say for example *"Make a sale for ‹customer›, 2 ‹item› at 350 each"*, and release.
   The sentence appears in the box and the bill is filled in Vyapar.
5. Check the bill in Vyapar, then **press Save yourself**.

What you can say is in **`COMMANDS.md`** (full reference) and **`VOICE_COMMAND_GUIDE.md`** (short guide for
staff).

## 7. Check that everything works (first day)

Work through **`ACCEPTANCE_CHECKLIST.md`**. It takes 10 minutes and covers real dictation, a one-item bill, a
multi-item bill, a question when something is unclear, creating a new item, and cancelling. **Never press Save
during the checklist.**

Any time later, **`CheckSystem.cmd`** re-checks everything without changing anything.
After adding customers or items in Vyapar, the list is refreshed automatically the next time `StartVoice.cmd`
starts, or right away with **`RefreshBusinessIndex.cmd`**.

## 8. Common problems and fixes

| Message / problem | Fix |
|---|---|
| `Python 3.10 or newer was not found` and the install fails | Install **Python 3.13** from https://www.python.org/downloads/windows/ (keep **"tcl/tk and IDLE"** ticked, tick **"Add python.exe to PATH"**), then run Setup again. |
| `Python is missing Tk` | Reinstall Python with **"tcl/tk and IDLE"** ticked. |
| `Vyapar desktop app: not found` | Install Vyapar from vyaparapp.in, open your company once, and run Setup again. |
| `Vyapar company file: none` | Open (or create) your company in Vyapar on this computer. The company is **never** copied from another computer. |
| `version … automation was tested on 37.1.0` | Not an error. Do the acceptance checklist carefully before real use. |
| `Wispr Flow download failed` | Check the internet connection, or download Wispr Flow yourself from **https://wisprflow.ai**, install it, and run Setup again. |
| `installer's digital signature is not valid` | Setup did **not** start it. Download Wispr Flow yourself from https://wisprflow.ai. |
| `Wispr dictation test: no text arrived` | Is Wispr signed in? Is the microphone allowed and chosen in Wispr? Does dictation work in Notepad? Are you holding the key shown under *Wispr push-to-talk shortcut*? Then run Setup again. |
| The window's line is **orange** | Click inside the box before speaking. Wispr types wherever the keyboard is. |
| *"Vyapar firm is X. Switch it in Vyapar first."* | Select the right firm in Vyapar. Firm switching is not automated. |
| *"Paused. Vyapar lost focus."* | Don't use the mouse or keyboard while the assistant is typing into Vyapar. Say the command again. |
| *"There's a dialog open."* | Close the dialog in Vyapar yourself, then continue. |
| *"Smart App Control blocked a file that may be unsafe"* when you double-click `Setup.cmd` (or another `.cmd`) | The received files still carry Windows' "from another device" mark. Do the **Unblock** step in section 3, then double-click `Setup.cmd` again. Keep Smart App Control on. |
| Windows blocks `Setup.cmd` ("Windows protected your PC", SmartScreen) | Same cause. Do the Unblock step in section 3. |

## 9. Uninstall safely

Double-click **`UNINSTALL.cmd`** and press **Y**. It removes, from this folder only:
- the assistant's Python environment;
- the local settings;
- the Business Index (`data\`);
- caches, and optionally the logs.

It **never** touches Vyapar, your company data, Wispr Flow or Python. Delete the folder afterwards to remove
everything. To remove Wispr Flow or Python too, use **Windows Settings → Apps**.
