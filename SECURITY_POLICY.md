# Security policy — vyaparDOC voice automation

Established 2026-12-01 (Phase 2.5). This file did not exist before; it was created from the owner's stated
requirements (TODAYs ROADMAP §11–§12, §16, §19, §27 and the Phase 2.5 brief) and the code audit below.

**Priority order: security first, correctness second, features third, speed last.**

## 1. Rules (non-negotiable)

1. The `.vyp` company file is never written directly. All changes go through Vyapar's own screens via the
   deterministic engine (`automation/vyapar_operator`, InputGate). The company file is only ever opened read-only.
2. Voice may **prepare** an operation. It never **commits** a persistent write.
3. Persistent writes need a person:

   | Operation | What commits it |
   |---|---|
   | New item / new customer (standalone or inside a sale) | Vyapar's form is filled and read back, then the **APPROVE click** in the command window |
   | Payment changes, invoice modification, cancellation, deletion | **Password typed by hand** + the **CONFIRM click** (no spoken yes at all) |
   | Saving a sale invoice | **Never by the system.** The person presses Save in Vyapar (hard block: `SAVE_BLOCKED`) |

4. An authorization is single-use, expires (120 s), and is bound to the exact operation, op id, record, money values,
   company identity and prepared preview. Any change voids it. A transcript, typed text, AI response or forged command
   field cannot produce one.
5. Uncertain outcome = `UNKNOWN_OUTCOME`. It is never retried automatically and blocks every further write until a
   person checks Vyapar and reconciles it in the window.
6. The emergency stop (Pause key, Scroll Lock, `automation\STOP`) voids every pending authorization and latches
   automated input off until a person clicks RESUME.
7. Payment, cancellation and deletion run only in a registered **isolated test company**, and only after supervised
   live verification and the owner's explicit authorization. They are off today (`live_operations` all `false`, no
   engine step exists).
8. Unknown or meaningless speech results in NO_ACTION or a clarification. Names, numbers and bill numbers are never
   guessed or silently corrected.
9. Passwords and credentials are never stored in plain text and never logged.

## 4. Mechanisms

* **Registry** (`voice/vvoice/operations.py`): the operation's security level comes from here, never from the command.
* **Executor** (`voice/vvoice/executor.py`): the only path to a handler. Tickets are bound to the command
  fingerprint and op id; `_execute` re-checks ticket, approval, activation, write blockers, binding, then takes
  the write lock and journals.
* **Manual approval** (`voice/vvoice/manual_auth.py`): `approve()` refuses any thread except the Tk main thread.
* **Engine approval** (`automation/vyapar_operator/approval.py`): signed, single-use, 180 s, bound to the
  request + preview fingerprints; `MasterRun.commit` re-reads the form and refuses if it changed.
* **Integrity** (`voice/vvoice/integrity.py`): journal, write lock, company identity, test-company guard.
* **Auth** (`voice/vvoice/auth.py`): PBKDF2-HMAC-SHA256, 600 000 iterations, 16-byte salt; 3 tries per operation;
  5 failures → 5-minute lock, persisted across restarts. While a password is pending, command-box and dictation
  input are rejected; only the password box or the explicit UI Cancel control is accepted.
* **Local file integrity** (`voice/vvoice/file_security.py`): `config.json`, `auth.json`, `auth_state.json` and
  the test-company guard are written atomically with restrictive Windows ACLs (current user + SYSTEM +
  Administrators only).
* **Audit** (`voice/vvoice/audit.py`): every non-read attempt, every password attempt (result only),
  invalidations and reconciliations; password-like fields dropped at any depth.
* **Dashboard API** (`dashboard/api/server.py`): loopback-only bind, per-launch in-memory token injected into the
  HTML, exact Host/Origin/`Sec-Fetch-Site` checks on writes, bounded JSON POST, redacted sync metadata, query
  caps, `commonpath` static containment and security headers. C05: `GET /api/voice` is display only (scrubbed
  status of the command window); `POST /api/estop` with `{"confirm": "STOP"}` can only create the STOP file. Nothing
  over HTTP can approve, authenticate, resume or execute.
* **Protected state** (`voice/vvoice/protected_state.py`, C01): a 32-byte per-user key protected by Windows DPAPI in
  `%LOCALAPPDATA%\VyaparDOC\state` (restricted ACL). It MACs the audit and journal anchors, `auth.json` and the
  lockout state. Used approval nonces are kept there too. A missing or unreadable key fails closed.
* **Integrity anchors** (C01): every audit/journal append moves a MAC'd anchor (record count + rolling SHA-256,
  two-phase so a crash between append and anchor is not mistaken for tampering). Missing, truncated, edited or
  replaced logs - or a log with no anchor - block every persistent write. Only a person can accept the current
  state: the window's warning button, or `python -m vvoice.integrity adopt` (typed YES). The accepted problem is
  recorded in the journal and the audit log. Nothing re-initializes automatically.
* **Operation identity and duplicates** (C01): an op id that ever began never runs again; a write whose exact
  fingerprint already SUCCEEDED is refused; the same payment on the same bill within 15 minutes is refused.
* **Emergency stop** (C05): an always-visible STOP button in the command window, the Pause key, Scroll Lock, the
  STOP file and the dashboard's stop all void pending authorizations at once and latch input off; only the window's
  RESUME (a person, after confirming) clears the latch and removes the STOP file.

## 5. Limitations (honest)

* **Windows administrator / same-user access.** Anyone who runs software as this Windows user — or as an
  administrator — can read process memory, drive the GUI (including the APPROVE button), edit files and replace
  code. The protections here stop speech, transcripts, forged command fields, stray scripts without the in-memory
  key, and mistakes. They do **not** stop a hostile local administrator.
* **The audit log and journal are tamper-evident, not tamper-proof.** C01 anchors detect edits, removed lines,
  truncation, deletion, replacement and copies from another account/PC. Software running as the same Windows user
  can call DPAPI too, so it could rewrite a log AND its anchor consistently, or delete the whole state directory
  together with the logs (that looks like a fresh install). For stronger evidence, copy `voice\logs\audit.jsonl`
  off the machine regularly.
* **Password reset.** A forgotten password is reset by deleting `voice\auth.json` by hand and running
  SetPassword.cmd. A same-user process can do the same; the reset is audited but not prevented.
* **Config switches** (`live_operations`, `mutation_test_company`) are files. Editing them alone activates nothing:
  the engine steps do not exist and the test-company identity check runs against the company file itself. They
  still deserve ACL protection (§6).
* **Speech recognition** is external (Wispr Flow). Misheard names are caught only when they are not exact
  matches. The manual preview approval is the final protection for new records.
* **Password-box paste and injected-input guards (T-08).** While the password box is open, `<<Paste>>`,
  `WM_PASTE`, and a per-user `WH_KEYBOARD_LL` hook (`LLKHF_INJECTED` / `LLKHF_LOWER_IL_INJECTED` / `VK_PACKET`)
  block pasted and software-injected keystrokes while the command window is foreground, and the hook is removed
  on cancel, completion, emergency stop, or window destruction. Residual limits: a same-user/admin process
  can install its own lower-level hook ahead of ours, send `WM_CHAR`/`WM_SETTEXT` directly to the Entry HWND,
  or click **CONFIRM** directly; hardware/kernel-driver keyboard emulation (which does not set `LLKHF_INJECTED`)
  cannot be distinguished from a person by Windows user-mode hooks. The manual **CONFIRM** click remains the
  second factor.
* **Offline tests are not live proof.** Every new mechanism here is verified offline (simulated Vyapar, fixture
  company files). The live verification is listed in §8.

## 5a. One-time steps after installing the C01 version (owner)

1. Start the command window. The existing audit log and journal have no anchor yet, so the window shows an
   **INTEGRITY** warning and refuses writes. Check Vyapar for anything unfinished, then click the warning's button
   and accept (or run `voice\.venv\Scripts\python.exe -m vvoice.integrity adopt` and type YES). This is recorded.
2. Run **SetPassword.cmd** once: it asks for the current password and re-saves it in the protected format. Until
   then password operations answer "old format".
3. Nothing else changes. Reads are not affected by either step.

## 6. Recommended owner actions

1. **Restrict the project folder** to your own account (administrators and SYSTEM keep access). In an elevated
   PowerShell, after checking the account name:
   `icacls "E:\vyaparDOC" /inheritance:r /grant:r "%USERNAME%:(OI)(CI)F" "SYSTEM:(OI)(CI)F" "Administrators:(OI)(CI)F"`
   This was not run automatically: it changes Windows security settings.
2. Run `BackupCompany.cmd` before every supervised live session.
3. Keep Vyapar's own **Auto Backup** decision with the owner (currently OFF).

## 7. Backup and recovery

* `BackupCompany.cmd` (`vvoice.backup make`): SQLite online backup through the read-only connector into
  `voice\backups\<company>-<time>.vyp.bak` + `.sha256` + `.json`. The source is never written. Verification:
  SHA-256, `PRAGMA integrity_check`, row count of every table, business extract (sales/customers/items).
  Verified on the real company 2026-12-01 (83 tables, integrity ok, source unchanged); tampering detected.
* **Restore is never automatic.** Restore only with Vyapar's own *Sync, Share & Backup → Restore Backup*, into
  a NEW company or the isolated test company, by a person. Never restore over the business company.
* Vyapar's own *Backup To Computer* / *Restore Backup* have **not** been exercised (UNVERIFIED). Verifying a
  restore needs the isolated test company (§8).
* Backups contain full business data. They stay local (`voice\backups`, ignored by git, never shipped).

## 8. Isolated test company (required before Phase 3)

Status 2026-12-01: **not established** — it needs the owner in Vyapar.

1. In Vyapar: *Company → Change Company → create a new company* named e.g. "VT TEST COMPANY".
2. Name its firm(s) with "TEST" (e.g. "TEST FIRM A", "TEST FIRM B"). Add only synthetic customers and items.
3. `voice\.venv\Scripts\python.exe -m vvoice.integrity register <path to its .vyp>` — refused for the business
   company or for firms without "TEST".
4. For a mutation session only: point `company_file` at the test company, keep Vyapar on that company
   (`currentDB.txt` is checked), and run `python -m vvoice.integrity status` → "mutation tests allowed: YES".
5. Switch back to the business company afterwards and confirm `status` says NO.

## 9. Local data retention and cleanup (never commit, zip or share)

All local business data and security state below are Git-ignored and excluded by `dev_tools/build_release.py`:

| Location | Contents | Retention | How to clean safely |
|---|---|---|---|
| `data\` | Business Index JSON (`firms.json`, `customers.json`, `items.json`, `business-index.json`, `aliases.json`) | Overwritten on every start / refresh | Safe to delete (keep `aliases.json` if customised); rebuilt read-only from `.vyp` |
| `voice\logs\` | `pipeline-YYYYMMDD.jsonl`, `agent-YYYYMMDD.jsonl`, `audit.jsonl`, `system-check.txt` | Keep `audit.jsonl` continuously (copy off-PC regularly); rotate old daily `.jsonl` logs monthly | Delete old `pipeline-*.jsonl` / `agent-*.jsonl`; **never** edit/truncate `audit.jsonl` without adopting via `vvoice.integrity adopt` |
| `voice\runs\` | `operations-journal.jsonl`, `write.lock`, `voice-status.json`, short-lived signed approval JSONs | Keep `operations-journal.jsonl`; delete expired approval `.json` files older than 1 day | **Never** delete `operations-journal.jsonl` while an `UNKNOWN_OUTCOME` is unresolved |
| `voice\backups\` | Read-only `.vyp.bak`, `.sha256`, `.json` created by `BackupCompany.cmd` | Keep the latest 5–10 verified backups (and an off-PC copy) | Delete older `.vyp.bak`/`.sha256`/`.json` triplets |
| `dashboard\data\` | Dashboard read-only SQLite snapshots and `sync-log.jsonl` | Keep recent snapshots only | Safe to delete old snapshots; rebuilt by dashboard sync |
| `%LOCALAPPDATA%\VyaparDOC\state\` | DPAPI-protected per-user key, audit/journal integrity anchors, used approval nonces | Persistent per Windows user and PC | Never copy to another PC; never delete unless re-adopting logs after verifying Vyapar |

Never include any path above, `voice\config.json`, `voice\auth.json`, `voice\auth_state.json`,
`automation\config\test_guard.json`, or any `.vyp` company file in a ZIP, commit, support bundle or external service.
