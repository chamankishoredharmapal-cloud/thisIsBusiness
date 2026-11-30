"""Create the synthetic multi-bill test records in the TEST company (approved by the user in chat, 2026-11-25).
Each record: prepare (fill + read back, not saved) -> approval bound to that exact preview -> commit -> proof."""
import json
import os
import subprocess
import sys
import time

AUTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, AUTO)
from vyapar_operator import approval, db_audit  # noqa: E402

CF = json.load(open(os.path.join(AUTO, "config", "test_guard.json")))["company_file"]
RUNS = os.path.join(AUTO, "runs")
SRC = "user approval in chat 2026-11-25 ('Yes, create them') for synthetic multi-bill test data"
FIX = [("party", {"name": "VT Lakshmi Silks", "no_gst": True}),
       ("party", {"name": "VT Lakshmi Sarees", "no_gst": True}),
       ("party", {"name": "VT Kumar Textiles", "no_gst": True}),
       ("item", {"name": "VT Cotton Towel", "hsn": "5407", "tax": "None", "price": 120, "price_includes_tax": False, "unit": "PIECES (Pcs)"}),
       ("item", {"name": "VT Dhoti", "hsn": "5407", "tax": "None", "price": 350, "price_includes_tax": False, "unit": "PIECES (Pcs)"}),
       ("item", {"name": "VT Silk Saree", "hsn": "5407", "tax": "GST@5%", "price": 1500, "price_includes_tax": False, "unit": "PIECES (Pcs)"}),
       ("item", {"name": "VT Silk Saree Premium", "hsn": "5407", "tax": "GST@5%", "price": 3000, "price_includes_tax": False, "unit": "PIECES (Pcs)"})]


def run(*a):
    out = os.path.join(RUNS, f"fixture-{int(time.time() * 1000)}.json")
    subprocess.run([sys.executable, "-X", "utf8", os.path.join(AUTO, "run_master.py"), *a, "--result", out],
                   cwd=AUTO, capture_output=True, text=True)
    return json.load(open(out, encoding="utf-8"))


print("BEFORE", db_audit.snapshot(CF))
for kind, spec in FIX:
    sp = os.path.join(RUNS, f"fixture-spec-{int(time.time() * 1000)}.json")
    json.dump(spec, open(sp, "w"), indent=2)
    r = run("prepare", kind, sp)
    if r.get("state") != "READY_FOR_APPROVAL":
        print("PREPARE FAILED", spec["name"], r.get("error"))
        run("discard", kind)
        continue
    ap = os.path.join(RUNS, f"fixture-approval-{int(time.time() * 1000)}.json")
    json.dump({"kind": kind, "request_fp": r["request_fp"], "preview_fp": r["preview_fp"], "approved_at": time.time(),
               "source": SRC, "nonce": os.urandom(8).hex()}, open(ap, "w"), indent=2)
    c = run("commit", kind, sp, "--approval", ap)
    print(f"{kind:<5} {spec['name']:<24} preview={r['preview']} -> {c.get('state')} {c.get('proof', {}).get('new_row') if c.get('proof') else c.get('error')}")
print("AFTER ", db_audit.snapshot(CF))
