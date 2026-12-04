"""Read-only: e-way bill readiness of the company file (firm GSTIN, e-way settings, per-invoice e-way columns)."""
import os, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vvoice import config  # noqa: E402  (default = this computer's company file from voice\config.json)
p = sys.argv[1] if len(sys.argv) > 1 else config.load().get("company_file")
if not p:
    sys.exit("No company file: pass its path, or run Setup.cmd first.")
c = sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True)
print("firms:", list(c.execute("select firm_id, firm_name, coalesce(firm_gstin_number,''), firm_state, firm_pincode from kb_firms")))
tabs = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
st = "kb_settings" if "kb_settings" in tabs else None
if st:
    cols = [r[1] for r in c.execute(f"pragma table_info({st})")]
    k, v = cols[1], cols[2]
    print("settings:", list(c.execute(f"select {k}, {v} from {st} where upper({k}) like '%EWAY%' or upper({k}) like '%GSTIN%' or upper({k}) like '%EINVOICE%' or upper({k}) like '%TRANSPORT%' or upper({k}) like '%VEHICLE%'")))
cols = [r[1] for r in c.execute("pragma table_info(kb_transactions)")]
ew = [x for x in cols if "eway" in x or "vehicle" in x or "transport" in x or "distance" in x or "delivery" in x]
print("txn e-way/transport columns:", ew)
print("rows:", list(c.execute(f"select txn_id, {', '.join(ew)} from kb_transactions")))
print("party gstin:", list(c.execute("select full_name, coalesce(name_gstin_number,''), name_state, pincode from kb_names where name_type=1")))
