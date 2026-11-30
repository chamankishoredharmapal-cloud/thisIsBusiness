# Records created in the TEST company during development (development PC only, not shipped)

Company file: the local TEST company (firms rajulu, ranilu). Checked read-only on 2026-11-27.
**Nothing here was deleted or changed automatically.** Remove these in Vyapar yourself if you don't want them.

| Item id | Item | Tax | HSN | Unit | Rate | How it was created | Keep? |
|---|---|---|---|---|---|---|---|
| 7 | Wool Shawl | IGST@5% | 5407 | PIECES (Pcs) | 450 | Auto-create test (no confirmation step yet), 2026-11-27 16:42 | test data |
| 8 | **Sam** | IGST@5% | 5407 | PIECES (Pcs) | 50 | **Malformed**: created by the old parser from a real Wispr transcript ("50 pieces of sam" + the next sentence taken as its price), 2026-11-27 17:17. This bug is fixed. | **delete recommended** |
| 9 | Silk Stole | IGST@5% | 5407 | PIECES (Pcs) | 250 | Confirmed ("Yes") during the structured-parsing live test, 2026-11-27 | test data |
| 10 | Woollen Cap | IGST@5% | 5407 | PIECES (Pcs) | 150 | Confirmed ("Yes") during the new-row Add-Item fix test, 2026-11-27 | test data |

Earlier, approved test data (2026-11-25/26): parties VT Lakshmi Silks, VT Lakshmi Sarees, VT Kumar Textiles,
VT Zebra Traders; items VT Cotton Towel, VT Dhoti, VT Silk Saree, VT Silk Saree Premium, VT Zebra Cloth.
Sale #3 (VT Kumar Textiles, ₹46,022, 2026-11-26 23:54) was saved in Vyapar by hand, not by the assistant.

No sales transaction was saved by the assistant: transactions stayed at 3 throughout. No party was created on
2026-11-27 (parties stayed at 10). Existing item masters (ids 1–6) were never changed.
