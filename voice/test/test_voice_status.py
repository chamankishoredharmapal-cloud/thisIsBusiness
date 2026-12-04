"""C05: what the command window publishes for the dashboard (offline, simulated Vyapar, temp files only).

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe -X utf8 test\\test_voice_status.py

Proves: the status never carries a password, approval token, signature, nonce or company-file path; the transcript
is hidden while a password is asked for; pending approvals say they can only be approved in the command window;
disabled operations are listed with reasons; the STOP file can be created by anyone but only cleared on purpose, and
an emergency stop voids pending authorizations.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
from vvoice import auth as AU  # noqa: E402
from vvoice import voice_status as VS  # noqa: E402
from vvoice.agent import Agent  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

TMP = tempfile.mkdtemp(prefix="vv_status_")
ok = bad = 0


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


cat = Catalog("fixture", firms=["FIXTURE Alpha", "FIXTURE Beta"], parties=["FIXTURE Shared Customer"],
              items=[{"name": "FIXTURE Shirt", "price": 500, "tax_id": None}])
events = []
ag = Agent(cat, FakeOperator(cat), lambda k, v: events.append((k, v)))
ag.handle("Create item Silk Shawl at 900.")
op = [v for k, v in events if k == "op"][-1]
st = VS.build(ag, {"state": ag.state, "heard": "Create item Silk Shawl at 900.", "op": op, "firm": "FIXTURE Alpha"},
              {"company_file": os.path.join(TMP, "Secret Shop.vyp")})
text = json.dumps(st)
check("operation, status and command are published", st["operation"]["name"] == "CREATE_ITEM"
      and st["pending"]["stage"] == "CONFIRMATION_REQUIRED", st)
check("pending work says where it is approved", st["pending"]["approve_where"] == "command window only")
check("the company is shown by name only, never the file path", st["company"] == "Secret Shop" and TMP not in text
      and ".vyp" not in text, st["company"])
check("disabled operations are listed with reasons", any(d["operation"] == "DELETE_BILL" and d["reason"]
                                                         for d in st["disabled"]), st["disabled"])
ag.handle("yes")
st = VS.build(ag, {"state": ag.state, "op": [v for k, v in events if k == "op"][-1]}, {})
text = json.dumps(st)
check("an approval request shows its preview, never its binding or token",
      st["pending"]["stage"] == "APPROVAL_REQUIRED" and st["pending"]["approval_summary"]
      and "binding" not in text and "sig" not in json.dumps(list(st["pending"])), st["pending"])

ap = os.path.join(TMP, "auth.json")
AU.set_password("Secret-Pass1", ap, iterations=1000)
ag.ops.auth = AU.Authenticator(ap)
ag.ops.pending = {"stage": "AUTH_REQUIRED", "op": None, "say": "Password required"}
st = VS.build(ag, {"state": "WAITING_FOR_HUMAN", "heard": "my password is Secret-Pass1"}, {})
check("while a password is asked for, the transcript is hidden", st["heard"] is None
      and "Secret-Pass1" not in json.dumps(st), st)
check("the password stage is flagged without any password-named key",
      st["pending"]["auth_required"] is True and not any("pass" in k for k in st["pending"]), st["pending"])
check("sanitizing drops credential-like keys anywhere", "leak" not in json.dumps(
    VS.build(None, {"op": {"operation": "X", "command": {"password": "leak", "token": "leak"}}}, {})))

stop = os.path.join(TMP, "STOP")
VS.request_stop("test", stop)
check("request_stop creates the STOP file", os.path.exists(stop))
VS.request_stop("again", stop)
check("a second request keeps the first record", "test" in open(stop, encoding="utf-8").read())
check("clear_stop removes it (only the window's RESUME calls this)", VS.clear_stop(stop) and not os.path.exists(stop))
path = VS.write({"state": "READY"}, os.path.join(TMP, "status.json"))
check("status file is written atomically as JSON", json.load(open(path, encoding="utf-8")) == {"state": "READY"})

ag2 = Agent(cat, FakeOperator(cat), lambda k, v: None)
ag2.handle("Create item Silk Shawl at 900.")
ag2.handle("yes")
check("(setup) an approval is pending", ag2.approver.open_request() is not None)
ag2.ops.estop_active = lambda: "STOP file present"
ag2.ops.invalidate_all("emergency stop: STOP file present")
check("an emergency stop voids the pending approval and latches writes", ag2.approver.open_request() is None
      and ag2.ops.halted and ag2.ops._write_blocker() is not None)
st = VS.build(ag2, {}, {})
check("the stop is published", st["emergency_stop"] and st["emergency_stop"]["latched"], st["emergency_stop"])

print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
