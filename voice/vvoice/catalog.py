"""Existing-record catalog, read READ-ONLY from the Vyapar company file (SQLite, opened with mode=ro).
Used for (1) speech-recognition vocabulary hints and (2) checking names BEFORE touching Vyapar.
The Vyapar UI remains the final authority: the engine re-checks every name with an exact match in Vyapar."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field


@dataclass
class Catalog:
    path: str
    firms: list = field(default_factory=list)      # [name]
    parties: list = field(default_factory=list)    # [name]   (customers/suppliers, active)
    items: list = field(default_factory=list)      # [{'name','price','tax_id'}]
    aliases: dict = field(default_factory=dict)    # {'customer'|'item'|'firm': {key_norm(alias): canonical}}
    item_info: dict = field(default_factory=dict)  # canonical item -> {'unit','hsn','tax',...} (Business Index)

    @property
    def item_names(self):
        return [i["name"] for i in self.items]

    def resolve_alias(self, kind: str, spoken: str):
        """Canonical name for a spoken alias from the Business Index (exact alias only - never fuzzy)."""
        from .validate import key_norm
        if not spoken:
            return None
        canon = (self.aliases.get(kind) or {}).get(key_norm(spoken))
        pool = {"customer": self.parties, "item": self.item_names, "firm": self.firms}.get(kind, [])
        return canon if canon in pool else None


def from_index(ix: dict, path: str = "business-index") -> Catalog:
    """Catalog from the local Business Index (data\\business-index.json)."""
    from .validate import key_norm
    al = {"firm": {}, "customer": {}, "item": {}}
    for kind, key in (("firms", "firm"), ("customers", "customer"), ("items", "item")):
        for r in ix.get(kind, []):
            for a in r.get("aliases", []):
                al[key][key_norm(a)] = r["name"]
    return Catalog(path, [f["name"] for f in ix.get("firms", [])], [c["name"] for c in ix.get("customers", [])],
                   [{"name": i["name"], "price": i.get("rate"), "tax_id": None} for i in ix.get("items", [])],
                   aliases=al, item_info={i["name"]: i for i in ix.get("items", [])})


def load_for_app(company_file: str) -> Catalog:
    """Startup / after a new item: refresh the Business Index from the company file (read-only) and use it.
    If the company file cannot be read right now, the last saved index is used; if there is none, the file."""
    from . import business_index as bi
    try:
        ix, _problems = bi.refresh(company_file)
        if ix:
            return from_index(ix, company_file)
    except Exception:
        pass
    ix = bi.load()
    return from_index(ix, company_file) if ix else load(company_file)


def load(path: str) -> Catalog:
    uri = "file:" + path.replace("\\", "/") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=2)
    try:
        firms = [r[0] for r in con.execute("select firm_name from kb_firms order by firm_id") if r[0]]
        # name_type 1 = party (customer/supplier); 2 = expense category (seen in the test company file)
        parties = [r[0] for r in con.execute(
            "select full_name from kb_names where name_type = 1 and coalesce(name_is_active, 1) = 1") if r[0]]
        items = [{"name": r[0], "price": r[1], "tax_id": r[2]} for r in con.execute(
            "select item_name, item_sale_unit_price, item_tax_id from kb_items "
            "where coalesce(item_is_active, 1) = 1") if r[0]]
    finally:
        con.close()
    return Catalog(path, firms, parties, items)
