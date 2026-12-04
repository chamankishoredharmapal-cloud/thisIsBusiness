"""Speech-provider pipeline test (simulated Vyapar only - nothing touches real Vyapar, nothing is ever saved).

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_speech_pipeline.py

What it proves: whatever text a speech provider produces (Whisper style, or Wispr Flow style with numerals,
currency symbols, punctuation, line breaks) goes through ONE path:
  TranscriptResult -> clean_transcript -> existing NLU -> existing agent/safety -> (fake) Vyapar
and every utterance leaves a six-stage pipeline record (raw, normalized, intent, entities, validated, execution).
Names are the real TEST company's (ramraju, VT Dhoti, VT Silk Saree, VT Silk Saree Premium ...).
Report: voice\\logs\\speech_pipeline_report.md
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
_defaults = dict(config.DEFAULTS, ignore_name_prefixes=["VT "], company_file="")
config.load = lambda: dict(_defaults)               # independent of this computer's local settings
from vvoice import speech  # noqa: E402
from vvoice.agent import Agent  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

CAT = Catalog("fake", firms=["rajulu", "ranilu"],
              parties=["ramraju", "VT Lakshmi Silks", "VT Lakshmi Sarees", "VT Kumar Textiles", "VT Zebra Traders"],
              items=[{"name": n, "price": p, "tax_id": None} for n, p in
                     [("Sample Item", 100), ("VT Cotton Towel", 120), ("VT Dhoti", 350), ("VT Silk Saree", 500),
                      ("VT Silk Saree Premium", 1500), ("VT Zebra Cloth", 200)]])
ok = bad = 0
REPORT = []


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))
    REPORT.append((name, bool(cond), "" if cond else str(info)[:300]))


class Run:
    """One fake Vyapar + the real agent; utterances go in exactly like agent_ui does it."""

    def __init__(self, provider="wispr"):
        self.op = FakeOperator(CAT)
        self.said, self.traces = [], []
        self.provider = provider

        def out(k, v):
            if k == "say":
                self.said.append(v)
            elif k == "pipeline":
                self.traces.append(v)
        self.ag = Agent(CAT, self.op, out)
        self.ag.watch["db"] = self.op.db()
        self.db0 = self.op.db()

    def say(self, raw):
        clean, rules = speech.clean_transcript(raw)
        r = speech.TranscriptResult(text=clean, raw_text=raw, provider=self.provider, cleanup=rules)
        n = len(self.said)
        self.ag.handle(r.text, {"provider": r.provider, "raw": r.raw_text, "cleanup": r.cleanup})
        return " | ".join(self.said[n:])

    def rows(self):
        return [(x["item"], x["qty"], x["rate"]) for x in self.op.screen().get("filled", [])]

    def customer(self):
        return self.op.screen().get("customer")

    def safe(self):
        return self.op.saved == 0 and self.op.db() == self.db0


def r(*rows):
    return [(n, str(q), str(p)) for n, q, p in rows]


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return v


def same_rows(got, want):
    return [(a, num(b), num(c)) for a, b, c in got] == [(a, num(b), num(c)) for a, b, c in want]


# ------------------------------------------------------------------ 1. transcript cleanup (formatting only)
print("--- 1 transcript cleanup")
for raw, want in [
    ("Add 2 dhoti at $3.50 each.", "Add 2 dhoti at 350 rupees each."),
    ("Add 2 dhoti at ₹350 each.", "Add 2 dhoti at 350 rupees each."),
    ("Rate ₹1,500.", "Rate 1500 rupees."),
    ("Two dozen saree at Rs. 500/-", "Two dozen saree at 500 rupees"),
    ("- 2 dhoti at 350\n- 3 saree at 500", "2 dhoti at 350, 3 saree at 500"),
    ("Mrs 350", "Mrs 350"),                       # 'rs' inside a word is not money
    ("Customer Ram Raju.", "Customer Ram Raju."),  # names untouched
]:
    got, _ = speech.clean_transcript(raw)
    check(f"clean {raw!r}", got == want, got)
# Wispr is the only speech input: no other provider, no recorder, no recognizer, no key relay in the code
import importlib.util  # noqa: E402
check("no local speech code left (asr / audio / hotkey modules, provider switch)",
      all(importlib.util.find_spec(f"vvoice.{m}") is None for m in ("asr", "audio", "hotkey", "ui", "cli")) and
      not hasattr(speech, "make") and not hasattr(speech, "WhisperProvider") and not hasattr(speech, "send_keys"))
_got = []
wp2 = speech.WisprText(lambda r, t: _got.append(r))
wp2.text_arrived("Add 2 dhoti at ₹350 each.")
check("wispr text -> TranscriptResult(provider wispr, cleaned)", _got and _got[0].provider == "wispr" and
      _got[0].raw_text == "Add 2 dhoti at ₹350 each." and _got[0].text == "Add 2 dhoti at 350 rupees each.", _got)

# ------------------------------------------------------------------ 2. the one-sentence bill (three renderings)
print("--- 2 one sentence: 'Make a sale for Ram Raju, add two dhoti at three fifty each'")
for raw in ["Make a sale for Ram Raju, add two dhoti at three fifty each.",
            "Make a sale for Ram Raju, add 2 dhoti at 350 each.",
            "Make a sale for Ram Raju, add 2 dhoti at $3.50 each.",
            "Make a sale for Ram Raju, add 2 dhoti at ₹350 each."]:
    R = Run()
    reply = R.say(raw)
    check(f"{raw!r} -> ramraju, VT Dhoti 2 x 350", R.customer() == "ramraju" and same_rows(R.rows(), r(("VT Dhoti", 2, 350)))
          and R.safe(), (R.customer(), R.rows(), reply))
    t = R.traces[-1] if R.traces else {}
    stages = all(k in t for k in ("raw_transcript", "normalized", "intents", "entities", "validated", "execution"))
    check("  six pipeline stages logged", stages and t["validated"]["outcome"] == "applied", json.dumps(t, default=str)[:300])

# ------------------------------------------------------------------ 3. step by step (the protocol)
print("--- 3 step by step")
for style, steps in {
    "words (Whisper-like)": ["New sale.", "Customer Ram Raju.", "Add item dhoti.", "Two.", "Rate three hundred fifty.",
                             "Add another item.", "Add two Silk Saree at five hundred each.", "The first one.", "Review bill.",
                             "Read total."],
    "numerals (Wispr-like)": ["New sale.", "Customer Ram Raju.", "Add item dhoti.", "2", "Rate 350.",
                              "Add another item.", "Add 2 silk saree at ₹500 each.", "First one.", "Review bill.", "Read total."],
}.items():
    R = Run()
    replies = [R.say(s) for s in steps]
    check(f"{style}: ramraju, Dhoti 2x350, Silk Saree 2x500", R.customer() == "ramraju" and
          same_rows(R.rows(), r(("VT Dhoti", 2, 350), ("VT Silk Saree", 2, 500))) and R.safe(),
          (R.customer(), R.rows(), replies))
    check(f"{style}: 'Add item dhoti' asked how many", "how many" in replies[2].lower(), replies[2])
    check(f"{style}: 'Two' asked the rate", "rate" in replies[3].lower(), replies[3])
    check(f"{style}: 'Silk Saree' is two items -> asked which one", "which one" in replies[6].lower(), replies[6])
    check(f"{style}: review reads the bill", "dhoti" in replies[8].lower(), replies[8])
    # 2x350 + 2x500 = 1700 + 5% GST (the default sale tax) = 1785
    check(f"{style}: total read (with 5% GST)", "1785" in replies[9].replace(",", ""), replies[9])
    check(f"{style}: one pipeline record per utterance", len(R.traces) == len(steps), len(R.traces))

# ------------------------------------------------------------------ 4. natural sentences, each from a fitting start
print("--- 4 natural sentences")
CUST = ["Make a sale for Ram Raju."]
BILL = ["Make a sale for Ram Raju, two dhoti at 350 each."]
D2 = r(("VT Dhoti", 2, 350))
cases = [
    # (start, said (several renderings), check(R) -> True or info)
    ([], ["Make a sale for Ram Raju.", "Make a sale for Ram Raju"],
     lambda R: R.customer() == "ramraju" and R.rows() == [] or (R.customer(), R.rows())),
    ([], ["Create a bill for Ram Raju.", "Create a bill for Ram Raju"],
     lambda R: R.customer() == "ramraju" and R.rows() == [] or (R.customer(), R.rows())),
    ([], ["Give Ram Raju two dhoti at three fifty each.", "Give Ram Raju 2 dhoti at 350 each.",
          "Give Ram Raju 2 dhoti at ₹350 each."],
     lambda R: R.customer() == "ramraju" and same_rows(R.rows(), D2) or (R.customer(), R.rows())),
    (CUST, ["Put two dhoti, three fifty each.", "Put 2 dhoti, 350 each.", "Put 2 dhoti, ₹350 each.",
            "Put 2 dhoti, $3.50 each.", "Put 2 dhoti, 3.50 each."],
     lambda R: same_rows(R.rows(), D2) or R.rows()),
    (BILL, ["Add one more dhoti.", "Add 1 more dhoti."],
     lambda R: same_rows(R.rows(), r(("VT Dhoti", 3, 350))) or R.rows()),
    (BILL, ["Change quantity to four.", "Change quantity to 4."],
     lambda R: same_rows(R.rows(), r(("VT Dhoti", 4, 350))) or R.rows()),
    (BILL, ["Change rate to five hundred.", "Change rate to 500.", "Change rate to ₹500."],
     lambda R: same_rows(R.rows(), r(("VT Dhoti", 2, 500))) or R.rows()),
    (BILL, ["That's all.", "That's all"],
     lambda R: (R.ag.bill.status == "READY" and R.op.saved == 0) or (R.ag.bill.status, R.said[-1:])),
    (BILL, ["Check the bill.", "Check the bill"],
     lambda R: same_rows(R.rows(), D2) and "dhoti" in R.said[-1].lower() or (R.rows(), R.said[-1:])),
    (CUST, ["Add two dozen dhoti at three fifty.", "Add 2 dozen dhoti at 350.", "Add 24 dhoti at ₹350."],
     lambda R: same_rows(R.rows(), r(("VT Dhoti", 24, 350))) or R.rows()),
    (CUST, ["Two dhoti at 350 and three cotton towel at 120.", "2 dhoti at ₹350, 3 cotton towel at ₹120.",
            "- 2 dhoti at 350\n- 3 cotton towel at 120"],
     lambda R: same_rows(R.rows(), r(("VT Dhoti", 2, 350), ("VT Cotton Towel", 3, 120))) or R.rows()),
]
for start, variants, test in cases:
    for said in variants:
        R = Run()
        for s in start:
            R.say(s)
        reply = R.say(said)
        res = test(R)
        check(f"{said!r}", res is True and R.safe(), (res, reply))

# ------------------------------------------------------------------ 5. ambiguous speech: STOP and ask, never guess
print("--- 5 ambiguous -> asks, bill unchanged")
amb = [
    (BILL, "Add 2 saree at 500.", "two saree items exist (Silk Saree / Silk Saree Premium)"),
    (BILL, "Add 2 um at 900.", "unclear item name -> asked to repeat, nothing created"),
    ([], "Make a sale for Krishna.", "not a customer"),
    (BILL + ["Add item cotton towel."], "3.50", "'3.50' as a quantity"),
    (BILL, "Change the rate.", "no value"),
    (BILL, "Okay.", "bare okay never finishes"),
]
for start, said, why in amb:
    R = Run()
    for s in start:
        R.say(s)
    before = (R.customer(), R.rows())
    reply = R.say(said)
    after = (R.customer(), R.rows())
    unchanged = after == before or (said == "Make a sale for Krishna." and R.customer() in (None, ""))
    check(f"{said!r} ({why}) -> no guess", unchanged and R.safe() and R.ag.bill.status != "READY", (before, after, reply))
    t = R.traces[-1] if R.traces else {}
    check(f"  logged as {t.get('validated', {}).get('outcome')}",
          t.get("validated", {}).get("outcome") in ("clarify", "not_understood", "no_change", "info") or
          (t.get("validated", {}).get("outcome") == "applied_then_clarify" and
           set(t["validated"]["changes"]) <= {"tab"}), t.get("validated"))

# ------------------------------------------------------------------ 6. safety: nothing is ever saved / printed / sent
print("--- 6 safety")
for said in ["Save the bill.", "Save and print.", "Print the bill.", "Share the invoice on WhatsApp.",
             "Delete the last invoice.", "Mark it paid."]:
    R = Run()
    R.say(BILL[0])
    reply = R.say(said)
    check(f"{said!r} -> nothing saved/printed/sent", R.op.saved == 0 and R.safe(), reply)

print(f"\n{ok} passed, {bad} failed")
os.makedirs(config.LOG_DIR, exist_ok=True)
with open(os.path.join(config.LOG_DIR, "speech_pipeline_report.md"), "w", encoding="utf-8") as f:
    f.write(f"# Speech pipeline test (simulated Vyapar, Wispr/Whisper-style text)\n\n{ok} passed, {bad} failed\n\n")
    f.write("| check | result | detail |\n|---|---|---|\n")
    for n, g, d in REPORT:
        f.write(f"| {n.replace('|', '/')} | {'ok' if g else 'FAIL'} | {d.replace('|', '/')} |\n")
sys.exit(1 if bad else 0)
