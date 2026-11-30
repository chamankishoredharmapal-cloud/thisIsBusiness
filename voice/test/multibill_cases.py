"""Shared multi-bill conversation matrix: each case = list of spoken turns + the exact expected invoice (or an
expected question kind). Used by test_multibill.py (text) and test_multibill_audio.py (TTS -> Whisper)."""
from vvoice.catalog import Catalog

CAT = Catalog("fake", firms=["rajulu", "ranilu"],
              parties=["ramraju", "Lakshmi Silks", "Lakshmi Sarees", "Kumar Textiles"],
              items=[{"name": "Sample Item", "price": 100, "tax_id": None},
                     {"name": "Silk Saree", "price": 1500, "tax_id": 16},
                     {"name": "Silk Saree Premium", "price": 3000, "tax_id": 16},
                     {"name": "Cotton Towel", "price": 120, "tax_id": None},
                     {"name": "Dhoti", "price": 350, "tax_id": None},
                     {"name": "DOD sarees", "price": 1500, "tax_id": None}])


def inv(company, customer, items, payment="__none__"):
    d = {"company": company, "customer": customer,
         "items": [{"name": n, "quantity": q, "rate": r} for n, q, r in items]}
    if payment != "__none__":
        d["payment"] = payment
    return d


# (name, turns, expected)  expected = invoice dict, or ("ASK", substring of the question), or ("RUN", invoice)
CASES = [
    ("1 item", ["Create a sale for ramraju in rajulu. Two sample items at one hundred each.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 2, 100)]))),
    ("5 items one sentence",
     ["Sale for Kumar Textiles in rajulu: two sample items at 100, three cotton towels at 120, one dhoti at 350, "
      "four silk sarees at fifteen hundred and two DOD sarees at 1500 each.", "confirm"],
     ("RUN", inv("rajulu", "Kumar Textiles", [("Sample Item", 2, 100), ("Cotton Towel", 3, 120), ("Dhoti", 1, 350),
                                              ("Silk Saree", 4, 1500), ("DOD sarees", 2, 1500)]))),
    ("customer after items",
     ["Two sample items at 100 each and one dhoti at 350, for ramraju, in rajulu.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 2, 100), ("Dhoti", 1, 350)]))),
    ("item before quantity",
     ["Sale for ramraju in rajulu. Cotton towel 6 at 120 each. Dhoti 2 at 350 each.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Cotton Towel", 6, 120), ("Dhoti", 2, 350)]))),
    ("large numbers",
     ["Sale for Lakshmi Silks in rajulu. Ten silk saree premium at three thousand two hundred and fifty each, "
      "and one dhoti at one lakh twenty five thousand.", "confirm"],
     ("RUN", inv("rajulu", "Lakshmi Silks", [("Silk Saree Premium", 10, 3250), ("Dhoti", 1, 125000)]))),
    ("change quantity (single item)",
     ["Sale for ramraju in rajulu, twenty sample items at 100.", "Change quantity to 25.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 25, 100)]))),
    ("change quantity ambiguous -> ask",
     ["Sale for ramraju in rajulu, twenty sample items at 100 and two dhotis at 350.", "Change quantity to 25."],
     ("ASK", "Which item")),
    ("change quantity ambiguous -> answered",
     ["Sale for ramraju in rajulu, twenty sample items at 100 and two dhotis at 350.", "Change quantity to 25.",
      "The first one.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 25, 100), ("Dhoti", 2, 350)]))),
    ("make that 1500 not 1200",
     ["Sale for Lakshmi Silks in rajulu, two silk sarees at 1200 each.", "Make that 1,500, not 1,200.", "confirm"],
     ("RUN", inv("rajulu", "Lakshmi Silks", [("Silk Saree", 2, 1500)]))),
    ("remove an item",
     ["Sale for ramraju in rajulu, two sample items at 100 and one dhoti at 350.", "Remove the dhoti.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 2, 100)]))),
    ("remove unmatched name blocks", ["Sale for ramraju in rajulu, two sample items at 100 and one dhoti at 350.",
                                      "Remove the gizmo.", "confirm"], ("ASK", "remove")),
    ("add item after preview",
     ["Sale for ramraju in rajulu, two sample items at 100.", "Also add three cotton towels at 120.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 2, 100), ("Cotton Towel", 3, 120)]))),
    ("partial payment",
     ["Sale for ramraju in rajulu, five sample items at 100. Received 200 in cash.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 5, 100)], {"received": 200.0, "type": "Cash"}))),
    ("full payment",
     ["Sale for ramraju in rajulu, five sample items at 100. Fully paid in cash.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 5, 100)], {"received": "full", "type": "Cash"}))),
    ("no payment",
     ["Sale for ramraju in rajulu, five sample items at 100. No payment received.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 5, 100)], {"received": 0, "type": None}))),
    ("customer corrected",
     ["Sale for Kumar Textiles in rajulu, two sample items at 100.", "Sorry, the customer is ramraju.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 2, 100)]))),
    ("customer not X but Y",
     ["Sale for ramraju in rajulu, two sample items at 100.", "Not ramraju, Kumar Textiles.", "confirm"],
     ("RUN", inv("rajulu", "Kumar Textiles", [("Sample Item", 2, 100)]))),
    ("self-correction pause",
     ["Sale for ramraju in rajulu, two... no, three sample items at 100.", "confirm"],
     ("RUN", inv("rajulu", "ramraju", [("Sample Item", 3, 100)]))),
    ("similar customer -> ask", ["Sale for Lakshmi in rajulu, two sample items at 100."], ("ASK", "Lakshmi")),
    ("similar item -> ask", ["Sale for ramraju in rajulu, two silk at 1500."], ("ASK", "Silk Saree")),
    ("wrong firm spoken (not in company)", ["Sale for ramraju in Sai Anjana Sarees, two sample items at 100."],
     ("ASK", "company")),
    ("unclear customer", ["Sale for xyzzy in rajulu, two sample items at 100."], ("ASK", "could not find customer")),
    ("unclear item", ["Sale for ramraju in rajulu, two gizmos at 100."], ("ASK", "gizmo")),
    ("missing rate -> ask", ["Sale for ramraju in rajulu, two sample items."], ("ASK", "rate")),
]
