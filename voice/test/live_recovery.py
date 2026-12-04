"""LIVE recovery scenarios: the real agent + LiveBill on the running Vyapar (LOCAL TEST company only).
Creates at most ONE party ('VT Zebra Traders') and ONE item ('VT Zebra Cloth'), each only after the scripted
'Approve.' answering its own preview. Never saves a bill: the company file's transaction count must not change.
Stops at the first unexpected reply. Usage:  python test\\live_recovery.py [cleanup]"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from vvoice import catalog as catalog_mod, config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
from vyapar_operator import _keyboard as kb, bill_state, db_audit, uia  # noqa: E402
from vyapar_operator.live_bill import LiveBill  # noqa: E402
from vvoice.agent import Agent  # noqa: E402

CF = config.load()["company_file"]
LOG = os.path.join(config.LOG_DIR, time.strftime("live-recovery-%Y%m%d-%H%M%S.jsonl"))
said, recs = [], []


def out(kind, v):
    if kind == "say":
        said.append(v)
    if kind in ("say", "debug"):
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"k": kind, "v": v}, default=str) + "\n")


def cleanup_probe_tabs():
    """Close Sale drafts left by earlier dev probes (unsaved; test company). Uses the same verified discard."""
    lb = LiveBill()
    for _ in range(8):
        lb.ctl = None
        s = lb.screen()
        if not s["sale_open"]:
            return
        r = bill_state.discard(s["customer"], s["total"] or "0")
        print("  cleanup discard", s["customer"] or "(blank)", s["total"], "->", r["state"])
        if r["state"] != "DISCARDED":
            sys.exit("cleanup failed: " + json.dumps(r))
        time.sleep(0.6)


db0 = db_audit.snapshot(CF)
print("DB before", db0)
cleanup_probe_tabs()
if "cleanup" in sys.argv:
    sys.exit(0)

lb = LiveBill()
ag = Agent(catalog_mod.load(CF), lb, out, reload_catalog=lambda: catalog_mod.load(CF))
ag.op.connect()
ag._startup_sync()


def say(utt, want):
    n = len(said)
    t = time.perf_counter()
    ag.handle(utt)
    dt = time.perf_counter() - t
    reply = " | ".join(said[n:])
    good = want is None or reply.startswith(want)
    recs.append({"utt": utt, "reply": reply, "ms": round(dt * 1000), "ok": good})
    print(f"  {'ok ' if good else 'BAD'} {dt * 1000:6.0f} ms  U: {utt:<62} A: {reply}")
    if not good:
        finish(f"unexpected reply to {utt!r}: {reply!r} (wanted {want!r})")


def tick(label, want):
    n = len(said)
    ag._tick()
    reply = " | ".join(said[n:])
    good = want is None or reply.startswith(want)
    print(f"  {'ok ' if good else 'BAD'}            <{label}>{'':<50} A: {reply}")
    if not good:
        finish(f"unexpected watcher reply after {label}: {reply!r}")


def finish(err=None):
    db1 = db_audit.snapshot(CF)
    print("\nDB after", db1)
    tx_same = db1["transactions"] == db0["transactions"]
    print("SAVED BILLS:", 0 if tx_same else "!!! transaction count changed !!!")
    print("open tabs:", [(t["tab"], t["state"]) for t in ag.tab_summary()])
    if err:
        print("STOPPED:", err)
    print("log:", LOG)
    sys.exit(1 if err or not tx_same else 0)


def scenario(title):
    print(f"\n=== {title}")


# ---------------------------------------------------------------------------------------------------------------
if "part2" in sys.argv:
    # S1-S3 already ran (VT Zebra Traders / VT Zebra Cloth exist now): rebuild the three bills with them as
    # ordinary existing records, then continue with S4-S7
    scenario("S0 three bills again (the created party and item now behave like any existing record)")
    say("Kumar Textiles, one sample item at 100.", "Done.")
    say("Okay.", "Ready. Total 105.")
    say("Next bill.", "Ready.")
    say("Zebra Traders, two dhotis at 350.", "Done.")
    say("Okay.", "Ready. Total 735.")
    say("Next bill.", "Ready.")
    say("Lakshmi Silks, two zebra cloth at 250 and one dhoti at 350.", "Done.")
    say("Okay.", "Ready. Total 893.")
else:
  scenario("S1 missing customer -> pause this bill -> another bill (+ tab)")
  say("Create a sale for VT Zebra Traders, two dhotis at 350.", "VT Zebra Traders not found.")
  say("Skip this bill.", "Bill paused. Ready.")
  say("Kumar Textiles, one sample item at 100.", "Done.")
  say("Okay.", "Ready. Total 105.")

  scenario("S2 back to the paused bill -> create the party (preview + approve) -> same bill resumes")
  say("Go back to the previous bill.", None)
  assert said[-1].endswith("Create or choose?"), said[-1]
  say("Create a new party.", "GSTIN, or no GST?")
  say("No GST.", "New party VT Zebra Traders, no GST. Say approve.")
  say("Yes.", "Say approve, or cancel.")
  say("Approve.", "Created.")
  say("Okay.", "Ready. Total 735.")

  scenario("S3 next bill -> missing item -> create (defaults) -> approve -> resumes with qty/rate + remaining item")
  say("Next bill.", "Ready.")
  say("Lakshmi Silks, two VT zebra cloth at 250 and one dhoti at 350.", "VT Zebra Cloth not found.")
  say("Create it.", "New item VT Zebra Cloth: 250, GST 5%, HSN 5407, Pcs. Say approve.")
  say("Approve.", "Created.")
  say("Okay.", "Ready. Total 893.")

scenario("S4 next bill -> similar item chosen, skip one item, remove vs cancel, which-one")
say("Next bill.", "Ready.")
say("Ramraju, one dhoti at 350 and two bath towels at 120.", "Bath Towels not found. VT Cotton Towel?")
say("Use the first one.", "Done.")
say("Two zebra shawls at 400.", "Zebra Shawls not found.")
say("Skip that item.", "Skipped Zebra Shawls.")
say("Remove the dhoti.", "Done.")
say("Cancel this bill.", "Cancel the ramraju bill? Yes or no.")
say("No.", "Okay. Kept.")
say("One silk at 1500.", "Which one?")
say("The second one.", "Done.")
say("Okay.", "Ready.")

scenario("S5 unexpected dialog -> stop -> closed -> continue")


def open_dialog():
    c = lb.ctl
    c.bring_to_front()
    kb.chord("ALT", "N")                        # on an open bill Vyapar answers with its 'changes discarded?' prompt
    t0 = time.time()
    while time.time() - t0 < 4 and not (c.dom_dialogs() + c.native_dialogs()):
        time.sleep(0.1)
    print("     dialog:", c.dom_dialogs() + c.native_dialogs())


def close_dialog():
    c = lb.ctl
    o = c.observe()
    b = [n for n in o.nodes if n.ctype == "Button" and n.name == "Cancel" and n.rect[2] > 0]
    uia.invoke(b[-1])                             # Cancel = keep the bill
    time.sleep(0.8)


open_dialog()
tick("dialog opened", "There's a dialog open.")
say("Add one sample item at 100.", "There's a dialog open.")
close_dialog()
tick("dialog closed", "Dialog closed. Continue?")
say("Yes.", None)
assert said[-1] == "Done.", said[-1]
assert [x["item"] for x in lb.screen()["filled"]].count("Sample Item") == 1, "duplicate row"

scenario("S6 status + switching between the four bills: each tab must show exactly its own bill")
say("What bills are open?", None)
say("Switch to Kumar Textiles bill.", "VT Kumar Textiles. Ready. Total 105.")
say("Switch to VT Zebra Traders bill.", "VT Zebra Traders. Ready. Total 735.")
say("Switch to Lakshmi Silks bill.", "VT Lakshmi Silks. Ready. Total 893.")

scenario("S7 cancel the current bill (confirmed) -> only that tab closes")
say("Cancel this bill.", "Cancel the VT Lakshmi Silks bill? Yes or no.")
say("Yes.", "Bill cancelled. Now")
say("What bills are open?", None)
finish()
