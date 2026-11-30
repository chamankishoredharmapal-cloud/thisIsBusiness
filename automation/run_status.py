"""Bill state between bills.
  python run_status.py status [--result out.json]                       read-only
  python run_status.py discard --customer NAME --total 500 [--result]   explicit human instruction only
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from vyapar_operator import bill_state  # noqa: E402
from vyapar_operator.sale_workflow import load_test_guard  # noqa: E402


def arg(a, k):
    return a[a.index(k) + 1] if k in a else None


def main(a):
    res_path = arg(a, "--result")
    cf = (load_test_guard() or {}).get("company_file")
    if len(a) > 1 and a[1] == "status":
        res = bill_state.status(cf)
    elif len(a) > 1 and a[1] == "check" and arg(a, "--expected"):
        # previous-bill check: live status + is the latest saved sale exactly the prepared bill?
        with open(arg(a, "--expected"), encoding="utf-8") as f:
            exp = json.load(f)
        res = bill_state.status(cf)
        res["saved_check"] = bill_state.compare_saved(exp["bill"], res.get("last_saved"), exp.get("counts"),
                                                      res.get("counts")) if exp.get("bill") else None
    elif len(a) > 1 and a[1] == "discard" and arg(a, "--customer") and arg(a, "--total"):
        res = bill_state.discard(arg(a, "--customer"), arg(a, "--total"))
    else:
        print(__doc__)
        return 5
    if res_path:
        with open(res_path, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=2, default=str)
    print(json.dumps(res, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
