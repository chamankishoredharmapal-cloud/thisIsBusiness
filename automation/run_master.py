"""Master data (party / item) - separate from sales, with its own human-approval gate.

  python run_master.py prepare party|item spec.json --result out.json     fill + read back, NOT saved
  python run_master.py commit  party|item spec.json --approval a.json --result out.json
  python run_master.py discard party|item --result out.json               close the unsaved form

spec (party): {"name": "...", "gstin": "36AAAC...", "phone": "9876543210"}   gstin/phone optional
spec (item):  {"name": "...", "hsn": "5407", "tax": "GST@5%", "price": 500, "price_includes_tax": false,
               "unit": "PIECES (Pcs)"}
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from vyapar_operator.master_data import MasterRun  # noqa: E402
from vyapar_operator.safety_guard import AutomationStop  # noqa: E402


def main(argv):
    args = argv[1:]
    res_path = None
    approval = None
    if "--result" in args:
        i = args.index("--result")
        res_path = args[i + 1]
        del args[i:i + 2]
    if "--approval" in args:
        i = args.index("--approval")
        approval = args[i + 1]
        del args[i:i + 2]
    if len(args) < 2 or args[0] not in ("prepare", "commit", "discard") or args[1] not in ("party", "item"):
        print(__doc__)
        return 5
    op, kind = args[0], args[1]
    # discard closes whatever unsaved form is open; it needs no request, so use a minimal valid placeholder per kind
    spec = ({"name": "x", "no_gst": True} if kind == "party" else
            {"name": "x", "tax": "None", "price": 1, "unit": "PIECES (Pcs)"}) if op == "discard" else None
    if op != "discard":
        with open(args[2], encoding="utf-8-sig") as f:
            spec = json.load(f)
    try:
        run = MasterRun(kind, spec, log=lambda k, m: print(f"{k:<10} {m}", flush=True))
    except AutomationStop as e:
        res = {"state": "FAILED", "error": {"code": e.code, "detail": e.detail}}
    else:
        res = run.prepare() if op == "prepare" else run.commit(approval) if op == "commit" else run.discard()
    if res_path:
        with open(res_path, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=2, default=str)
    print(json.dumps({k: res.get(k) for k in ("state", "error", "preview", "proof")}, indent=2, default=str))
    return 0 if res.get("state") in ("READY_FOR_APPROVAL", "CREATED", "DISCARDED", "NOTHING_OPEN") else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
