"""Offline tests: party / item / e-way bill voice flows, GSTIN validation (no Vyapar input).
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_master_offline.py"""
import os
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import ewaybill, gstin  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.master_session import parse_hsn, parse_price, parse_price_mode, parse_tax, parse_unit  # noqa: E402
from vvoice.session import Session  # noqa: E402

ok = bad = 0


def check(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print(f"FAIL {name}: got {got!r} want {want!r}")


CAT = Catalog("fake", firms=["Alpha"], parties=["Customer One", "Customer Two"],
              items=[{"name": "Sample Item", "price": 100, "tax_id": None}])
G = "36AAACR1234A1Z4"

# ---- GSTIN
check("gstin valid", gstin.validate(G)["valid"], True)
check("gstin state", gstin.validate(G)["state"], "Telangana")
check("gstin bad check char", gstin.validate(G[:-1] + "X")["valid"], False)
check("gstin bad state", gstin.validate("00AAACR1234A1Z" + gstin.check_char("00AAACR1234A1Z"))["valid"], False)
check("gstin short", gstin.validate("36AAACR1234")["valid"], False)
check("gstin speech", gstin.from_speech("GST number is 36 A A A C R 1 2 3 4 A 1 Z 4"), G)

# ---- item field parsers
check("tax 5%", parse_tax("gst 5 percent"), "GST@5%")
check("tax 18", parse_tax("eighteen percent gst".replace("eighteen", "18")), "GST@18%")
check("tax igst", parse_tax("IGST 12%"), "IGST@12%")
check("tax exempt", parse_tax("it is exempt"), "Exempt")
check("tax none", parse_tax("no tax"), "None")
check("tax invalid", parse_tax("gst 7 percent"), ("BAD", "7"))
check("unit pieces", parse_unit("unit pieces"), "PIECES (Pcs)")
check("unit meters", parse_unit("sold in meters"), "METERS (Mtr)")
check("unit unknown", parse_unit("unit flurbs"), None)
check("hsn", parse_hsn("HSN code 5407"), "5407")
check("hsn words", parse_hsn("hsn five four zero seven"), "5407")
check("hsn bad", parse_hsn("hsn 54073"), ("BAD", "54073"))
check("price", parse_price("selling price 1,250".replace(",", "")), 1250.0)
check("price mode without", parse_price_mode("price without tax"), False)
check("price mode with", parse_price_mode("including tax"), True)

# ---- party flow: full conversation, approval only by explicit word
s = Session(CAT)
o = s.handle("add a new party")
check("party asks name", "name" in o["question"]["text"].lower(), True)
o = s.handle("Customer Three")
check("party asks gst", "GSTIN" in o["question"]["text"], True)
o = s.handle("gst number is 36 A A A C R 1 2 3 4 A 1 Z 9")   # wrong check char
check("bad gstin re-asked", "GSTIN problem" in o["question"]["text"], True)
o = s.handle("gst number is 36 A A A C R 1 2 3 4 A 1 Z 4")
check("asks to prepare", "fill the Add Party form" in o["question"]["text"], True)
check("spec", o["flow"]["spec"], {"name": "Customer Three", "gstin": G, "phone": None, "no_gst": False})
o = s.handle("yes")
check("prepare action", o["action"], "PREPARE_MASTER")
o = s.master_prepared({"state": "READY_FOR_APPROVAL", "preview_fp": "fp",
                       "preview": {"name": "Customer Three", "gstin": G, "gst_type": "Registered Business - Regular",
                                   "state": "Telangana", "phone": "", "gstin_check": "We could not verify GSTIN"}})
check("preview warns unverified", "UNVERIFIED GSTIN" in o["question"]["text"], True)
check("checksum is not proof", "NOT proof" in o["question"]["text"], True)
check("summary shows both checks", "Vyapar online verification: We could not verify GSTIN" in o["flow"]["summary"]
      and "does NOT prove" in o["flow"]["summary"], True)
check("plain yes does not commit", s.handle("yes")["action"], None)
check("approve commits", s.handle("approve")["action"], "COMMIT_MASTER")
o = s.master_finished({"state": "CREATED"}, Catalog("fake", ["Alpha"], ["Customer One", "Customer Three"], CAT.items))
check("flow closed", o["flow"], None)

# ---- existing party is never re-created
s = Session(CAT)
o = s.handle("create new party named customer one")
check("existing party refused", "already exists" in o["question"]["text"], True)

# ---- sale -> unknown customer -> create -> sale resumes
s = Session(CAT)
o = s.handle("sale for Delta Traders in Alpha 2 sample items at 100")
check("unknown customer offers creation", "create new party" in o["question"]["text"], True)
o = s.handle("create new party")
check("prefilled name", o["flow"]["spec"]["name"], "Delta Traders")
o = s.handle("no GST")
check("ready to prepare", "fill the Add Party form" in o["question"]["text"], True)
s.handle("yes")
s.master_prepared({"state": "READY_FOR_APPROVAL", "preview_fp": "x", "preview": {"name": "Delta Traders"}})
s.handle("approve")
o = s.master_finished({"state": "CREATED"}, Catalog("fake", ["Alpha"], ["Customer One", "Delta Traders"], CAT.items))
check("sale resumed and ready", (o["draft"]["customer"]["value"], o["ready"]), ("Delta Traders", True))

# ---- item flow asks only what is missing, never defaults
s = Session(CAT)
o = s.handle("create new item called silk saree")
check("item asks gst (not HSN)", "GST rate" in o["question"]["text"], True)
o = s.handle("gst 5 percent")
check("item asks price (not unit)", "selling price" in o["question"]["text"], True)
o = s.handle("1500")
check("item asks price mode", "with tax or without" in o["question"]["text"], True)
o = s.handle("without tax")
check("item ready", "fill the Add Item form" in o["question"]["text"], True)
check("defaults announced", "HSN 5407 (default)" in o["question"]["text"] and "PIECES (Pcs) (default)" in o["question"]["text"], True)
check("item spec", o["flow"]["spec"], {"name": "Silk Saree", "hsn": "5407", "tax": "GST@5%", "price": 1500.0,
                                        "price_includes_tax": False, "unit": "PIECES (Pcs)"})
s.handle("yes")
s.master_prepared({"state": "READY_FOR_APPROVAL", "preview_fp": "x", "preview": {"name": "Silk Saree"}})
o = s.handle("cancel")
check("cancel at preview discards", o["action"], "DISCARD_MASTER")
s = Session(CAT)
o = s.handle("add new item sample item")
check("existing item refused", "already exists" in o["question"]["text"], True)
s = Session(CAT)
o = s.handle("new item cotton towel gst 7 percent")
check("invalid rate refused", "not a GST rate" in o["question"]["text"], True)

# ---- item defaults + explicit overrides
s = Session(CAT)
o = s.handle("create new item called gift box, gst 12 percent, price 250 with tax")
check("word in name does not change unit", o["flow"]["spec"]["unit"], "PIECES (Pcs)")
check("default hsn", o["flow"]["spec"]["hsn"], "5407")
o = s.handle("unit meters")
check("unit override", o["flow"]["spec"]["unit"], "METERS (Mtr)")
o = s.handle("HSN 6006")
check("hsn override", o["flow"]["spec"]["hsn"], "6006")
check("overrides labelled", "(you said)" in o["flow"]["summary"], True)
o = s.handle("no HSN")
check("explicit no HSN", o["flow"]["spec"]["hsn"], None)
o = s.handle("unit flurbs")
check("unknown unit rejected", "not a Vyapar unit" in o["question"]["text"] and o["flow"]["spec"]["unit"] == "METERS (Mtr)", True)
s = Session(CAT, {"unit": "SET (Set)", "hsn": "6006"})
o = s.handle("create new item called towel set, no tax, price 99")
check("configured defaults", (o["flow"]["spec"]["unit"], o["flow"]["spec"]["hsn"]), ("SET (Set)", "6006"))

# ---- search
s = Session(CAT)
o = s.handle("search party customer")
check("search shows similar", "Customer Two" in " ".join(o["notes"]), True)

# ---- e-way bill flow
s = Session(CAT)
o = s.handle("prepare e-way bill for invoice 2")
check("ewb asks vehicle", "vehicle number" in o["question"]["text"], True)
o = s.handle("vehicle number TS 09 AB 1234, distance 120 km")
check("ewb check action", o["action"], "EWB_CHECK")
check("vehicle parsed", ewaybill.vehicle_from_speech("TS 09 AB 1234"), "TS09AB1234")
check("vehicle valid", bool(ewaybill.VEHICLE.match("TS09AB1234")), True)
check("vehicle invalid", bool(ewaybill.VEHICLE.match("TS9A")), False)
o = Session(CAT).handle("record e-way bill for invoice 2")
check("record action", (o["action"], o.get("invoice")), ("EWB_RECORD", "2"))

# ---- e-way readiness on a synthetic, temporary company fixture (read-only; no local config or real company)
EWB_TMP = tempfile.mkdtemp(prefix="vvoice_ewb_")
try:
    TEST_DB = os.path.join(EWB_TMP, "fixture_eway.vyp.sqlite")
    con = sqlite3.connect(TEST_DB)
    con.executescript("""
        CREATE TABLE kb_firms (firm_id INTEGER PRIMARY KEY, firm_name TEXT, firm_gstin_number TEXT, firm_pincode TEXT);
        CREATE TABLE kb_names (name_id INTEGER PRIMARY KEY, full_name TEXT, name_gstin_number TEXT, pincode TEXT,
                               name_state TEXT);
        CREATE TABLE kb_items (item_id INTEGER PRIMARY KEY, item_name TEXT, item_hsn_sac_code TEXT);
        CREATE TABLE kb_lineitems (lineitem_id INTEGER PRIMARY KEY, lineitem_txn_id INTEGER, item_id INTEGER);
        CREATE TABLE kb_transactions (txn_id INTEGER PRIMARY KEY, txn_type INTEGER, txn_ref_number_char TEXT,
                                      txn_firm_id INTEGER, txn_name_id INTEGER, txn_cash_amount REAL,
                                      txn_balance_amount REAL, txn_eway_bill_number TEXT,
                                      txn_eway_bill_generated_date TEXT, txn_eway_bill_api_generated INTEGER,
                                      txn_date TEXT);
    """)
    con.execute("INSERT INTO kb_firms VALUES (1, 'TEST FIRM A', NULL, NULL)")
    con.execute("INSERT INTO kb_names VALUES (1, 'TEST CUSTOMER ONE', NULL, NULL, 'Karnataka')")
    con.execute("INSERT INTO kb_items VALUES (1, 'TEST ITEM NO HSN', NULL)")
    con.execute("INSERT INTO kb_lineitems VALUES (1, 1, 1)")
    con.execute("INSERT INTO kb_transactions (txn_id, txn_type, txn_ref_number_char, txn_firm_id, txn_name_id, "
                "txn_cash_amount, txn_balance_amount, txn_eway_bill_number, txn_date) "
                "VALUES (1, 1, '2', 1, 1, 100, 0, NULL, '2026-01-01')")
    con.commit()
    con.close()
    r = ewaybill.readiness(TEST_DB, "2", "TS09AB1234", 120)
    check("fixture blocked: no firm GSTIN", any("GSTIN" in b for b in r["blockers"]), True)
    check("missing HSN flagged", any("HSN" in b for b in r["blockers"]), True)
    check("record: none yet", ewaybill.record(TEST_DB, "2")["found"], False)
finally:
    shutil.rmtree(EWB_TMP, ignore_errors=True)

print(f"{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
