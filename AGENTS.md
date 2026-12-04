# AGENTS.md - working rules for vyaparDOC

Read this before changing anything. It is written for AI/code agents and for the next human maintainer.

## Read first

1. `SECURITY_POLICY.md` - the owner's security rules and accepted limitations.
2. `NEW_PC_SETUP.md` / `PRODUCTION_SETUP.md` - installation.
3. `COMMANDS.md` / `VOICE_COMMAND_GUIDE.md` - the command registry.

This branch is a public source snapshot of development commit `3e58a84`; internal reports, project-state
notes and research tools are kept in the private development history only.

## Non-negotiable safety rules

- Never open, modify, move or delete a real `.vyp` company file.
- Never execute a live financial operation, never save/print/share a bill, never create or edit a real
  customer/item/payment, and never send keystrokes or UI Automation input to Vyapar.
- Never activate a gated operation, payment path or deletion path.
- Never introduce Whisper, a microphone listener, a speech recognizer or a hotkey. Wispr Flow is the only
  speech input; it types into the command window.
- Never expose passwords, customer names, phone numbers, GSTINs, amounts or company-file paths in output,
  commits, docs, issues, logs or external services.
- Never push, force-push, rewrite history, apply/drop stashes or delete branches unless the owner explicitly
  asks in the current conversation.
- Never modify production logic (voice runtime, automation engine, dashboard connector/API, auth/approval
  gates) during an audit or documentation task. Report the change and wait for approval.
- Never claim a test passed unless it was actually run in this workspace and the output was observed.
- Do not add comments to code unless the task asks for them.

## Architecture map

- `voice/vvoice/` - the command window and agent runtime.
  - `agent.py` - orchestrator, conversation state, routing.
  - `agent_nlu.py`, `ops_nlu.py`, `parser.py` - language to structured commands.
  - `operations.py` - operation registry, security levels (`SAFE`, `CONFIRM`, `AUTH_CONFIRM`), activation.
  - `executor.py` - the single execution path, tickets, approvals, write gates, journal.
  - `integrity.py` - journal, cross-process write lock, company identity and test-company guard.
  - `audit.py` - append-only hash-chained audit log and sanitisation.
  - `auth.py`, `manual_auth.py` - password auth and main-thread-only manual approvals.
  - `file_security.py` - Windows ACL/atomic writes for local config, auth and guard files.
  - `queries.py` - read-only business queries.
  - `engine_bridge.py` - launches `automation/run_sale.py` / `run_master.py` / `run_status.py`.
  - `fake_operator.py` - simulated Vyapar used by offline tests.
- `automation/vyapar_operator/` - deterministic Vyapar engine.
  - `safety_guard.py` - state machine, emergency stop, allow/deny input, `SAVE_BLOCKED`.
  - `sale_workflow.py` - sale fill/verify; stops at `READY_FOR_APPROVAL`, never saves.
  - `master_data.py` - party/item prepare/commit; commit needs a verified approval file.
  - `approval.py` - HMAC-signed, short-lived master-data approvals.
- `dashboard/` - read-only dashboard.
  - `connector/source.py` - opens the company file with `mode=ro` and `PRAGMA query_only`.
  - `sync.py`, `snapshot.py` - build the dashboard's own snapshot; fixture data must never land in the real
    data directory.
  - `api/server.py` - binds to `127.0.0.1` only; GET reads, POST only `/api/sync`; token, Host/Origin checks,
    redaction, query caps and security headers.
- `data/`, `voice/logs/`, `voice/runs/`, `dashboard/data/` - local business data / logs / approvals /
  snapshots. Git-ignored. Never print their contents, never include them in a zip, commit or report.
  test audio are ignored (about 640 MB on this PC). Never import or run it. It is not shipped by
  `dev_tools/build_release.py`.

## Safety model in one page

- Every business command goes through `OpExecutor` (`voice/vvoice/executor.py`). There is no second path.
- Security comes from the registry, never from the command dict:
  - `SAFE`: read-only, runs immediately.
  - `CONFIRM`: a spoken "yes" only prepares/fills the form; a **manual APPROVE click** commits.
  - `AUTH_CONFIRM`: a hand-typed password, then a **manual CONFIRM click**; no spoken yes.
- Sale saving is hard-blocked (`SAVE_BLOCKED`); sales stop at `READY_FOR_APPROVAL`.
- Persistent writes are gated by: no unresolved `UNKNOWN_OUTCOME`, no emergency stop, the cross-process write
  lock, and a re-check that the company, record and money values have not changed since approval.
- An uncertain result becomes `UNKNOWN_OUTCOME`; it is never retried and blocks further writes until a person
  reconciles it in the window.
- Master-data approvals are HMAC-signed with a key that exists only in the command window's memory, are
  single-use by path rename, and expire after 120 seconds.
- Gated mutations run only in a registered isolated test company whose firm names contain `TEST` or `FIXTURE`.
- Passwords are PBKDF2-HMAC-SHA256 (600,000 iterations), lock out after 5 failures for 300 seconds, and are
  never written to the audit log. While a password is pending, command-box and dictation input are rejected;
  only the password box or the explicit UI Cancel control is accepted.
- Local `config.json`, `auth.json`, `auth_state.json` and the test-company guard are written atomically with
  restrictive Windows ACLs by `voice/vvoice/file_security.py`.
- The dashboard API requires a per-launch token injected into the HTML, validates Host/Origin/`Sec-Fetch-Site`,
  redacts sync metadata, caps query sizes, contains static paths with `commonpath`, and sets security headers.

## Testing rules

Use only the local venv: `voice\.venv\Scripts\python.exe` (Python 3.13.15). Run with `-X utf8`; the default
PowerShell console may fail to render `₹` in a failure message.

Safe offline suites (fixtures / `FakeOperator`; no real company, no Vyapar input):

```powershell
voice\.venv\Scripts\python.exe -X utf8 voice\test\selftest.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_agent.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_audit_fixes.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_autocreate.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_master_offline.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_multibill.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_nogst.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_operations.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_protocol.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_recovery.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_semantic.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_speech_pipeline.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_structured.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_voice_offline.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_adversarial_security.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_file_security.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_release_guard.py
voice\.venv\Scripts\python.exe -X utf8 voice\test\test_voice_status.py
voice\.venv\Scripts\python.exe -X utf8 automation\test\test_offline.py
voice\.venv\Scripts\python.exe -X utf8 automation\test\test_saved_bill_offline.py
```

Warnings:

- `voice/test/test_master_offline.py` is fully synthetic; it no longer reads the configured company file.
- `dashboard/test/test_dashboard.py::T1_RealVyaparReadOnly` is skipped unless
  `VV_ALLOW_REAL_DASHBOARD_READ=1`. Set it only with explicit owner approval.
- `voice/test/test_operations.py` uses a process-specific mutex for its single-instance check; it no longer
  collides with the owner's running "Vyapar Commands" window.
- `voice/test/test_wispr_bridge_ui.py` and the `live_*` scripts send real keyboard input / touch real Vyapar.
  Do not run them.

Never run: `voice/test/live_recovery.py`, `live_tabs_test.py`, `live_wispr_bill.py`,
`automation/test/live/*`, `automation/test/dev_*.py`, `automation/test/diag_inline_item.py`, or
`dashboard/test/test_dashboard.py` T1 without explicit owner approval.

## Git rules for documentation work

- Work on a separate branch (A03 used `impl/a03-security-isolation`).
- Stage only the files you intended to change; never stage `data/`, logs, runs, `.vyp`, `config.json`,
  `auth.json`, release artifacts or temp files.
- Do not commit unless the owner asks. Do not push. Do not rewrite history. Do not apply/drop stashes.
- If a pre-commit hook fails, fix the issue and make a new commit; do not amend a failed commit.

## Known traps

- `COMMANDS.md` is inconsistent: the table lists `UPDATE_PAYMENT`, `MARK_PAID`, `MARK_PARTIAL`,
  `MARK_UNPAID` as `CONFIRM`, while the registry and `SECURITY_POLICY.md` require `AUTH_CONFIRM`. Trust the
  registry/code, and fix the table only with owner approval.
  use them as a source of truth.
- C01: audit log and journal are anchored in `%LOCALAPPDATA%\VyaparDOC\state` (DPAPI key). Tests MUST set a temporary
  `VV_STATE_DIR` (import `voice/test/_isolation.py` first) or they write anchors/nonces into the real state folder.
- C01: approvals are single-use by nonce; `auth.json` and the lockout state are MAC-bound. A log without an anchor
  blocks writes until a person accepts it - never add code that re-creates anchors automatically.
- The adversarial suite now has 0 expected failures; any `FAIL` line is a regression.
- The dashboard API hardening is verified by `T5_ApiSecurity`; do not weaken the token, Host/Origin,
  `Sec-Fetch-Site`, redaction or query-cap checks.
- The password-box paste/injected-input heuristic remains; A03 only closed the command-box/dictation path while
- The release preflight in `dev_tools/build_release.py` fails closed if a required module is missing or a
  sensitive local path would be shipped; do not bypass it.
- `git stash show` needs quoting in PowerShell: `git stash show --name-status 'stash@{0}'`.
- `rg` is not installed on this PC; use the Grep tool or `Select-String`.
- Do not run `git clean`, `git reset --hard`, `git checkout -- .`, or `git stash pop`.

## Definition of done for a task

1. The change is limited to the requested scope and respects every rule above.
2. Relevant offline tests were run and the actual output is recorded.
3. No sensitive value appears in code, docs, logs, commits or the final report.
4. `git status` shows only intended files.
5. The owner has the exact next action and any open decision.
