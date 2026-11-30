"""Extract + validate + normalize from an in-memory COPY of the Vyapar company database.

Vyapar field meanings used here were checked against the real test company (2026-11-26):
  kb_firms.firm_id/firm_name                     -> firms (rajulu=1, ranilu=2)
  kb_names (name_type=1)                         -> customers/parties; name_type=2 rows are expense categories
  kb_items                                       -> items; tax via item_tax_id -> kb_tax_code.tax_rate
  kb_transactions (txn_type=1)                   -> sales. total = txn_cash_amount + txn_balance_amount
                                                    (matches the sum of line items); outstanding = txn_current_balance
                                                    (balance after later payments); received = total - outstanding
  kb_lineitems                                   -> sale lines (quantity, priceperunit, total_amount, lineitem_tax_amount,
                                                    lineitem_tax_id -> kb_tax_code)
  txn_ref_number_char (+ txn_invoice_prefix)     -> invoice number;  txn_date -> invoice date; txn_due_date -> due date
Other txn_type values are NOT interpreted: they are only counted and reported (no guessing of their meaning).
"""
from __future__ import annotations

import sqlite3

SALE = 1
PARTY_NAME_TYPE = 1
REQUIRED = {
    "kb_firms": {"firm_id", "firm_name"},
    "kb_names": {"name_id", "full_name", "name_type"},
    "kb_items": {"item_id", "item_name"},
    "kb_transactions": {"txn_id", "txn_type", "txn_date", "txn_name_id", "txn_firm_id", "txn_cash_amount",
                        "txn_balance_amount", "txn_current_balance", "txn_ref_number_char"},
    "kb_lineitems": {"lineitem_id", "lineitem_txn_id", "item_id", "quantity", "priceperunit", "total_amount"},
    "kb_tax_code": {"tax_code_id", "tax_rate"},
}
TOL = 0.05


class ValidationError(Exception):
    def __init__(self, code, detail):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def _d(v):
    return str(v)[:10] if v else None


def _f(v):
    return float(v) if v is not None else 0.0


def check_schema(db: sqlite3.Connection):
    for t, cols in REQUIRED.items():
        have = {r[1] for r in db.execute(f'PRAGMA table_info("{t}")')}
        if not have:
            raise ValidationError("SCHEMA_MISMATCH", f"table {t} missing (Vyapar version changed?)")
        miss = cols - have
        if miss:
            raise ValidationError("SCHEMA_MISMATCH", f"{t} lacks columns {sorted(miss)}")


def extract(db: sqlite3.Connection) -> dict:
    """Returns normalized records + warnings. Raises ValidationError on anything that would make the data wrong."""
    check_schema(db)
    db.row_factory = sqlite3.Row
    cols = lambda t: {r[1] for r in db.execute(f'PRAGMA table_info("{t}")')}  # noqa: E731
    tx_cols, li_cols, nm_cols, it_cols = cols("kb_transactions"), cols("kb_lineitems"), cols("kb_names"), cols("kb_items")
    opt = lambda c, have, default="NULL": c if c in have else f"{default} AS {c}"  # noqa: E731
    warnings: list[str] = []
    tax = {r["tax_code_id"]: _f(r["tax_rate"]) for r in db.execute("select tax_code_id, tax_rate from kb_tax_code")}
    units = {}
    if cols("kb_item_units"):
        units = {r[0]: r[1] for r in db.execute("select unit_id, unit_short_name from kb_item_units")}
    ptypes = {}
    if cols("kb_paymentTypes"):
        ptypes = {r[0]: r[1] for r in db.execute("select paymentType_id, paymentType_name from kb_paymentTypes")}

    pay_map: dict = {}
    if {"txn_id", "payment_id"} <= cols("txn_payment_mapping"):
        for r in db.execute("select txn_id, payment_id from txn_payment_mapping order by id"):
            if ptypes.get(r[1]):
                pay_map.setdefault(r[0], []).append(ptypes[r[1]])

    firms = [{"firm_id": r["firm_id"], "name": r["firm_name"] or f"Firm {r['firm_id']}",
              "state": r["firm_state"] if "firm_state" in r.keys() else None}
             for r in db.execute("select * from kb_firms order by firm_id")]
    firm_ids = {f["firm_id"] for f in firms}
    if not firms:
        raise ValidationError("NO_FIRMS", "the company file has no firms")
    if len({f["name"] for f in firms}) != len(firms):
        warnings.append("two firms share a name; they are kept apart by firm_id")

    names = {r["name_id"]: r for r in db.execute(
        f"select name_id, full_name, name_type, {opt('name_gstin_number', nm_cols)}, {opt('name_state', nm_cols)}, "
        f"{opt('date_created', nm_cols)}, {opt('name_is_active', nm_cols, '1')}, {opt('amount', nm_cols, '0')} from kb_names")}
    customers = [{"customer_id": k, "name": r["full_name"], "has_gstin": bool((r["name_gstin_number"] or "").strip()),
                  "state": r["name_state"] or None, "created_at": r["date_created"],
                  "is_active": int(r["name_is_active"] if r["name_is_active"] is not None else 1),
                  "vyapar_party_balance": _f(r["amount"])}
                 for k, r in names.items() if r["name_type"] == PARTY_NAME_TYPE]
    cust_ids = {c["customer_id"] for c in customers}

    items = [{"item_id": r["item_id"], "name": r["item_name"], "hsn": r["item_hsn_sac_code"] or None,
              "unit": units.get(r["base_unit_id"]), "default_price": _f(r["item_sale_unit_price"]),
              "tax_rate": tax.get(r["item_tax_id"]), "is_active": int(r["item_is_active"] if r["item_is_active"] is not None else 1)}
             for r in db.execute(f"select item_id, item_name, {opt('item_hsn_sac_code', it_cols)}, {opt('base_unit_id', it_cols)}, "
                                 f"{opt('item_sale_unit_price', it_cols, '0')}, {opt('item_tax_id', it_cols)}, "
                                 f"{opt('item_is_active', it_cols, '1')} from kb_items order by item_id")]
    item_names = {i["item_id"]: i["name"] for i in items}

    other_types = {r[0]: r[1] for r in db.execute(
        "select txn_type, count(*) from kb_transactions where txn_type != ? group by txn_type", (SALE,))}

    sales, sale_items = [], []
    tx = db.execute(
        f"select txn_id, txn_date, txn_name_id, txn_firm_id, txn_cash_amount, txn_balance_amount, txn_current_balance, "
        f"txn_ref_number_char, {opt('txn_invoice_prefix', tx_cols)}, {opt('txn_due_date', tx_cols)}, "
        f"{opt('txn_date_created', tx_cols)}, {opt('txn_tax_amount', tx_cols, '0')}, {opt('txn_discount_amount', tx_cols, '0')}, "
        f"{opt('txn_round_off_amount', tx_cols, '0')}, {opt('txn_ac1_amount', tx_cols, '0')}, {opt('txn_ac2_amount', tx_cols, '0')}, "
        f"{opt('txn_ac3_amount', tx_cols, '0')}, {opt('txn_tcs_tax_amount', tx_cols, '0')}, {opt('txn_payment_type_id', tx_cols)}, "
        f"{opt('txn_status', tx_cols)}, {opt('txn_payment_status', tx_cols)} "
        f"from kb_transactions where txn_type = ? order by txn_date, txn_id", (SALE,)).fetchall()
    lines_by_txn: dict = {}
    for r in db.execute(f"select lineitem_id, lineitem_txn_id, item_id, quantity, priceperunit, total_amount, "
                        f"{opt('lineitem_tax_amount', li_cols, '0')}, {opt('lineitem_discount_amount', li_cols, '0')}, "
                        f"{opt('lineitem_tax_id', li_cols)}, {opt('lineitem_unit_id', li_cols)} from kb_lineitems order by lineitem_id"):
        lines_by_txn.setdefault(r["lineitem_txn_id"], []).append(r)

    for t in tx:
        fid = t["txn_firm_id"]
        if fid not in firm_ids:
            raise ValidationError("UNKNOWN_FIRM", f"sale {t['txn_id']} belongs to firm_id {fid}, which is not in kb_firms")
        total = round(_f(t["txn_cash_amount"]) + _f(t["txn_balance_amount"]), 2)
        outstanding = round(_f(t["txn_current_balance"]), 2)
        received = round(total - outstanding, 2)
        cid = t["txn_name_id"]
        if cid not in cust_ids:
            warnings.append(f"sale {t['txn_id']}: customer id {cid} is not a party record")
        prefix = (t["txn_invoice_prefix"] or "").strip()
        inv = f"{prefix}{t['txn_ref_number_char'] or ''}".strip() or f"#{t['txn_id']}"
        lines = lines_by_txn.get(t["txn_id"], [])
        line_sum = round(sum(_f(x["total_amount"]) for x in lines), 2)
        line_tax = round(sum(_f(x["lineitem_tax_amount"]) for x in lines), 2)
        txn_tax = _f(t["txn_tax_amount"])
        extras = _f(t["txn_ac1_amount"]) + _f(t["txn_ac2_amount"]) + _f(t["txn_ac3_amount"])
        expect = line_sum - _f(t["txn_discount_amount"]) + txn_tax + _f(t["txn_round_off_amount"]) + extras + _f(t["txn_tcs_tax_amount"])
        if lines and abs(expect - total) > TOL:
            warnings.append(f"sale {inv} (firm {fid}): lines {line_sum:.2f} + adjustments = {expect:.2f}, invoice total {total:.2f}")
        if outstanding < -TOL or outstanding > total + TOL:
            warnings.append(f"sale {inv} (firm {fid}): outstanding {outstanding:.2f} outside 0..{total:.2f}")
        sales.append({
            "sale_id": t["txn_id"], "firm_id": fid, "invoice_no": inv, "invoice_date": _d(t["txn_date"]),
            "due_date": _d(t["txn_due_date"]), "customer_id": cid,
            "customer_name": names[cid]["full_name"] if cid in names else None,
            "subtotal": line_sum, "discount": _f(t["txn_discount_amount"]), "tax": round(line_tax + txn_tax, 2),
            "round_off": _f(t["txn_round_off_amount"]), "extra_charges": round(extras, 2), "total": total,
            "received": received, "received_at_sale": round(_f(t["txn_cash_amount"]), 2), "outstanding": outstanding,
            "payment_type": ptypes.get(t["txn_payment_type_id"]) or ", ".join(dict.fromkeys(pay_map.get(t["txn_id"], []))) or None,
            "created_at": t["txn_date_created"],
            "line_count": len(lines)})
        for x in lines:
            sale_items.append({
                "line_id": x["lineitem_id"], "sale_id": t["txn_id"], "firm_id": fid, "item_id": x["item_id"],
                "item_name": item_names.get(x["item_id"]), "qty": _f(x["quantity"]), "rate": _f(x["priceperunit"]),
                "discount": _f(x["lineitem_discount_amount"]), "tax_rate": tax.get(x["lineitem_tax_id"], 0.0),
                "tax_amount": _f(x["lineitem_tax_amount"]), "amount": _f(x["total_amount"]),
                "unit": units.get(x["lineitem_unit_id"])})
    orphan = set(lines_by_txn) - {t["txn_id"] for t in db.execute("select txn_id from kb_transactions")}
    if orphan:
        warnings.append(f"{len(orphan)} line-item groups reference missing transactions (ignored)")

    # cross-check: party balance in Vyapar vs outstanding of its sales (differs legitimately with opening balances,
    # payments, other transaction types) - reported, not corrected
    out_by = {}
    for s in sales:
        out_by[s["customer_id"]] = out_by.get(s["customer_id"], 0) + s["outstanding"]
    for c in customers:
        if abs(c["vyapar_party_balance"] - out_by.get(c["customer_id"], 0.0)) > TOL and not other_types:
            warnings.append(f"party {c['name']}: Vyapar balance {c['vyapar_party_balance']:.2f} vs sales outstanding "
                            f"{out_by.get(c['customer_id'], 0.0):.2f}")
    return {"firms": firms, "customers": customers, "items": items, "sales": sales, "sale_items": sale_items,
            "other_transactions_by_type": other_types, "warnings": warnings,
            "source_counts": {"firms": len(firms), "names_total": len(names), "parties": len(customers),
                              "expense_categories": sum(1 for r in names.values() if r["name_type"] == 2),
                              "items": len(items), "transactions_total": len(tx) + sum(other_types.values()),
                              "sales": len(sales), "sale_lines": len(sale_items)}}
