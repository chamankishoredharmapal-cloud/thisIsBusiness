"""Read-only: count transactions in the test company file (proves nothing was saved)."""
import os, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vvoice import config  # noqa: E402  (default = this computer's company file from voice\config.json)
p = sys.argv[1] if len(sys.argv) > 1 else config.load().get("company_file")
if not p:
    sys.exit("No company file: pass its path, or run Setup.cmd first.")
c = sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True)
t = [r[0] for r in c.execute("select name from sqlite_master where type='table' and name like '%txn%' or name='kb_transactions'")]
print("txn tables:", t)
cols = [r[1] for r in c.execute("pragma table_info(kb_transactions)")]
print("kb_transactions rows:", c.execute("select count(*) from kb_transactions").fetchone()[0])
sel = [x for x in ("txn_id", "txn_type", "txn_date", "txn_cash_amount", "txn_balance_amount", "txn_ref_number_char", "txn_date_created") if x in cols]
for r in c.execute(f"select {','.join(sel)} from kb_transactions order by txn_id"):
    print(dict(zip(sel, r)))
print("kb_lineitems rows:", c.execute("select count(*) from kb_lineitems").fetchone()[0])
