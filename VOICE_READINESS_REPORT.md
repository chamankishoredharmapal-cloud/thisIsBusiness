# Voice Assistant Readiness Audit (Vyapar)

## 000. Update 2026-11-27: replaceable speech provider (local Whisper | Wispr Flow)

Speech-to-text is now an adapter (`voice\vvoice\speech.py`). Everything after the transcript (NLU, agent, safety,
recovery and the LiveBill engine) is unchanged. Switch with `voice\config.json` `"speech_provider"`, or run
`StartVoice.cmd whisper` / `StartVoice.cmd wispr` for one session.

**How Wispr Flow is connected:**
- Wispr has no public API for its desktop app. Its "Voice Interface API" is a separate, approval-only, paid cloud
  product. The unofficial SDKs are reverse-engineered, so they weren't used.
- The supported output is "paste into the focused text box". When F9 is held, Voice Bill comes to the front, focuses
  its own "Wispr text" box and holds Wispr's push-to-talk shortcut (`wispr_ptt_keys`, default Ctrl+Win).
- Wispr pastes the words into that box. Voice Bill takes them after 0.4 s with no further change.
- If Wispr isn't running, the shortcut is never pressed. Wispr can't use F9 on its own, because its shortcuts need a
  modifier key.

**Pipeline log** (`voice\logs\pipeline-YYYYMMDD.jsonl`), one line per utterance: raw transcript → cleanup →
normalized → intents → entities → validated (applied / clarify / info / not_understood / …) → execution (state, bill
read back from Vyapar, operations, timings, error).

**NLU bugs found with Wispr-style text (now fixed):**
- "Give Ram Raju 2 dhoti at 350" silently **dropped the customer**.
- "2 dhoti, 3.50 each" became a **₹3.50 rate**.
- "Put two dhoti, three fifty each" was not understood.
- Wispr formatting (`$3.50`, `₹350`, `Rs. 500/-`, `1,500`, bullet lines) is now converted back to the spoken form
  before the NLU sees it. This is formatting only: it never picks a customer or item.

| Level | Status | Evidence |
|---|---|---|
| CODE TESTED | ✅ | `test_speech_pipeline.py` 84/84 (Wispr- and Whisper-style text for every requested scenario; ambiguous input → asks; save/print/share/delete → nothing); protocol 130/130; agent 18, recovery 20, audit fixes 35, multi-bill 42, voice offline 55, master 65, no-GST 48: all pass |
| SIMULATED SPEECH TESTED | ✅ | Whisper provider through the real window with recorded WAVs (`test_whisper_provider_ui.py`); protocol `--audio` (TTS → Whisper): 112 PASS / 11 SAFE / 0 WRONG of 123, all safe (unchanged from before the NLU fixes) |
| Wispr bridge in the real window | ✅ (stand-in) | `test_wispr_bridge_ui.py` 18/18: window forced to the front, real clipboard + real Ctrl+V into the box, settle/commit, six-stage log, never pastes when another window is in front |
| REAL VYAPAR UI TESTED | ✅ (stand-in text) | `live_wispr_bill.py`: "Make a sale for Ram Raju, add 2 dhoti at $3.50 each." → ramraju, VT Dhoti 2 × 350, read back from the Vyapar screen (total 735) → "Check the bill" → "Cancel this bill" → "Yes". Company file 3/10/6 before and after, nothing saved |
| REAL MICROPHONE TESTED | ❌ | Laptop speaker → laptop mic loop gave "Thank you." (echo cancellation), so the test was meaningless; handled safely (not understood, nothing done). A human voice is still needed |
| REAL WISPR TRANSCRIPT TESTED | ❌ | Wispr Flow isn't installed. Its download needs the user's own account sign-in. Steps: `voice\WISPR_SETUP.txt` |

**Verdict:** the pipeline works end to end with Wispr-style text into the real Vyapar window. The two links that
remain untested are real Wispr output and a real human voice; both need the user, once.

Audit date: 2026-11-27 · Scope: `E:\vyaparDOC\voice` and `E:\vyaparDOC\automation` (the existing deterministic assistant).
Audit only. No code was changed, no package installed, and nothing was typed into Vyapar.

**Company file note:** it now holds **3** sales (was 2). The new one is Sale **#3**: firm rajulu, VT Kumar Textiles,
199 × VT Cotton Towel + 57 × VT Dhoti, ₹46,022, created **2026-11-26 23:54:28**. That was before this audit started,
and no voice or automation log exists after 11:47 on 2026-11-26. It was saved in Vyapar directly, not by the assistant
(which has no save path) or by this audit.
Evidence comes from the source code, safe test runs, simulated-Vyapar probes, existing logs and read-only device checks.
Raw outputs are in `voice\logs\audit\`.

## 00. Update: Speaking Protocol V1 (2026-11-27, later the same day)

Goal: fix the biggest usability problem (ordinary English often not recognised as a command) with a **small,
learnable command set plus accepted variants**. Deterministic only: no LLM, no new packages, engine unchanged.
Staff guide: `E:\vyaparDOC\VOICE_COMMAND_GUIDE.md`. In-app: the reminder line, the **Commands** button and "help".

| Area | Before | Now |
|---|---|---|
| Help / discoverability | none ("Sorry?") | "Help" / "What can I say?" speaks the core commands and opens the grouped reference; the reminder line is always visible |
| Lists | none | "Show customers" / "Show items" (reads up to 5 names, shows all) |
| Review | "read it back" only | "Review bill" / "Check bill" (customer, items, total) · "Read total" |
| Step-by-step items | "Add item dhoti" → "Sorry?" | asks **"How many pieces?"** then **"What is the rate per piece?"**; "Quantity 2" / "Rate 350" / "2 at 350" fill the right field |
| "Add 3 more" / "add 1 more" | looked for an item named "more" | adds to the item just added or changed; asks "More of which item?" when that is not clear |
| "Add another item" | not understood | "Which item?" |
| "I want to make one sale" | new bill **plus an item called "sale"** | new sale only |
| "Show me the customer names" | tried to set the customer to "names" | lists the customers |
| "Save bill" / "Print" | "Sorry?" | "I never save bills… press Save in Vyapar yourself" / "I can't print or share bills" |
| A bare "okay"/"yes" with no question open | **finished (verified) the bill** | does nothing, explains "Say items complete". Finishing needs "items complete" / "done" / "that's all" |
| "Cancel" with no question open | "Okay." (nothing) | "Cancel the X bill? Yes or no." (plain yes only) |
| "Delete the bill" | looked for an item called "bill" | the same cancel confirmation |
| Not understood | "Sorry?" | guidance: "I didn't understand. Try: add 2 dhoti at 350, review bill, or help." / "Say new sale to start a bill." |
| Numbers | "one fifty" → "1 50"; "two dozen" → item "dozen" | 150; 24; "350 rupees each"; Whisper's "3.50" after a price word = 350; an unclear "3 50" or "3.50" given as a quantity is **asked again**, never guessed |
| Logs | one record per utterance | the speech result (`heard`, `asr_status`: ok / no_words / silent_mic) and the command result (`intent`: ok / unknown / unclear) are separate records |

Files: `vvoice\agent_nlu.py`, `vvoice\agent.py`, `vvoice\agent_ui.py`, `vvoice\commands.py` (new),
`test\test_protocol.py` (new); `test_agent.py`/`test_recovery.py` now use "Items complete" and the new questions.

Tests (2026-11-27): **protocol 130/130 passed, 130/130 safe** (13 categories: canonical, alternatives, Indian English,
numbers, names, multi-item, missing values, ambiguous references, incomplete speech, pending questions, cancel,
safety, transcription forms; per-case table with spoken / expected intent / actual intent / entities / expected and
actual response / safe in `voice\logs\protocol_report.md`). Synthetic speech (Windows TTS → the app's Whisper):
**112 PASS / 11 SAFE / 0 WRONG of 123 spoken cases, 123/123 safe**
(`voice\logs\protocol_report_audio.md`; 7 cases whose text is itself a Whisper transcript are text-only). The 11 SAFE
are mishearings where it asked or stopped. 7 of them follow from the setup sentence "Bill for ramraju" being heard as
"Ramrajuk", so the next answers met an open "which customer?" question. The rest: "dhoti" → "DOTA" (asked "Did you mean
Dhoti?") and "Approve" → "Approved" with nothing pending (no action). All regressions green: automation 79/79, agent 18/18, recovery 20/20, audit fixes 36/36,
multibill 42/42, voice offline 55/55, master 65/65, nogst 48/48, recovery audio 15/5/0 WRONG, multibill audio 0 WRONG,
nogst audio 17/17.

**Not verified: real human speech.** All speech tests use synthetic TTS voices. Do not assume ordinary spoken English
from shop staff is understood until the real-microphone rehearsal (below) has been done with real people.

## 0. Update: fixes applied 2026-11-27 (after this audit)

| Finding | Fix | Where | Verified by |
|---|---|---|---|
| S1 discard confirmation | only a standalone yes, haan, "cancel it" or "yes, cancel it" discards; a standalone no keeps the bill; a real command keeps the bill and runs; anything unclear is asked once more ("Say just yes or no"), then kept. "ha" removed from the general yes words | `agent.py _answer`, `agent_nlu.py R_CONFIRM_YES/NO` | `test_audit_fixes.py` (16 S1 checks) |
| S2 SPACE typed into Vyapar | **F9 hold-to-talk works from any window** (Windows `RegisterHotKey`: Vyapar never receives the key); focus returns to the voice window after an action that was spoken from it, so SPACE still lands there; key configurable (`ptt_key`, F1–F24 only) | `vvoice\hotkey.py` (new), `agent_ui.py` | hotkey registered; guarded synthetic F9 hold → down/up 0.61 s; UI start-up smoke test |
| Microphone auto-pick | default = **Windows default input** (now Realtek), `input_device` setting (part of a name), unknown name → clear error; the stream stays open (no Bluetooth start-up loss); a silent clip → "No sound from the microphone. Check it."; `tools\mic_check.py --list` | `audio.py`, `config.py`, `agent_ui.py`, `ui.py`, `tools\mic_check.py` | `test_audit_fixes.py`, `mic_check.py --list` / 2 s level check |
| S4 silent thread death | `handle()`/`_tick()` wrapped: an error is spoken once ("Something went wrong. Check Vyapar."), logged with its traceback, the screen is re-read and the loop continues; the READY-save check no longer reads the company file unguarded | `agent.py _loop/_crash`, `_tick` | `test_audit_fixes.py` (errors injected in a command and in the watcher) |
| S3 false "closed without saving" | any new transaction is reported from the company file ("Saved in Vyapar as invoice N."), the screen is re-modelled (another tab or Save & New); "closed without saving" only after 1 s with no new transaction | `agent.py _tick/_saved_by_hand` | `test_audit_fixes.py` (5 S3 checks) |

Re-run after the fixes (all green): automation 79/79 · agent 18/18 · recovery 20/20 · **audit fixes 36/36** · recovery
`--audio` 15 PASS / 5 SAFE / 0 WRONG · multibill 42/42 · voice offline 55/55 · master 65/65 · nogst 48/48 · multibill
audio 0 WRONG · nogst audio 17/17. The Vyapar engine (`automation\`) was **not changed**. The company file is unchanged by
the fixes (3 transactions / 10 parties / 6 items).

**Verdict after the fixes: still NOT READY FOR SHOP TESTING, with one gate left.** Every blocker is fixed in code and
proven against the simulated Vyapar, but the live operator has still never been used with a real microphone. Next
step: one supervised real-microphone rehearsal on the TEST company (F9, 20–30 commands, including cancel/yes/no and a
manual save). If it passes, the verdict becomes READY FOR CONTROLLED SHOP TESTING. Still open from section 4:
"add three more", the "How many?" question for a missing quantity, helpful replies for out-of-scope requests, and
Kannada.

## 1. Verdict (original audit, before the fixes)

**NOT READY FOR SHOP TESTING**

The core is solid. Vyapar is driven only through UI Automation and a strictly gated keyboard. Nothing can save,
print, share or delete an invoice. Every edit is read back from the screen. Unknown or ambiguous names lead to a
question, never a guess. All 327 safe text checks and all audio scenarios pass.

Four findings block a shop test:

1. **Push-to-talk is broken after the first command.** "Hold SPACE" only works while the voice window has focus,
   and every engine action brings Vyapar to the front. From the second command on, SPACE is typed into Vyapar
   (auto-repeat while held) and the microphone never starts.
2. **The bill-discard confirmation accepts unclear answers.** "Ha ha, no wait", "Yes, add one more towel" and
   "Haan but first …" all discarded the bill in simulation.
3. **The selected microphone is unverified.** The app auto-picks the first WASAPI input, today the Rockerz 371
   Bluetooth headset. In two of three captures it delivered no usable signal, and the live operator has never
   been used with a real microphone.
4. **The assistant can fail silently or say something untrue.** One unexpected exception kills the agent thread
   with no message, and a bill saved by hand mid-way is announced as "Bill closed without saving".

Classifications: **READY** = verified working · **PARTIALLY READY** = works with limitations · **NOT READY** = missing
or unreliable · **NOT VERIFIED** = insufficient evidence.

## 2. Actual architecture (verified in source)

| Stage | Implementation (file) | Notes |
|---|---|---|
| Launcher | `voice\VoiceBill.cmd` → `pythonw -m vvoice.agent_ui` | the **live operator**. `VoiceBill-classic.cmd` → `vvoice.ui` is the older dialogue window. `VoiceTest.cmd` = live operator in guided test mode. |
| Microphone | `vvoice\audio.py` `Recorder` (sounddevice, WASAPI, native rate → 16 kHz mono) | the device is **auto-picked** (first WASAPI input, Bluetooth included); a new stream is opened for every press |
| "VAD" | **none**. Push-to-talk: hold SPACE or click MIC (`agent_ui._down/_up`, 80 ms release debounce) | faster-whisper's internal Silero filter (`vad_filter=True`, 700 ms min silence) only trims silence inside the clip; clips < 0.3 s or with peak < 0.003 are dropped → "Sorry?" |
| Speech recognition | `vvoice\asr.py` `TwoTierASR`: faster-whisper **base.en** for clips < 3.5 s, **small.en** otherwise; CPU int8, 8 threads, beam 5, `language="en"`, offline (`HF_HUB_OFFLINE=1`) | the initial prompt holds real party and item names from the company file (read-only), plus a hint for the open question |
| Understanding | `vvoice\agent_nlu.py` `understand()`: deterministic regex NLU, about 1 ms | answer-shaped speech goes to the pending question first |
| Context and state | `vvoice\agent.py` `Agent`: one worker thread, per-tab `Bill` models, one `pending` question per bill, `other_tabs`, paused/unresolved items, `_tick` watcher every 0.5 s (dialogs, form closed, saved) | |
| Safety validation | `agent.py` (confirmations, approvals, resync and signature checks) + `automation\vyapar_operator\safety_guard.py` `InputGate` (the **only** input path) + `approval.py` (master data) | |
| Vyapar automation | `automation\vyapar_operator\live_bill.py` `LiveBill` (per action: emergency stop → bring Vyapar to the front → gated input → read-back verify) | `bill_state.discard` only on a confirmed "cancel this bill" |
| Response | the agent emits one short reply per utterance (`_run_intents` speaks only the last result) | |
| TTS | `vvoice\tts_fast.py` `Speaker`: Windows SAPI SpVoice in-process, rate 2, asynchronous; `speaker.stop()` on the next SPACE/MIC press (barge-in) | English SAPI voices only (David, Zira) |

Flow: `SPACE down → Recorder.start (speaker.stop)` → `SPACE up → Recorder.stop → 16 kHz` → `TwoTierASR.transcribe(prompt + hint)`
→ `Agent.submit` → `understand()` → pending answer or intents → `_do` → `_op(LiveBill.run(...))` → `InputGate` → read-back
→ `Done.` / question / stop phrase → `Speaker.say`.

**Documentation drift:** `voice\README.txt` describes the classic "say confirm → fill Vyapar" flow, `small.en` only and
52/49 test checks. It does not describe the live operator that `VoiceBill.cmd` launches.

## 3. Verified working features

| Feature | Status | Evidence |
|---|---|---|
| No automatic save, print, share or delete | **READY** | `StateMachine` blocks SAVED (`ApprovalToken` cannot be constructed); `DENY_IDS`/`DENY_NAME` cover save/print/share/delete/e-invoice/e-way/settings; only `safety_guard` imports the keyboard module (automation test) |
| UI Automation, no pixel clicking | **READY** | no mouse input anywhere in `automation\` or `voice\`; targets are AutomationIds; Enter is sent only on a verified highlighted row |
| Customer and item selection with read-back | **READY** | gated typing + verified suggestion row; `test_agent` 18/18, `test_recovery` 20/20 |
| Unknown or ambiguous names → clarification | **READY** | simulation: "Bill for Lakshmi" → "Which one? One: Lakshmi Silks. Two: Lakshmi Sarees."; unknown → "X not found. Create or choose?" |
| Corrections "make that five", "change the second item to …", remove, put back | **READY** | `test_agent`, `test_recovery`, simulation probe |
| Multiple bills via the "+" tab, pause, go back, status | **READY** (simulated) / **PARTIALLY READY** (live) | `test_recovery` scenario 8 (3 bills, no leakage); live S1–S7 runs on 2026-11-26 (test company, recorded in project notes) |
| 5% GST default on new rows | **READY** | `Agent.default_tax = "GST@5%"`; `set_tax` reads the value back; `test_agent` "tax default 5% / spoken 12% / change to 18%" |
| Firm safety | **READY** | the spoken firm must equal Vyapar's firm, otherwise "Switch it in Vyapar first" (no automatic switching); `test_guard.json` allows only rajulu/ranilu |
| Unexpected dialog → safe stop, resume only if unchanged | **READY** | `Halt(UNEXPECTED_DIALOG)`; `_offer_resume` compares screen signatures; `test_recovery` scenario 11 |
| A failed or unverified edit is never reported as "Done" | **READY** | `_op` raises `Halt` on any `AutomationStop`; `test_agent` "failed verification → recover, never fake 'Done'" and "non-recoverable failure never says Done" |
| "Saved. Invoice N." only when the company file proves it | **READY** | `_tick`: a new transaction **and** `compare_saved(...).verified`; otherwise "Saved as invoice N, but it differs. Check it." |
| Master data needs explicit approval | **READY** | preview → spoken "approve" → single-use approval file bound to request and preview → `commit_master(MasterApproval)`; `test_recovery` x2, x4 |
| Out-of-scope commands do nothing | **READY** (safe) | "Save/Print the bill", "Play some music" → "Sorry?" with no engine call (reply could be more helpful) |
| Stray "yes" with no question | **READY** | answers "Sorry?" with no action (simulation). A stray "Okay." runs FINISH, which only verifies (read-only) |

## 4. Incomplete or unreliable features

| Area | Status | Finding |
|---|---|---|
| Push-to-talk during real use | **NOT READY** | key bindings exist only on the Tk window (`root.bind`); no global hotkey, no focus reclaim, window not topmost; every action calls `ctl.bring_to_front()` |
| Voice activity detection | **NOT READY** (by design) | no VAD or end-of-speech detection; hands-free use is impossible. Pauses inside a held press are fine; Whisper's filter handles them |
| Kannada / Hindi / mixed speech | **NOT READY** | English-only models (`*.en`, `language="en"`); "Eradu dhoti" and Kannada script → UNKNOWN. Only "haan/ha" exist as English-mode yes-words |
| "Add three more" (relative add) | **NOT READY** | "Add three more." → "More not found. Create, choose or skip?"; "Add three more dhotis." → "Did you mean Dhoti?" (plural) |
| Missing quantity | **PARTIALLY READY** | "Add dhoti." / "Add a saree." → "Sorry?" instead of "How many?" (the item-with-rate path asks properly) |
| Misheard numbers and names | **PARTIALLY READY** | heard: "to dhotis" → the whole utterance was rejected ("Say that item again."), **including the customer**; "Use dhoti" → "Use dodo"; "VT Dhotis" → "VT Dodis"; "100" → "103" in a long sentence. No wrong bills in tests, but extra turns |
| Background noise | **NOT VERIFIED** | no noise suppression; the clip is peak-normalised before Whisper; the only noise test is "low noise → empty" (`test_nogst_audio`). No shop-noise recordings |
| Microphone selection | **NOT READY** | `pick_input_device()` takes the first WASAPI input, so the device depends on what is connected; no setting to choose |
| Error resilience of the agent thread | **NOT READY** | `Agent._loop` calls `handle()` and `_tick()` without a general `try`; any unexpected exception (for example `sqlite3` "database is locked" in `bill_state.last_saved_sale` during a save) kills the worker thread silently |
| TTS | **PARTIALLY READY** | start 43–46 ms median (max 597 ms); short replies; replies are honest (above), but some are vague ("Sorry?", "Couldn't do that. Check Vyapar."); US-English voices |

## 5. Safety vulnerabilities and risky code paths

| # | Severity | Path | Description | Evidence |
|---|---|---|---|---|
| S1 | **HIGH** | `agent.py _answer`, `k == "confirm_discard"` | Discard proceeds if `typ == "YES"` **or** the text merely **starts** with yes/yeah/yep/haan/ha/sure/confirm/do it/cancel it. `R_YES` also has no end anchor and includes ha/ok/right/correct. "Ha ha, no wait." (4 words → YES), "Yes, add one more towel.", "Haan but first add one dhoti.", "Right." all **discarded the bill**. Only the unsaved draft is lost, never a saved invoice, but this violates "never discard without explicit confirmation". | `voice\logs\audit\fake_probes.txt` (FakeOperator; screen rows become empty) |
| S2 | **HIGH** | `agent_ui.py` key binding + `LiveBill._begin → bring_to_front` | After the first command Vyapar has focus; the user follows "Hold SPACE" and spaces go **into the focused Vyapar control** (auto-repeat while held). On a text field this corrupts its text; on a focused button Space activates it. Vyapar's own controls are outside the `InputGate` (this is human input). | source analysis; not reproduced, because doing so would type into Vyapar |
| S3 | MEDIUM | `agent.py _tick`, "form disappeared" branch | A bill saved by hand while still BUILDING (not READY) → the assistant says **"Bill closed without saving."** — a false statement about saving. | simulation (`bill status BUILDING → ['Bill closed without saving.']`) |
| S4 | MEDIUM | `agent.py _loop` | An unhandled exception in `handle()`/`_tick()` ends the worker thread; the UI stays open and silent, and later speech is queued and never processed. | source + simulation (`last_saved_sale` raised inside `_tick`) |
| S5 | LOW | `safety_guard.discard_master(kind="prompt")` | Accepts any visible "Ok" (or `cnfModalConfirmBtn` "ok/close") in a Vyapar-owned popup. Callers check the prompt text ("discarded" / "will not be saved"), but the text of the master-data discard prompt and the Sale discard prompt is the same ("…will be discarded"), so correctness relies on call order. | source |
| S6 | LOW | `safety_guard.esc_close_sale` | ESC is sent with focus anywhere inside Vyapar; safety relies on `bill_state.discard` re-checking the customer and total before it is called (it does). | source |
| S7 | LOW | `agent.py _i_payment` / `set_received` | Speech can type the **Received** amount on the open, unsaved bill ("receive five hundred", "paid in full"). This is not an edit of an existing invoice's payment status, but a misheard amount goes into the draft; the user must check before saving. | source, `test_agent` |
| S8 | INFO | `automation\config\test_guard.json` | Restricts the engine to the TEST firms. Deploying to the business PC requires a deliberate change to this guard (and the company file path) — currently by hand. | source |

Rules verified as **not violated** by any code path found: automatic invoice save (impossible), editing or deleting
saved invoices (no navigation to saved transactions; delete/cancel deny-listed), changing payment status of saved
invoices (none), printing or sending (deny-listed), master data without approval (MasterApproval only), and
reporting a failed operation as success (`Halt` on every `AutomationStop`).

## 6. Test results (run 2026-11-27, voice venv: `E:\vyaparDOC\voice\.venv\Scripts\python.exe -X utf8 <file>`)

| Command | Covers | Result |
|---|---|---|
| `automation\test\test_offline.py` | engine policy, gate, calculator, approvals (static/offline) | **79/79** |
| `voice\test\test_agent.py` | **live operator** vs simulated Vyapar | **18/18**, wrong bills 0 |
| `voice\test\test_recovery.py` | **live operator** recovery scenarios | **20/20**, wrong bills 0 |
| `voice\test\test_recovery.py --audio` | live operator, Windows TTS → Whisper → agent | **15 PASS, 5 SAFE, 0 WRONG** (158 s) |
| `voice\test\test_multibill.py` | classic `Session` | 42/42 |
| `voice\test\test_voice_offline.py` | classic parser/session | 55/55 |
| `voice\test\test_master_offline.py` | party/item/GSTIN/e-way parsing | 65/65 |
| `voice\test\test_nogst.py` | classic, no-GST answers | 48/48 |
| `voice\test\test_multibill_audio.py` | classic, TTS → Whisper (24 cases) | EXACT 12, CONFIRMED 2, ASK_OK 8, SAFE_STOP 2, **WRONG 0** |
| `voice\test\test_nogst_audio.py` | classic, TTS + **5 real recordings from 2026-11-25** | 17/17 |
| audit probes (`voice\logs\audit\fake_probes.txt`) | live operator, simulated Vyapar | S1 and S3 reproduced; relative add gap; missing-quantity gap |

The earlier reported numbers (79/79, 20/20, 18/18, 15 + 5 audio) are **confirmed**. Note: the "109 utterances" suite is
`test_multibill_audio`, which tests the **classic** dialogue, not the live operator.

**Not run (they drive the real Vyapar):** `voice\test\live_recovery.py`, `live_tabs_test.py`, `make_live_turns.py`,
`automation\test\dev_*.py`. They fill real Sale tabs, and some create master data or discard drafts in the test company.

## 7. Performance

Recorded speech → reply, from `voice\logs\agent-20261126.jsonl`: 50 replies, live operator against the real test
company, with recorded speech fed in as audio files instead of a live microphone.

| Measure | Median | p90 | Max |
|---|---|---|---|
| Speech end → reply queued for TTS | **1.97 s** | 5.90 s | 10.3 s |
| Whisper base.en (clip < 3.5 s) | 0.97 s | 1.23 s | 1.43 s |
| Whisper small.en (clip ≥ 3.5 s) | 3.51 s | 3.66 s | 3.66 s |
| Understanding (NLU) | 1 ms | 2 ms | 4 ms |
| Engine action (excl. read-back) | 0.63 s | 6.49 s | 8.59 s |
| Read-back verification | 13 ms | 1.22 s | 1.40 s |
| TTS start after the reply (voice-test logs) | 43–46 ms | — | 597 ms |
| Speech end → reply heard (3 guided runs) | 2.19 s / 4.10 s / 2.91 s (averages) | | |

This audit's own measurement (`voice\logs\audit\perf_probe.txt`): base.en **763 ms** median (n = 16), small.en
**2.97 s** median (n = 3); about 50% of 16 logical CPUs while transcribing. The speech stack uses
**0.46 GB working set / 0.95 GB private** (peak 0.80 GB) with both models loaded; the model load takes 3.6 s.

**Compared with "1–2 s for a simple command":** true at the median (about 2.0 s including TTS start) for short
commands on base.en. Any utterance of 3.5 s or more costs about 3 s in Whisper alone. Bill switching, tab creation
and party/item creation reach 6–10 s.

## 8. Microphone readiness

| Check | Result |
|---|---|
| Windows microphone privacy | Allowed |
| Devices | Realtek built-in mic (OK), Rockerz 371 Bluetooth headset (hands-free, 16 kHz), Windows default input = Realtek |
| Device the app picks | **Headset (Rockerz 371), WASAPI 16 kHz.** Auto-picked as the first WASAPI input; not the Windows default and not configurable |
| 3 s level check with the app's own recorder | Headset: **peak 0.000** (no signal); a later direct read: peak 0.012 |
| Acoustic loop (Windows speaks a test phrase, the app's recorder listens) | Headset heard **nothing** (all blocks 0.00); the phrase most likely played through the headset's earphones |
| Realtek level (quiet room) | peak 0.001 |
| Real-microphone use of the **live operator** | **none recorded**: all live-operator logs and voice-test files used recorded speech |
| Real-microphone use of the classic window | 5 recordings on 2026-11-25 (all recognised correctly) |

**Verdict: NOT READY.** A real microphone test **can be done safely** in simulation (see below), but first fix the
device choice, and you must click the MIC button rather than hold SPACE (S2).

Safe way to test the real microphone: the live UI is hard-wired to `LiveBill` (real Vyapar), so do not use
`VoiceBill.cmd`/`VoiceTest.cmd` for a microphone-only check. Instead, close Vyapar, connect the microphone you want
to use, and run:

```
cd /d E:\vyaparDOC\voice
.venv\Scripts\python.exe tools\mic_check.py 5
```

This prints the device and level only. A full spoken test should run against `FakeOperator`, which needs a small
harness that does not exist yet.

## 9. Missing capabilities

- Voice activity detection or hands-free listening, and a focus-independent push-to-talk (global hotkey or foot pedal).
- Configurable microphone and a level check at startup.
- Kannada/Hindi or mixed-language input; an Indian-English voice.
- Relative quantity commands ("add three more", "two more of the same").
- A "How many?" question when the quantity is missing; helpful replies for out-of-scope requests ("You save it in Vyapar").
- Crash supervision: restart the agent thread, or show an error after an unexpected exception.
- A mock-execution mode in the live UI (`--fake`) for safe microphone rehearsals.
- Noise robustness evidence (shop-noise recordings).
- Deployment configuration for the business PC (firm guard, company file, microphone).

## 10. Prioritised next steps (no fixes have been made)

1. **S1: tighten the discard confirmation.** Accept only a standalone yes/no (anchored, short, no other content), and
   never accept "ha".
2. **S2: push-to-talk that works regardless of focus.** Use a global hotkey that is not a typing key (for example
   F9/F10 or a foot pedal), or give focus back to the voice window after every action. Until then, use MIC clicks only.
3. **Microphone:** a setting for the input device (default = Windows default), a startup level check, and a warning
   when the signal is silent.
4. **S4 + S3:** wrap `handle()`/`_tick()` so that errors are spoken and logged and the loop keeps running; detect a
   manual save while BUILDING (a new transaction) and say so instead of "closed without saving".
5. **Real-microphone rehearsal against `FakeOperator`** (a mock mode in the UI): 30–50 real utterances, including shop
   noise and quick corrections. Then a supervised live session on the test company. Then the "add N more" and
   missing-quantity questions.
