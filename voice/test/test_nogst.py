"""No-GST party flow tests (text level). Audio-level tests: test\\test_nogst_audio.py.
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_nogst.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.session import Session  # noqa: E402

ok = bad = 0


def check(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print(f"FAIL {name}: got {got!r} want {want!r}")


CAT = Catalog("fake", ["rajulu"], ["ramraju"], [{"name": "Sample Item", "price": 100, "tax_id": None}])


def start():
    s = Session(CAT)
    o = s.handle("Add a new party named Subhaya Textiles.")
    assert "GSTIN" in o["question"]["text"], o["question"]
    return s


def ready_no_gst(o):
    return (o["flow"]["spec"]["gstin"], o["flow"]["spec"]["no_gst"], "fill the Add Party form" in o["question"]["text"])


# 1. the required spoken variations (+ the ones heard in the real recordings)
for phrase in ["No GST.", "No GST number.", "They don't have GST.", "Not registered for GST.", "Unregistered.",
               "GST not applicable.", "The party has no GST number.", "No.", "Nope, they don't.",
               "Party has no GST number. So register party as unregistered person. No GST.",
               "They do not have a GSTIN.", "He doesn't have any GST.", "Not GST registered.", "Without GST.",
               "Unregistered person.", "GST is not applicable."]:
    o = start().handle(phrase)
    check(f"no-GST: {phrase!r}", ready_no_gst(o), (None, True, True))

# 2. near-misses produced by Whisper earlier ('No GSD', 'No G.H.D.') -> ask, never assume
for phrase in ["No GSD.", "No G.H.D.", "No GSP.", "No ght.", "No GHG."]:
    s = start()
    o = s.handle(phrase)
    check(f"near-miss asks: {phrase!r}", ("Did you mean NO GST" in o["question"]["text"], o["flow"]["spec"]["no_gst"]),
          (True, False))
    o = s.handle("Yes.")
    check(f"near-miss confirmed: {phrase!r}", ready_no_gst(o), (None, True, True))
s = start()
s.handle("No GSD.")
o = s.handle("No.")
check("near-miss rejected -> asks GSTIN", ("15-character GSTIN" in o["question"]["text"], o["flow"]["spec"]["no_gst"]), (True, False))

# 3. unclear / unrelated speech must NOT become 'no GST'
for phrase in ["No fees received.", "No payment received.", "Hmm.", "Okay.", "Third party as the judiciary.",
               "Yes.", "I don't know.", "Not now.", "Number."]:
    s = start()
    o = s.handle(phrase)
    check(f"unclear re-asks: {phrase!r}", (o["flow"]["spec"]["no_gst"], o["flow"]["spec"]["gstin"],
                                          "GSTIN" in o["question"]["text"], o["action"]), (False, None, True, None))

# 4. registered-party regression: valid GSTIN path unchanged; bad GSTIN explained
o = start().handle("GST number is 36 A A A C R 1 2 3 4 A 1 Z 4")
check("valid GSTIN", (o["flow"]["spec"]["gstin"], o["flow"]["spec"]["no_gst"]), ("36AAACR1234A1Z4", False))
check("checksum not proof", "does NOT prove" in o["question"]["text"], True)
o = start().handle("GHT number 3AC1234GA567.")   # the real misheard attempt
check("wrong-length GSTIN explained", "GSTIN problem" in o["question"]["text"], True)
o = start().handle("No GST, GST number 36AAACR1234A1Z4")
check("conflict asks again", ("just one" in o["question"]["text"], o["flow"]["spec"]["no_gst"]), (True, False))

# 5. flow continues to prepare / preview / approval with the unregistered type shown
s = start()
s.handle("Unregistered.")
o = s.handle("yes")
check("prepare action", o["action"], "PREPARE_MASTER")
check("engine spec", o["flow"]["spec"], {"name": "Subhaya Textiles", "gstin": None, "phone": None, "no_gst": True})
o = s.master_prepared({"state": "READY_FOR_APPROVAL", "preview_fp": "x", "request_fp": "y",
                       "preview": {"form": "Add Party", "name": "Subhaya Textiles", "gstin": "", "phone": "",
                                   "gst_type": "Unregistered/Consumer", "state": "", "gstin_check": None,
                                   "required_fields": ["Party Name"]}})
check("preview shows GST type", "Unregistered/Consumer" in o["question"]["text"], True)
check("needs explicit approve", s.handle("yes")["action"], None)
check("approve commits", s.handle("approve")["action"], "COMMIT_MASTER")

# 6. ASR hint carries GST vocabulary only while the GSTIN question is open
s = Session(CAT)
check("no hint outside flow", s.asr_hint(), "")
s.handle("Add a new party named Subhaya Textiles.")
check("hint while asking GSTIN", "No GST" in s.asr_hint(), True)
s.handle("No GST.")
check("no hint after answer", s.asr_hint(), "")

print(f"{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
