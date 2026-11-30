VYAPAR COMMANDS - Wispr Flow text -> prepared (NOT saved) bill in Vyapar
=========================================================================

ONE speech application: Wispr Flow.  ONE command engine.  ONE Vyapar automation.
(The old local Whisper input was removed on 2026-11-27 - see "Removed" below.)

Install:  ..\PRODUCTION_SETUP.md  (copy the vyaparDOC folder -> Setup.cmd once -> StartVoice.cmd)
Launch:   vyaparDOC\StartVoice.cmd     How to use: WISPR_SETUP.txt     Diagnose: vyaparDOC\CheckSystem.cmd
          Starts Wispr Flow if needed and opens the small "Vyapar Commands (Wispr)" window.

How it works
          You dictate with Wispr's own shortcut (this PC: Caps Lock). Wispr types the sentence into the focused
          command box. This program has NO microphone, NO speech recognition, NO hotkey.
          Wispr's insertion (a paste, or >=10 characters within 0.3 s) is submitted once the box has not changed
          for 0.4 s (config.json "wispr_settle_ms"); text typed by hand waits for Enter (never a partial command).
          Then: agent.submit(text) -> existing NLU / safety / LiveBill engine -> Vyapar (unchanged).
          After each Vyapar action the command box takes the keyboard back (unless Vyapar shows a dialog you must
          handle), so the next dictation lands in the box. Above the box: green "Ready" / orange "Click in this box".
          Code: vvoice\agent_ui.py (window), vvoice\speech.py (WisprText, TranscriptResult, clean_transcript),
          vvoice\launch.py (starts Wispr + window). Replies are shown in the window (config "speak_replies": true
          would also read them aloud).
Commands: SPEAKING PROTOCOL V1 - full list for staff: ..\VOICE_COMMAND_GUIDE.md ; say "help" or click
          "Commands". Core: new sale · customer NAME · add 2 dhoti at 350 each · add item dhoti (it asks
          "How many pieces?" / "What is the rate per piece?") · add 3 more dhoti · add 1 more · change quantity to 4 ·
          change rate to 900 · review bill · read total · items complete · save bill (explains: YOU save in Vyapar) ·
          show customers · show items · pause · continue · next bill · cancel · help.
          A bare "yes"/"okay" with no question open does nothing. Unclear customer / item / number -> it asks.
Tax:      new sale rows get IGST 5% ("default_sale_tax": "IGST@5%"); a dictated rate ('GST 12%') overrides.
Pipeline: Wispr text -> Business Index (data\*.json, built read-only from the .vyp by Setup / on every start /
          RefreshBusinessIndex.cmd; aliases in data\aliases.json) -> interpreter (agent_nlu + items.py) ->
          semantic stage agent._structure + agent._command = strict command JSON {operation, firm, customer, items
          [{name, quantity, rate, unit, new_item, match}], needs_clarification, clarification_reason, blocked}
          (logged as "command" in pipeline-*.jsonl) -> safety (blocked/problems -> ask) -> existing engine.
          Names are replaced only by EXACT / alias index matches; 'similar' names are asked, never substituted.
          Tests: test\test_semantic.py (exact command JSON).
Items:    every sentence is first turned into structured items (vvoice\items.py): name, quantity, rate for each
          item, in any order ('20 X at 500 each', 'X, 20 pieces, 500 per piece', '20 pieces of X, rate 500',
          'X 500 rupees, quantity 20', several items per sentence). A number's role comes from the words next to it
          (pieces = quantity; at / rate / rs / rupees / each / per piece = rate); two quantities or two rates for
          one item, a number with no clear role, or an item with no clean name -> NOTHING is executed and it asks.
          Customer vs item is separated with the company's own customer names ('ramraju devoti sarees' ->
          customer ramraju, item devoti sarees); unknown 'customer + item words' is asked, never created.
          Tests: test\test_structured.py (124 exact-output cases incl. the real failing Wispr transcripts).
New item: a dictated item that is NOT in the item master is offered first - "X is not in Vyapar. Create it as a new
          item: rate R, IGST 5%, Pieces, HSN 5407? Yes or no." - and only after YES created through Vyapar's Add
          Item form (the dictated name, IGST 5%, PIECES (Pcs), HSN 5407, selling price = rate, without tax), then
          used. "Call it Y" corrects the name first. It says "Created new item X: IGST 5%, Pcs, HSN 5407."
          No rate dictated -> "X is a new item. What is the rate per piece?" first; only a plain number (or
          'rate 450') answers it - a new sentence never becomes the price. Exact names are used as they are;
          similar / misspelled names ("saree", "cotton towl") are asked; unclear names ("try again", "um") ->
          "I didn't catch the item name. Say it again." Existing item masters are never changed. The form is
          checked before it is saved (name, tax, unit, HSN); any difference -> not created, it stops and says so.
          Several items in one sentence: the missing one is created in between and the rest continue.
          Turn off: config.json "auto_create_items": false (then it asks "create, choose or skip?").
          Customers are never created automatically (still asked + approved).
Cancel:   "cancel this bill" asks "Cancel the X bill? Yes or no." - only a plain yes discards the unsaved draft.
Saved:    you save in Vyapar; the assistant then reads the company file and says "Saved in Vyapar as invoice N."
Never:    saves, prints, shares, deletes or edits saved invoices, changes payment status or settings by itself.
Logs:     voice\logs\pipeline-YYYYMMDD.jsonl - one line per command: raw Wispr text -> cleanup -> normalized ->
          intents -> entities -> validated (applied / clarify / info / not_understood ...) -> execution (bill read
          back from Vyapar, ops, ms, error). voice\logs\agent-YYYYMMDD.jsonl - window + engine trail.
Guards:   automation\config\test_guard.json (written by Setup.cmd) allows only the firms of the configured company.
Tests:    production folder: test\selftest.py (run by Setup.cmd / CheckSystem.cmd; simulated Vyapar, touches nothing).
          Development PC only (not shipped): test_semantic, test_structured, test_autocreate, test_protocol,
          test_agent, test_recovery, test_multibill, test_voice_offline, test_master_offline, test_nogst,
          test_audit_fixes, test_speech_pipeline, test_wispr_bridge_ui, live_wispr_bill (TEST company, never saves);
          automation\test\test_offline.py, test_inline_master_focus.py. Report: VOICE_READINESS_REPORT.md.

Removed (2026-11-27; archived on the development PC only, not part of the application):
          vvoice\asr.py (faster-whisper + Silero VAD), vvoice\audio.py (microphone recorder), vvoice\hotkey.py (F9),
          vvoice\ui.py + vvoice\tts.py (classic dialogue window), vvoice\cli.py (mic/WAV pipeline),
          models\ (faster-whisper base.en + small.en, 605 MB), VoiceBill.cmd, VoiceBill-classic.cmd, VoiceTest.cmd,
          tools\mic_check.py, bench_asr.py, acoustic_loop.py, Enable-BuiltinMic.ps1,
          test audio suites + recordings. Python packages uninstalled from voice\.venv: faster-whisper, ctranslate2,
          onnxruntime (Silero VAD), av, tokenizers, huggingface_hub (+ its helpers), sounddevice, cffi, numpy.

Customers, items, consecutive bills (full, verified command list: ..\COMMANDS.md)
          Unknown customer in a sale -> "X not found. Create or choose?" -> "create it" -> GSTIN / no GST -> "approve".
          Unknown item in a sale -> "X is not in Vyapar. Create it as a new item ...? Yes or no."
          NOT supported in this window: searching by voice ("search party ...", "find item ..."), e-way bills,
          discounts (they belonged to the removed classic window or were never implemented).
          After a bill: check + save it in Vyapar yourself, then "next bill". Never auto-discards.
          Status (read-only):  ..\automation\run_status.py status
