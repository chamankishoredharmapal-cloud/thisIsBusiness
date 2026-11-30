"""TEST FIXTURES ONLY - fake company files with the same table/column names as Vyapar 37.1 (subset), used to test the
connector, firm separation, ageing, empty data, schema drift and lock handling. They are NOT Vyapar data and are
never written to the real data dir (connector/sync.py refuses that). All names start with 'FIXTURE'.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
FIX_DIR = os.path.join(HERE, "fixtures")

DDL = """
CREATE TABLE kb_firms (firm_id INTEGER PRIMARY KEY, firm_name varchar(256), firm_state varchar(32));
CREATE TABLE kb_names (name_id INTEGER PRIMARY KEY, full_name varchar(50), name_type INTEGER, name_gstin_number varchar(32),
  name_state varchar(32), date_created datetime, name_is_active INTEGER, amount double);
CREATE TABLE kb_tax_code (tax_code_id INTEGER PRIMARY KEY, tax_code_name varchar(32), tax_rate double);
CREATE TABLE kb_item_units (unit_id INTEGER PRIMARY KEY, unit_name varchar(30), unit_short_name varchar(10));
CREATE TABLE kb_items (item_id INTEGER PRIMARY KEY, item_name varchar(256), item_sale_unit_price double, item_tax_id INTEGER,
  item_hsn_sac_code varchar(32), base_unit_id INTEGER, item_is_active INTEGER);
CREATE TABLE kb_paymentTypes (paymentType_id INTEGER PRIMARY KEY, paymentType_type varchar(30), paymentType_name varchar(30));
CREATE TABLE kb_transactions (txn_id INTEGER PRIMARY KEY, txn_date_created datetime, txn_name_id INTEGER, txn_cash_amount double,
  txn_balance_amount double, txn_type INTEGER, txn_date date, txn_discount_amount double, txn_tax_amount double,
  txn_due_date date, txn_ref_number_char varchar(50), txn_firm_id INTEGER, txn_invoice_prefix varchar(10),
  txn_round_off_amount double, txn_current_balance double, txn_payment_type_id INTEGER, txn_ac1_amount double,
  txn_ac2_amount double, txn_ac3_amount double, txn_tcs_tax_amount double, txn_status INTEGER, txn_payment_status INTEGER);
CREATE TABLE kb_lineitems (lineitem_id INTEGER PRIMARY KEY, lineitem_txn_id INTEGER, item_id INTEGER, quantity double,
  priceperunit double, total_amount double, lineitem_tax_amount double, lineitem_discount_amount double,
  lineitem_tax_id INTEGER, lineitem_unit_id INTEGER);
CREATE TABLE txn_payment_mapping (id INTEGER PRIMARY KEY, payment_id INTEGER, txn_id INTEGER, amount double);
"""

TODAY = date(2026, 11, 26)


def _base(path, firms=True):
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    db.executescript(DDL)
    db.executemany("INSERT INTO kb_tax_code VALUES (?,?,?)", [(1, "IGST@0%", 0), (16, "GST@5%", 5), (18, "GST@12%", 12)])
    db.execute("INSERT INTO kb_item_units VALUES (15, 'PIECES', 'Pcs')")
    db.executemany("INSERT INTO kb_paymentTypes VALUES (?,?,?)", [(1, "CASH", "Cash"), (2, "CHEQUE", "Cheque")])
    if firms:
        db.executemany("INSERT INTO kb_firms VALUES (?,?,?)", [(1, "FIXTURE Alpha", "Karnataka"), (2, "FIXTURE Beta", "Kerala")])
    db.executemany("INSERT INTO kb_names VALUES (?,?,?,?,?,?,?,?)", [
        (1, "FIXTURE Expense Tea", 2, None, None, "2026-01-01 10:00:00", 1, 0),
        (2, "FIXTURE Shared Customer", 1, "29ABCDE1234F1Z5", "Karnataka", "2026-01-01 10:00:00", 1, 0),
        (3, "FIXTURE Alpha Only", 1, None, None, "2026-01-01 10:00:00", 1, 0),
        (4, "FIXTURE Beta Only", 1, None, None, "2026-01-01 10:00:00", 1, 0),
        (5, "FIXTURE No Sales", 1, None, None, "2026-01-01 10:00:00", 1, 0)])
    db.executemany("INSERT INTO kb_items VALUES (?,?,?,?,?,?,?)", [
        (1, "FIXTURE Shirt", 500, 16, "6205", 15, 1), (2, "FIXTURE Saree", 2000, 16, "5407", 15, 1),
        (3, "FIXTURE Towel", 100, None, None, 15, 1)])
    return db


def sale(db, txn_id, firm, inv, d, cust, lines, received, later_paid=0.0, tax_id=None, due_days=0):
    """lines: [(item_id, qty, rate, tax_rate)]; tax is added on top like Vyapar's tax-exclusive sale."""
    tot = 0.0
    for i, (item, q, r, tr) in enumerate(lines):
        base = q * r
        tax = round(base * tr / 100, 2)
        amt = base + tax
        tot += amt
        db.execute("INSERT INTO kb_lineitems VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (txn_id * 10 + i, txn_id, item, q, r, amt, tax, 0, {0: None, 5: 16, 12: 18}[tr], 15))
    bal = round(tot - received, 2)
    db.execute("INSERT INTO kb_transactions VALUES (?,?,?,?,?,1,?,0,0,?,?,?,NULL,0,?,1,0,0,0,0,1,?)",
               (txn_id, d.isoformat() + " 09:00:00", cust, received, bal, d.isoformat() + " 00:00:00",
                (d + timedelta(days=due_days)).isoformat() + " 00:00:00", inv, firm, round(bal - later_paid, 2),
                1 if bal - later_paid <= 0 else 2))
    db.execute("INSERT INTO txn_payment_mapping (payment_id, txn_id, amount) VALUES (1, ?, ?)", (txn_id, received))
    return tot


def make_multi_firm(path):
    db = _base(path)
    # Both firms use invoice number "1" - they must never be merged.
    sale(db, 1, 1, "1", TODAY, 2, [(1, 2, 500, 5)], received=1050)                       # Alpha 1050 paid, today
    sale(db, 2, 2, "1", TODAY - timedelta(days=3), 2, [(2, 1, 2000, 5)], received=1000)  # Beta 2100, 1100 due
    sale(db, 3, 1, "2", TODAY - timedelta(days=45), 3, [(3, 10, 100, 0), (1, 1, 500, 12)], received=0,
         later_paid=500, due_days=15)                                                    # Alpha 1560, 1060 due, 45 d
    sale(db, 4, 2, "2", TODAY - timedelta(days=100), 4, [(3, 5, 100, 0)], received=0, due_days=30)  # Beta 500 due, 100 d
    # a non-sale transaction type (payment-in style, type 3): must be counted, not treated as a sale
    db.execute("INSERT INTO kb_transactions (txn_id, txn_type, txn_date, txn_name_id, txn_firm_id, txn_cash_amount, "
               "txn_balance_amount, txn_current_balance, txn_ref_number_char) VALUES (5, 3, ?, 3, 1, 500, 0, 0, '')",
               (TODAY.isoformat(),))
    db.commit()
    db.close()


def make_empty(path):
    db = _base(path)
    db.commit()
    db.close()


def make_schema_drift(path):
    db = _base(path)
    db.execute("ALTER TABLE kb_transactions RENAME COLUMN txn_current_balance TO txn_balance_now")
    db.commit()
    db.close()


def make_unknown_firm(path):
    db = _base(path)
    sale(db, 1, 9, "1", TODAY, 2, [(1, 1, 500, 0)], received=500)
    db.commit()
    db.close()


EXPECTED_MULTI = {
    1: {"name": "FIXTURE Alpha", "sales": 2, "total": 1050 + 1560, "received": 1050 + 500, "outstanding": 1060},
    2: {"name": "FIXTURE Beta", "sales": 2, "total": 2100 + 500, "received": 1000, "outstanding": 1100 + 500},
}


def build_all():
    os.makedirs(FIX_DIR, exist_ok=True)
    paths = {k: os.path.join(FIX_DIR, f"{k}.vyp.sqlite") for k in ("fixture_company", "fixture_empty", "fixture_schema_drift",
                                                                    "fixture_unknown_firm")}
    make_multi_firm(paths["fixture_company"])
    make_empty(paths["fixture_empty"])
    make_schema_drift(paths["fixture_schema_drift"])
    make_unknown_firm(paths["fixture_unknown_firm"])
    return paths


if __name__ == "__main__":
    print(build_all())
