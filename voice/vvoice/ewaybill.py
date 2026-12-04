"""E-way bill: preparation, validation and recording. NEVER generates or submits anything.

Findings for the installed Vyapar 37.1.0 (from its own code and data, 2026-11-25):
  * Generation is integrated: Vyapar calls the e-way bill system through a GSP (TaxPro) with e-way-bill API
    credentials ('Eway bill login pop up', 'GSP credentials', error 108 invalid GSP credential). No external portal.
  * 'firm gstin is mandatory to generate eway bill' - the selling firm needs a GSTIN.
  * Entry point: 'Generate e-Way Bill' (generateEWB, Ctrl+E) in the Sale form's Save-or-share menu - this SAVES the
    invoice first; saved invoices carry txn_eway_bill_number / txn_eway_bill_generated_date / ..._api_generated.
  * The e-way bill form itself was NOT opened (test company has no firm GSTIN and no GSP login), so Vyapar's own
    field list is unverified. Rules below are the NIC e-way bill rules.
NIC rules used: Part-B by road = transport mode + vehicle number (transporter doc optional, vehicle type defaults to
Regular) -> a vehicle number alone is enough for road. Validity (regular cargo): 1 day per 200 km or part, counted
to midnight of the last day. Required above Rs 50,000 consignment value (state rules vary)."""
from __future__ import annotations

import datetime
import math
import re
import sqlite3

VEHICLE = re.compile(r"^(?:[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}|\d{2}BH\d{4}[A-Z]{1,2}|TR[A-Z0-9]{7,13})$")


def vehicle_from_speech(text: str) -> str:
    t = text.upper()
    t = re.sub(r"\b(VEHICLE|NUMBER|NO|IS|THE|TRUCK|LORRY)\b", " ", t)
    return re.sub(r"[^A-Z0-9]", "", t)


def _con(path):
    return sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)


def readiness(company_file: str, invoice_no: str, vehicle: str | None, distance_km: int | None) -> dict:
    """Read-only checklist for one saved sale invoice."""
    con = _con(company_file)
    try:
        cols = [r[1] for r in con.execute("pragma table_info(kb_transactions)")]
        row = con.execute("select txn_id, txn_firm_id, txn_name_id, txn_cash_amount + txn_balance_amount, "
                          "coalesce(txn_eway_bill_number,''), txn_date from kb_transactions "
                          "where txn_type = 1 and txn_ref_number_char = ?", (str(invoice_no),)).fetchall()
        if len(row) != 1:
            return {"ok": False, "blockers": [f"sale invoice {invoice_no} not found (or not unique) in the company file"],
                    "checks": [], "facts": {}}
        tid, fid, nid, value, ewb, date = row[0]
        firm = con.execute("select firm_name, coalesce(firm_gstin_number,''), coalesce(firm_pincode,'') from kb_firms "
                           "where firm_id = ?", (fid,)).fetchone()
        party = con.execute("select full_name, coalesce(name_gstin_number,''), coalesce(pincode,''), "
                            "coalesce(name_state,'') from kb_names where name_id = ?", (nid,)).fetchone()
        lines = con.execute("select i.item_name, coalesce(i.item_hsn_sac_code,'') from kb_lineitems l join kb_items i "
                            "on i.item_id = l.item_id where l.lineitem_txn_id = ?", (tid,)).fetchall()
    finally:
        con.close()
    checks, blockers = [], []

    def chk(ok, text, blocker=True):
        checks.append(("OK" if ok else ("BLOCKER" if blocker else "WARN"), text))
        if not ok and blocker:
            blockers.append(text)

    chk(not ewb, f"no e-way bill yet for invoice {invoice_no}" if not ewb else f"already has e-way bill {ewb}")
    chk(bool(firm and firm[1]), f"seller firm '{firm[0] if firm else '?'}' has a GSTIN (Vyapar: mandatory)")
    chk(bool(firm and firm[2]), "seller pincode present (distance calculation)", blocker=False)
    chk(bool(party and party[2]), f"buyer '{party[0] if party else '?'}' pincode present (distance)", blocker=False)
    chk(bool(party and party[1]) or True, f"buyer GSTIN: {party[1] or 'none - URP (unregistered) e-way bill'}",
        blocker=False)
    for name, hsn in lines:
        chk(bool(hsn), f"item '{name}' has an HSN code (needed on the e-way bill)")
    if vehicle is not None:
        chk(bool(VEHICLE.match(vehicle)), f"vehicle number '{vehicle}' looks like a valid Indian registration")
    else:
        chk(False, "vehicle number not given yet (Part-B: road needs only the vehicle number)", blocker=False)
    if distance_km is not None:
        chk(0 < distance_km <= 4000, f"distance {distance_km} km is plausible")
    chk(value is not None and value >= 50000,
        f"invoice value Rs {value:g} {'>=' if value and value >= 50000 else '<'} Rs 50,000 (e-way bill threshold)",
        blocker=False)
    chk(True, "Vyapar must be logged in to the e-way bill (GSP) service - checked only when you generate", blocker=False)
    return {"ok": not blockers, "blockers": blockers, "checks": checks,
            "facts": {"txn_id": tid, "value": value, "date": date, "firm": firm and firm[0],
                      "party": party and party[0], "vehicle": vehicle, "distance_km": distance_km,
                      "mode": "Road" if vehicle else None}}


def record(company_file: str, invoice_no: str, distance_km: int | None = None) -> dict:
    """After a HUMAN generated the e-way bill in Vyapar: read its number/date from the company file."""
    con = _con(company_file)
    try:
        row = con.execute("select coalesce(txn_eway_bill_number,''), txn_eway_bill_generated_date, "
                          "coalesce(txn_eway_bill_api_generated,0) from kb_transactions where txn_type = 1 and "
                          "txn_ref_number_char = ?", (str(invoice_no),)).fetchall()
    finally:
        con.close()
    if len(row) != 1:
        return {"found": False, "detail": f"invoice {invoice_no} not found"}
    num, gen, api = row[0]
    if not num:
        return {"found": False, "detail": f"invoice {invoice_no} has no e-way bill number in Vyapar yet"}
    out = {"found": True, "invoice": invoice_no, "ewb_number": num, "generated": gen, "via_api": bool(api)}
    if gen and distance_km:
        try:
            g = datetime.datetime.fromisoformat(str(gen).replace("Z", ""))
            days = max(1, math.ceil(distance_km / 200))
            out["valid_until_estimate"] = (g.date() + datetime.timedelta(days=days)).isoformat() + " 23:59"
            out["validity_note"] = (f"estimate by NIC rule (1 day per 200 km, {distance_km} km); "
                                    "the official validity is on the e-way bill itself")
        except ValueError:
            pass
    return out
