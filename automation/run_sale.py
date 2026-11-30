"""Usage:  run-sale.cmd invoice.json        (or: python run_sale.py invoice.json)

Fills a NEW Vyapar Sale from a structured invoice, verifies every field and the total, and stops at
READY_FOR_APPROVAL. It never saves. Emergency stop: press Pause, turn Scroll Lock ON, create a file
named STOP in this folder, press Ctrl+C here, or click any other window.

Add --debug for the detailed step log (normal mode prints only the timing table and result).

Exit codes: 0 READY_FOR_APPROVAL, 2 FAILED, 3 ABORTED, 4 AMBIGUOUS_MATCH, 5 invalid input.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from vyapar_operator import perf  # noqa: E402
from vyapar_operator.safety_guard import AutomationStop  # noqa: E402
from vyapar_operator.sale_workflow import SaleRun, load_invoice  # noqa: E402


def main(argv):
    debug = "--debug" in argv
    argv = [a for a in argv if a != "--debug"]
    result_path = None
    if "--result" in argv:
        i = argv.index("--result")
        result_path = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) != 2 or argv[1] in ("-h", "--help", "/?"):
        print(__doc__)
        return 5
    try:
        inv = load_invoice(argv[1])
    except (AutomationStop, OSError, ValueError) as e:
        print(f"INVALID INPUT: {e}")
        return 5
    print(f"Customer: {inv['customer']}")
    for i, it in enumerate(inv["items"], 1):
        print(f"  {i}. {it['name']}  qty {it['quantity']}  rate {it['rate'] if it['rate'] is not None else '(item default)'}")
    print("Emergency stop: Pause key / Scroll Lock ON / Ctrl+C / click away from Vyapar\n")
    run = SaleRun(inv, verbose=debug)
    state = run.run()
    path = run.save_report()
    if result_path:
        import json
        rep = run.report()
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({"final_state": rep["final_state"], "error": rep["error"], "elapsed_ms": rep["elapsed_ms"],
                       "result": rep["result"], "run_log": path}, f, indent=2, default=str)
    print(perf.table())
    print()
    print("=" * 60)
    if state == "READY_FOR_APPROVAL":
        for ln in run.result["lines"]:
            print(f"  row {ln['row']}: {ln['item']}  {ln['qty']} x {ln['rate']}  tax {ln['tax']}  = {ln['amount']}  [OK]")
        t = run.result["total"]
        print(f"  TOTAL  expected {t['expected_total']}   Vyapar {t['vyapar_total']}   [MATCH]")
        print(f"\n  READY_FOR_APPROVAL  ({run.report()['elapsed_ms']} ms) - bill is filled and NOT saved.")
        print("  Check it in Vyapar, then press Save yourself (or discard it).")
    else:
        print(f"  {state}: {run.error['code']} - {run.error['detail']}")
        print("  Nothing was saved. Check the Vyapar screen before continuing.")
    print(f"  run log: {path}")
    print("=" * 60)
    if state == "READY_FOR_APPROVAL":
        return 0
    if run.error and run.error["code"] == "AMBIGUOUS_MATCH":
        return 4
    return 3 if state == "ABORTED" else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
