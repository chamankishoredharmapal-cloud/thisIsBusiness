"""Independent invoice arithmetic (Decimal, never float). Pure functions, no Vyapar access.

Rules:
  line base   = qty x rate                                   (verified live: 2 x 100 = 200)
  discount    = discount amount if shown, else discount% of base
  tax         = (base - discount) x tax%   (price "Without Tax", the form default)
  line amount = base - discount + tax
  total       = sum(line amounts), rounded to the nearest 1 when the Round Off box is ON
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

TOL = Decimal("0.01")


def to_dec(x) -> Decimal | None:
    if x is None:
        return None
    if isinstance(x, Decimal):
        return x
    if isinstance(x, (int, float)):
        return Decimal(str(x))
    t = re.sub(r"[^\d.\-]", "", str(x))
    if t in ("", "-", ".", "-."):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def fmt(x) -> str:
    """Number as typed into Vyapar: 20 -> '20', 2.50 -> '2.5'."""
    d = to_dec(x)
    if d is None:
        raise ValueError(f"not a number: {x!r}")
    s = format(d.normalize(), "f")
    return s


def tax_percent(text: str | None) -> Decimal | None:
    """'NONE'/'Select'/'' -> 0 ; 'GST@5%' / 'IGST@18%' -> 5 / 18 ; anything else -> None (not understood)."""
    if text is None or not text.strip() or text.strip().upper() in ("NONE", "SELECT", "EXEMPTED", "0", "0%"):
        return Decimal(0)
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    return Decimal(m.group(1)) if m else None


def money(d: Decimal) -> Decimal:
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def line_amount(qty, rate, tax_pct=0, discount_amt=None, discount_pct=None) -> dict:
    q, r, t = to_dec(qty), to_dec(rate), to_dec(tax_pct) or Decimal(0)
    if q is None or r is None:
        raise ValueError("quantity and rate are required")
    base = q * r
    da, dp = to_dec(discount_amt), to_dec(discount_pct)
    disc = da if da is not None else (base * dp / 100 if dp is not None else Decimal(0))
    taxable = base - disc
    tax = taxable * t / 100
    return {"base": money(base), "discount": money(disc), "tax": money(tax), "amount": money(taxable + tax)}


def invoice_total(line_amounts, round_off: bool) -> dict:
    s = money(sum((to_dec(a) for a in line_amounts), Decimal(0)))
    total = s.quantize(Decimal(1), rounding=ROUND_HALF_UP) if round_off else s
    return {"sum": s, "round_off": money(total - s), "total": money(total)}


def equal(a, b) -> bool:
    a, b = to_dec(a), to_dec(b)
    return a is not None and b is not None and abs(a - b) < TOL
