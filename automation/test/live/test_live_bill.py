"""Live test of LiveBill operations on the open (unsaved) TEST Sale form. Never saves."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from vyapar_operator.live_bill import LiveBill  # noqa: E402
from vyapar_operator.safety_guard import AutomationStop  # noqa: E402

lb = LiveBill()


def step(label, fn, *a):
    t = time.perf_counter()
    try:
        r = lb.run(fn, *a)
        print(f"{int((time.perf_counter() - t) * 1000):6d} ms  OK    {label}: {r if not isinstance(r, dict) else {k: v for k, v in r.items() if k in ('row', 'amount', 'expected_amount', 'customer', 'received', 'total', 'balance', 'blank', 'firm', 'opened', 'changed')}}")
        return r
    except AutomationStop as e:
        print(f"{int((time.perf_counter() - t) * 1000):6d} ms  STOP  {label}: {e.code} {e.detail}")
        raise


t = time.perf_counter()
s = lb.screen()
print(f"{int((time.perf_counter() - t) * 1000):6d} ms  screen: sale_open={s['sale_open']} customer={s.get('customer')!r} "
      f"filled={[(x['row'], x['item'], x['qty']) for x in s.get('filled', [])]} total={s.get('total')} dialogs={s['dialogs']}")
step("ensure_sale", lb.ensure_sale)
step("set_customer VT Lakshmi Silks", lb.set_customer, "VT Lakshmi Silks")
r = step("add VT Dhoti 2 x 350", lb.add_item, 0, "VT Dhoti", 2, 350)
row = r["row"]
step("qty -> 5", lb.set_qty, row, "VT Dhoti", 5, 350)
step("rate -> 400", lb.set_rate, row, "VT Dhoti", 5, 400)
step("remove row 1 (Sample Item)", lb.clear_row, 0, "Sample Item")
step("put back row 1", lb.fill_row, 0, "Sample Item", 2, 100)
step("receive 500", lb.set_received, 500)
step("no payment", lb.set_received, 0)
step("verify_all", lb.verify_all, "VT Lakshmi Silks",
     [{"row": 0, "name": "Sample Item", "qty": 2, "rate": 100}, {"row": row, "name": "VT Dhoti", "qty": 5, "rate": 400}], 0)
