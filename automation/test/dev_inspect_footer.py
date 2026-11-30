"""DEV: read-only dump of the Sale form header firm selector and footer/payment controls."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import uia  # noqa: E402
from vyapar_operator.vyapar_controller import VyaparController  # noqa: E402

c = VyaparController(lambda *a: None).detect()
o = c.observe()
print("sale_open", o.sale_open, "total", o.total)
for n in o.nodes:
    if n.visible and (n.rect[1] > 440 or n.rect[1] < 110) and n.ctype in ("Edit", "Button", "Text", "ComboBox", "CheckBox") \
            and (n.name.strip() or n.aid or n.value):
        print(n.idx, n.ctype, repr(n.aid), repr(n.name[:50]), repr(n.value)[:30] if n.value is not None else "", n.rect,
              "tog=" + str(n.toggle) if n.toggle is not None else "")
b = c.by_name(50000, "Select business firm")
print("firm texts", uia.children_texts(b) if b else None)
