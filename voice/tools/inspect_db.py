"""Read-only look at the Vyapar company file's party / item / firm tables (schema + names only)."""
import sqlite3
import sys

p = sys.argv[1]
c = sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True)
t = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
print(len(t), "tables")
print([x for x in t if any(k in x.lower() for k in ("name", "item", "firm", "party", "company"))])
for tb in ("kb_names", "kb_items", "kb_firms"):
    if tb in t:
        cols = [r[1] for r in c.execute(f"pragma table_info({tb})")]
        print(tb, cols)
print("firms:", list(c.execute("select firm_id, firm_name from kb_firms")))
print("parties:", list(c.execute("select name_id, full_name, name_type, name_is_active from kb_names")))
print("items:", list(c.execute("select item_id, item_name, item_sale_unit_price, item_tax_id, item_type, item_is_active from kb_items")))
