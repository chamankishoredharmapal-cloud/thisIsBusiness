# Vyapar Voice Commands: reference

This is the single reference for what you can say, how it is understood, and what the system does.

**How it was written (accuracy).** Every behaviour below was checked against the current code (2026-11-27). The
sentences were run through the real interpreter and agent (`vvoice/agent_nlu.py`, `vvoice/items.py`,
`vvoice/agent.py`) on a **simulated** Vyapar. The replies and JSON shown are the actual outputs. Where the code
differs from older documentation, the code is described and the difference is listed in
[Discrepancies](#discrepancies-found-while-writing-this-file).

**All names in examples are synthetic.** The examples use a synthetic Business Index, with no real company data:

| Kind | Synthetic names used in this file |
|---|---|
| Firms | `Main Branch` (open in Vyapar), `City Branch` |
| Customers | `Ram Raju` (alias `ramu`), `Kumar Textiles`, `Kumar Sarees`, `Sita Traders` |
| Items | `DOD Sarees`, `Cotton Towel`, `Silk Saree`, `Silk Saree Premium`, `Dhoti` |
| Not in the index | `Mahesh` (customer), `Woollen Cap` (item) |

**Status labels**

| Label | Meaning |
|---|---|
| **IMPLEMENTED** | Works in the current code and is covered by tests. |
| **PARTIALLY SUPPORTED** | Works only in some phrasings or situations. The limits are stated. |
| **NOT SUPPORTED** | Not understood or not executed. What happens instead is stated. |
| **PLANNED** | Not in the code. Listed as a possible improvement only. |

---

## Quick reference

| # | Category | Say (canonical) | Status |
|---|---|---|---|
| 1 | Start a sale | `New sale` · `Make a sale for Ram Raju` | IMPLEMENTED |
| 1 | Sale + items in one sentence | `Create a sale for Ram Raju, 20 DOD sarees at 500 rupees each` | IMPLEMENTED |
| 1 | Next / other bill | `Next bill` · `Go back to the previous bill` · `What bills are open?` | IMPLEMENTED |
| 2 | Add an item | `Add 2 dhoti at 350` | IMPLEMENTED |
| 2 | Add step by step | `Add item dhoti` → *How many pieces?* → `2` → *What is the rate per piece?* → `350` | IMPLEMENTED |
| 2 | Add more of an item | `Add 3 more dhoti` · `Add 1 more` | IMPLEMENTED |
| 3 | Several items | `20 DOD sarees at 500, 3 cotton towel at 120 and 1 dhoti at 350` | IMPLEMENTED |
| 4 | Customer | `Customer Ram Raju` | IMPLEMENTED |
| 4 | New customer | `Make a sale for Mahesh` → `Create it` → `No GST` → `Approve` | IMPLEMENTED |
| 5 | New item | `Add 3 woollen cap at 150` → *Create it as a new item…? Yes or no* → `Yes` | IMPLEMENTED |
| 6 | Firm | `From the firm Main Branch, add a sale for …` | PARTIALLY SUPPORTED (checks only; no switching) |
| 7 | Corrections | `Change quantity to 4` · `Change the rate of dhoti to 380` · `Make it 5` · `Remove the cotton towel` · `Put it back` | IMPLEMENTED |
| 8 | Review / total | `Review bill` · `Check the bill` · `Read total` · `Items complete` | IMPLEMENTED |
| 8 | Payment received | `Received 500 in cash` · `Paid in full` · `No payment` | IMPLEMENTED |
| 9 | Cancel | `Cancel this bill` → `Yes` / `No` | IMPLEMENTED |
| 9 | Save / print / share | `Save the bill` · `Print` | Refused by design (the assistant never saves or prints) |
| 10 | Refresh Business Index | (no voice command) `RefreshBusinessIndex.cmd`; automatic on every start | IMPLEMENTED (not by voice) |
| 11 | Help / lists | `Help` · `What can I say?` · `Show customers` · `Show items` | IMPLEMENTED |
| 11 | Pause / resume | `Wait` · `Continue` | IMPLEMENTED |
| 12 | Discounts, e-way bills, searching by voice | – | NOT SUPPORTED |

---

## How the system works (safety model)

```
You speak -> Wispr Flow (speech-to-text only) -> text in the command box
  -> interpreter (rules, no AI model) + Business Index lookup -> strict command JSON
  -> safety validator (blocks broken / ambiguous commands, asks instead)
  -> existing deterministic Vyapar engine (the ONLY component that types into Vyapar) -> Vyapar UI
```

### Non-negotiable safety rules
1. **The interpreter interprets; the deterministic engine executes.** Nothing else types into Vyapar.
2. **No bill is ever saved automatically.** "Save" is refused with an explanation. You press Save in Vyapar.
3. **No silent customer or item substitution.** A name is replaced only by an **exact** or **alias** match from
   the Business Index. Similar names are asked about.
4. **No malformed item is ever created.** Names containing numbers, price words or unit words, names with no
   quantity or rate, and customer and item merged together are all blocked and asked again.
5. **A new item needs an explicit "yes"** after the assistant reads back its name, rate and defaults.
6. **Default new-item values:** tax **IGST 5%**, unit **Pieces (Pcs)**, HSN **5407**, selling price = the rate
   you said (without tax).
7. **Ambiguous commands are clarified, never guessed.** This covers two quantities, two rates, a number with no
   clear role, a similar name, or a missing name.
8. **Review and cancel always stay available.** Cancelling needs a plain **yes**.
9. **The `.vyp` company file is never modified directly.** It is only read (read-only) for the Business Index
   and for safety counts. All changes go through the Vyapar screens.
10. **Firm guard:** the engine only works when Vyapar shows one of the configured company's firms.

### The strict command JSON
Every utterance is logged (in `voice/logs/pipeline-YYYYMMDD.jsonl`) with this structure. This is real output for
*"Create a sale for Ram Raju, 20 DOD sarees at 500 rupees each."*:

```json
{
  "operation": "NEW_SALE",
  "firm": null,
  "customer": "Ram Raju",
  "items": [
    {"name": "DOD Sarees", "spoken": "dod sarees", "match": "alias", "new_item": false,
     "quantity": 20, "rate": 500, "unit": "Pcs", "problem": null}
  ],
  "needs_clarification": false,
  "clarification_reason": null,
  "blocked": false
}
```

| Field | Meaning |
|---|---|
| `operation` | `NEW_SALE` (a new bill was asked for), `ADD_ITEMS`, or the first intent type (`SET`, `REVIEW`, …) |
| `firm` | The firm said, resolved from the index. If none was said, the bill's current firm. It is `null` before a bill is open. |
| `customer` | Canonical customer name, or `null` if none was said or it is not an exact/alias match |
| `items[].name` | Canonical item name (exact/alias), otherwise the name as spoken |
| `items[].match` | `exact` · `alias` · `similar: A / B` (will be asked) · `not found` (new-item question) · `missing` |
| `items[].unit` | From the index; `Pcs` for a new item |
| `items[].problem` | Why the item cannot be executed (for example `two quantities: 20 and 30`) |
| `needs_clarification` | `true` if the assistant must ask something (missing rate, similar name, …) |
| `blocked` | `true` = **nothing in this sentence is executed**; it asks you to repeat |

---

## How to speak naturally

- **Any order works:** the item, quantity and rate can come in any order, with commas or not:
  - *"Create a sale for Ram Raju, 20 DOD sarees at 500 rupees each."*
  - *"Add 20 pieces of DOD sarees, rate 500."*
  - *"DOD sarees, quantity 20, price 500 per piece, customer Ram Raju."*
  - *"DOD sarees 500 rupees, quantity 20."*
  - *"Bill for Ram Raju: DOD sarees, 20 pieces, 500 rupees per piece."*
  - *"Give Ram Raju 20 DOD sarees at 500 each."*

  All of these give **Customer Ram Raju · DOD Sarees · quantity 20 · rate ₹500 · unit Pcs** (verified).
- **Words that mark a quantity:** "pieces", "pcs", "nos", "quantity", "qty", or a number directly before the name
  ("20 DOD sarees").
- **Words that mark a rate:** "at", "@", "rate", "price", "₹" / "rs", "rupees", "each", "per piece", "a piece",
  "apiece", "costing".
- **Spoken numbers work:** "twenty", "three fifty" (= 350 next to a price word), "one twenty" (= 120),
  "two dozen" (= 24), "₹1,500".
- **Several items:** separate them with commas, "and", semicolons, or one per line (Wispr bullet lists work).
- **Short answers are fine** when it asks: "2", "350", "rate 350", "yes", "no", "the first one", "Kumar Textiles".
- **The sentence shape that does NOT work:** a verb between the customer and the items, such as *"Ram Raju needs
  20 DOD sarees, each costing 500"*. "needs" is taken as a word with no number, so the whole sentence is **blocked**
  and asked again (verified). Say *"Sale for Ram Raju, 20 DOD sarees, each costing 500."* instead.
- **"okay" or "yes" with nothing open does nothing.** To finish, say *"Items complete"* or *"That's all"*.

---

## 1. Sales and new bills

### 1.1 New sale (empty) — IMPLEMENTED
- **Intent:** `NEW_BILL` → operation `NEW_SALE`
- **Keywords:** create / make / start / new / open / prepare / raise / generate + sale / bill / invoice; "add a sale
  for …"; "sale for …"; "I want to make one sale"
- **Required:** none · **Optional:** customer, firm, items
- **Examples:** *"New sale."* · *"Start a sale."* · *"I want to make one sale."*
- **Assistant says:** *"Ready."*
- **If a bill is already open:** "New sale" / "Next bill" keep it in its own Vyapar tab and open a new tab (see 1.3).

### 1.2 Sale with customer and items in one sentence — IMPLEMENTED
- **Patterns:** `<sale words> for <customer>[,:] <items…>` · `Give <customer> <items…>` ·
  `<items…>, customer <customer>` · `<customer>, <item>, <numbers…>` (only when the item name follows the comma)
- **Required:** at least one item with a name. Each item needs a quantity and a rate (missing ones are asked).
- **Optional:** firm ("from the firm …"), payment, a spoken tax rate ("GST 12%")
- **Examples (verified, all the same result):**
  1. *"Create a sale for Ram Raju, 20 DOD sarees at 500 rupees each."*
  2. *"DOD sarees, quantity 20, price 500 per piece, customer Ram Raju."*
  3. *"Give Ram Raju 20 DOD sarees at 500 each."*
  4. *"Sale for ramu, 20 DOD sarees at 500."* (`ramu` is an alias of Ram Raju)
- **JSON:** see [The strict command JSON](#the-strict-command-json)
- **Assistant says:** *"Done."* The bill is filled in Vyapar and shown in the window.
- **Missing information:** a missing rate gets *"What is the rate per piece?"*; a missing quantity gets *"How many
  pieces?"*.
- **Ambiguous:** a similar customer gets *"Which one? One: Kumar Sarees. Two: Kumar Textiles."*; customer and item
  words merged get *"I heard 'Mahesh Sarees' as the customer, and an item with no name. Nothing was added…"*.

### 1.3 Next bill, other open bills — IMPLEMENTED
- **Intents:** `NEXT_BILL`, `GO_BACK`, `STATUS`
- **Examples:** *"Next bill."* · *"Skip this bill."* · *"What bills are open?"* · *"Go back to the previous bill."* ·
  *"Go back to Ram Raju bill."*
- **Assistant says:** *"Ready."* · *"Ram Raju: open. This one: open."* · *"Ram Raju."*
- **Behaviour:** each bill stays in its own Vyapar Sale tab. Nothing is closed or discarded.

---

## 2. Adding items to an existing bill

### 2.1 Add with quantity and rate — IMPLEMENTED
- **Intent:** `ADD`
- **Keywords:** add / put / give / include / enter, or simply the item phrase
- **Examples:** *"Add 2 dhoti at 350."* · *"Put 3 cotton towel, 120 each."* · *"500 pieces of DOD sarees, 200 each."*
- **JSON item:** `{"name": "Dhoti", "match": "exact", "quantity": 2, "rate": 350, "unit": "Pcs"}`
- **Assistant says:** *"Done."*
- **Same item already on the bill:** *"Dhoti is already on the bill. Add again or update?"*

### 2.2 Add step by step — IMPLEMENTED
- *"Add item silk saree."* → *"How many pieces?"* → *"2"* → *"What is the rate per piece?"* → *"1500"* → *"Done."*
- *"Add another item."* → *"Which item?"* → *"Dhoti."* → *"How many pieces?"* → …
- *"Add a dhoti."* means quantity 1, then *"What is the rate per piece?"*
- Answers can name their field: *"rate 350"*, *"quantity 2"*, *"2 pieces"*, *"350 each"*.

### 2.3 Add more of an item already on the bill — IMPLEMENTED
- **Intent:** `ADD_MORE`
- **Examples:** *"Add 1 more dhoti."* → *"Dhoti now 3."* · *"Add 3 more."* (the item you just added or changed)
- **Ambiguous:** if it isn't clear which item you mean, it asks *"Which one? …"*.

---

## 3. Multiple items in one bill — IMPLEMENTED

- **Examples (verified):**
  - *"Make a sale for Ram Raju: 20 DOD sarees at 500, 3 cotton towel at 120 and 1 dhoti at 350."*
  - *"Sale for Ram Raju: dhoti, 2 pieces, 350 each; cotton towel, 3 pieces, 120 each."*
  - A Wispr bullet list: *"- 2 dhoti at 350 / - 3 cotton towel at 120"*.
- **JSON:** one entry per item, in the order spoken, each with its own quantity and rate.
- **Missing information:** *"2 dhoti and 3 cotton towel."* has quantities but no rates, so it asks the rate per item
  in turn.
- **A new item in the middle:** the items before it are added, it asks yes/no for the new item, and after your
  answer the remaining items continue.
- **One broken item:** if any item in the sentence is broken (two quantities, no name, …), **nothing** from that
  sentence is added. It asks you to say that item again.

---

## 4. Customer selection and creation

### 4.1 Select a customer — IMPLEMENTED
- **Intent:** `CUSTOMER`
- **Patterns:** *"Customer Ram Raju."* · *"Sale for Ram Raju"* · *"Bill for Ram Raju"* · *"Give Ram Raju …"* ·
  *"…, customer Ram Raju"* · *"Ram Raju, DOD sarees, …"*
- **Matching (Business Index):**
  - exact match;
  - normalised match ("ram raju" = "Ramraju" = "RAM RAJU");
  - alias from `data/aliases.json` (`ramu` → Ram Raju);
  - configured prefix (if `ignore_name_prefixes` is set).
- **Changing the customer:** *"Customer Sita Traders."* changes it on the open bill.
- **Assistant says:** *"Got it."*

### 4.2 Unknown or similar customer — IMPLEMENTED
- **Unknown:** *"Make a sale for Mahesh."* → *"Mahesh not found. Create or choose?"*
- **Similar:** *"Make a sale for Kumar."* → *"Which one? One: Kumar Sarees. Two: Kumar Textiles."* Answer with
  *"Kumar Textiles"*, *"the second one"* or *"two"*.
- **JSON:** `"customer": null`, `"needs_clarification": true`,
  `"clarification_reason": "customer 'kumar': similar: Kumar Sarees / Kumar Textiles"`

### 4.3 Create a customer — IMPLEMENTED (only with approval)
*"Make a sale for Mahesh."* → *"Mahesh not found. Create or choose?"* → *"Create it."* → *"GSTIN, or no GST?"* →
*"No GST."* (or the GSTIN) → *"New party Mahesh, no GST. Say approve."* → *"Approve."* → *"Created."*
- The GSTIN is checked offline (format, state code, check character) before the form is filled.
- Customers are **never** created without the final *"Approve"*. *"Cancel"* at any step creates nothing.

---

## 5. Item selection and creation

### 5.1 Select an existing item — IMPLEMENTED
- **Matching (Business Index):** exact, normalised (plural/spacing: "DOD saree" = "DOD Sarees"), alias, or
  configured prefix.
- **Never substituted:** *"Devoti sarees"* stays *"devoti sarees"*. It is **not** turned into "DOD Sarees", and
  because it is similar, it is asked.

### 5.2 Similar or misspelled item — IMPLEMENTED
- *"Add 2 saree at 1500."* → *"Which one? One: DOD Sarees. Two: Silk Saree. Three: Silk Saree Premium."* →
  *"The first one."*
- *"Add 2 cotton towl at 120."* → *"Cotton Towl not found. Cotton Towel? Or create, or skip."*
- **JSON:** `"match": "similar: DOD Sarees / Silk Saree / Silk Saree Premium"`, `"needs_clarification": true`

### 5.3 Create a new item — IMPLEMENTED (only after "yes")
- *"Add 3 woollen cap at 150."* → *"Woollen Cap is not in Vyapar. Create it as a new item: rate 150, IGST 5%,
  Pieces, HSN 5407? Yes or no."*
  - *"Yes."* → *"Created new item Woollen Cap: IGST 5%, Pcs, HSN 5407."* → *"Done."* (row added)
  - *"No."* → *"Not created. Woollen Cap: choose another item, or skip."*
  - *"Call it wool cap."* → the question is asked again with the new name.
- **No rate said:** *"Add 3 woollen cap."* → *"Woollen Cap is a new item. What is the rate per piece?"* → *"150"* →
  the yes/no question. Only a plain rate counts as the answer ("150", "rate 150", "150 rupees each"). A whole new
  sentence is never taken as the price.
- **JSON:** `{"name": "woollen cap", "match": "not found", "new_item": true, "quantity": 3, "rate": 150, "unit": "Pcs"}`
- **Before the form is saved**, Vyapar's Add Item form is read back: name, tax, unit and HSN must match exactly,
  or the item is not created.
- **Never created:**
  - unclear names (*"try again"*, *"um"*, *"the thing"*);
  - names containing numbers or price/unit words;
  - names with no quantity or rate;
  - an item merged with a customer.
- Existing item masters are never changed.
- **Switch:** `voice/config.json` → `"auto_create_items": false` replaces the question with *"… not found. Create,
  choose or skip?"*.

---

## 6. Firm selection and switching — PARTIALLY SUPPORTED

- **Implemented:** naming a firm checks it.
  *"From the firm Main Branch, add a sale for Ram Raju, 2 dhoti at 350."* → *"Done."* (`"firm": "Main Branch"`).
  Firm aliases and spacing variants work ("mainbranch" = "Main Branch").
- **Not implemented: switching firms.** *"From the firm City Branch, …"* while Vyapar shows Main Branch →
  *"Vyapar firm is Main Branch. Switch it in Vyapar first."* Nothing is added. Switch the firm in Vyapar yourself.
- **Unknown firm:** *"From the firm Big Bazaar, …"* → *"Firm Big Bazaar not found. Which firm?"*
- **Firm guard:** only the firms of the configured company are accepted at all.

---

## 7. Quantity and rate corrections — IMPLEMENTED

| Say | Effect (verified) |
|---|---|
| *"Change quantity of dhoti to 4."* | Dhoti quantity → 4 |
| *"Change the rate of cotton towel to 130."* | Cotton Towel rate → 130 |
| *"Change the second item to 5."* | 2nd row quantity → 5 |
| *"Change quantity from 5 to 6."* | the row whose quantity is 5 → 6 |
| *"Make it 5."* · *"Actually make that 3."* | quantity of the item just added or changed |
| *"No, rate is 400."* · *"Change rate to 380."* | rate of the item just added or changed |
| *"Dhoti at 360."* (dhoti already on the bill) | Dhoti rate → 360. If dhoti is not on the bill, it is added and the quantity is asked. |
| *"Remove the cotton towel."* · *"Remove the second item."* | row removed |
| *"Put it back."* · *"Undo."* | removed row restored |
| *"GST 12%"* / *"no tax"* inside an item sentence | that row's tax rate |

- **Ambiguous:** *"Change rate to 200."* with two rows and no recent item → *"Which one? One: Dhoti. Two: Cotton
  Towel."*
- **Missing value:** *"Change the rate of dhoti."* → it asks for the value.

---

## 8. Bill review and total calculation — IMPLEMENTED

| Say | Assistant says (verified) |
|---|---|
| *"Review bill."* · *"Check the bill."* | *"Ram Raju. 1 item: 2 Dhoti at 350. Total 735."* |
| *"Read total."* · *"What is the total?"* | *"Total 735."* |
| *"Items complete."* · *"That's all."* · *"Done."* | *"Ready. Total 735."* (the bill is verified against the Vyapar screen; still **not saved**) |
| *"Received 500 in cash."* · *"Received 500 by UPI."* · *"Paid in full."* · *"No payment."* | the payment is entered on the bill |

- Totals are read back **from the Vyapar screen** and compared with the expected calculation. New rows get IGST 5%
  unless another rate is said.

---

## 9. Cancel and discard — IMPLEMENTED

- *"Cancel this bill."* · *"Cancel."* · *"Delete the bill."* → *"Cancel the Ram Raju bill? Yes or no."*
  - *"Yes."* → *"Bill cancelled."* (the unsaved draft is discarded in Vyapar)
  - *"No."* → *"Okay. Kept."*
  - Anything mixed (*"Yes, add one more towel."*) → *"Cancel the Ram Raju bill? Say just yes or no."*. Two unclear
    answers count as **no**.
- **Saved invoices are never deleted or edited.** *"Delete the last invoice."* only offers to cancel the
  **unsaved** bill on screen.
- **Save / print / share are refused:** *"Save the bill."* → *"I never save bills. Say items complete, check the
  bill, then press Save in Vyapar yourself."*; *"Print the bill."* / *"Share it on WhatsApp."* → *"I can't print or
  share bills. Do that in Vyapar yourself."*

---

## 10. Business Index refresh — IMPLEMENTED (not a voice command)

- The index (`data/firms.json`, `customers.json`, `items.json`, `business-index.json`) is built **read-only** from the
  company file by `Setup.cmd`, every time `StartVoice.cmd` starts, and after the assistant creates an item or
  customer.
- **Manual refresh:** run `RefreshBusinessIndex.cmd` (for customers or items added in Vyapar while the window was
  open).
- **By voice:** NOT SUPPORTED. *"Refresh the index"* gets *"I didn't understand…"*.

### Business vocabulary: how names are looked up
| Step | Rule | Example (synthetic) |
|---|---|---|
| 1. Alias | `data/aliases.json` (yours, kept across refreshes) plus automatic spacing/prefix variants | `ramu` → Ram Raju |
| 2. Exact | same name ignoring case | `dhoti` → Dhoti |
| 3. Normalised | spacing, punctuation, plural `s` | `ram raju` → Ramraju · `DOD saree` → DOD Sarees |
| 4. Similar | spelling distance or shared words → **asked**, never applied | `kumar` → Kumar Sarees / Kumar Textiles? |
| 5. Unknown | customer: *"not found. Create or choose?"* · item: the new-item yes/no question | `Mahesh`, `Woollen Cap` |

- An alias that could mean two names is removed when the index is built, so that name gets asked.
- Customer and item are separated using the real customer names: *"Ram Raju Devoti sarees, 500 per piece, 20
  pieces"* → customer Ram Raju, item "devoti sarees".

---

## 11. Help and general questions — IMPLEMENTED

| Say | Assistant does |
|---|---|
| *"Help."* · *"What can I say?"* · *"Commands."* | Speaks a short summary and opens the full command list on screen |
| *"Show customers."* · *"Customer list."* | *"4 customers: …"* and the list on screen |
| *"Show items."* · *"What items do we have?"* | *"5 items: …"* and the list on screen |
| *"Wait."* · *"Hold on."* | *"Bill paused."* |
| *"Continue."* · *"Resume."* | *"Go ahead."* (repeats any open question) |
| *"Hello."* / anything not understood | *"I didn't understand. Say new sale to start a bill."* (or a similar guidance line) |
| *"Okay."* / *"Yes."* with nothing open | Nothing happens (*"Say new sale to start a bill."* / *"Nothing to confirm…"*) |

---

## 12. Unsupported or ambiguous commands

### Number interpretation rules (never silent guessing)
| Spoken | Result |
|---|---|
| *"500 pieces"* | quantity 500 |
| *"₹500 each"*, *"500 rupees"*, *"at 500"*, *"rate 500"* | rate 500 |
| *"500 pieces of DOD sarees, 200 each"* | quantity 500, rate 200 (verified; never swapped) |
| *"20 DOD sarees at 500"* | quantity 20, rate 500 |
| *"2 dhoti at 350, 3 cotton towel at 120"* | separate quantity and rate per item |
| *"Dhoti 2 350"* | **blocked**: *"Dhoti: is 350 the rate or the quantity? Nothing was added…"* |
| *"DOD sarees, 20 pieces, 30 pieces, at 500"* | **blocked**: *"two quantities: 20 and 30"* |
| *"DOD sarees at 500 at 600, 20 pieces"* | **blocked**: *"two rates: 500 and 600"* |
| *"500 pieces at 2 each"* (no name) | **blocked**: *"An item: no item name…"* |
| *"3 50"* next to a quantity | asked (*350, or 3 and 50?*) |
| *"Add 20 DOD sarees"* | rate missing → *"What is the rate per piece?"* |
| *"Add dhoti at 350"* | quantity missing → *"How many pieces?"* |

### Commands that require clarification
| Situation | Question asked |
|---|---|
| Similar customer | *"Which one? One: … Two: …"* or *"X not found. Y? Or create."* |
| Unknown customer | *"X not found. Create or choose?"* |
| Similar item | *"Which one? …"* or *"X not found. Y? Or create, or skip."* |
| New item | *"X is not in Vyapar. Create it as a new item: rate R, IGST 5%, Pieces, HSN 5407? Yes or no."* |
| Missing quantity / rate | *"How many pieces?"* / *"What is the rate per piece?"* |
| Conflicting or unplaceable numbers, missing name | *"<item>: <problem>. Nothing was added. Say that item again…"* |
| Customer and item merged | *"I heard 'X' as the customer, and an item with no name. Nothing was added. Say the customer first, then the item…"* |
| Unclear item name | *"I didn't catch the item name. Say it again."* |
| Correction target unclear | *"Which one? One: … Two: …"* |
| Cancel | *"Cancel the X bill? Yes or no."* |
| A dialog open in Vyapar | *"There's a dialog open."*; the engine waits until you close it |

### NOT SUPPORTED (what happens instead)
| Command | What happens |
|---|---|
| Discounts (*"10% discount"*) | "discount" is read as an item name with no numbers, so the sentence is blocked and asked again. On its own (*"discount 10 percent"*) it may be offered as a new item, which you must answer **no** to. |
| E-way bills (*"prepare e-way bill for invoice 2"*) | not understood; asked again |
| Searching by voice (*"search party raj"*, *"find item silk"*) | *"search party raj"* is read as customer "raj" (then *"not found…"*); *"find item silk"* is not understood |
| Creating an item outside a sale (*"create new item silk shawl"*) | not understood. Items are created only from a sale sentence, with yes/no. |
| *"Change customer to X"* | read as a customer named "to X", which is not found and asked. Say *"Customer X."* instead. |
| Firm switching | *"Switch it in Vyapar first."* |
| Price questions (*"what is the rate of dhoti?"*) | not understood |
| Editing, deleting or paying **saved** invoices | refused by design |
| Index refresh by voice | not understood; use `RefreshBusinessIndex.cmd` |
| Kannada / Hindi / mixed sentences | not supported (English only) |
| A verb between customer and items (*"Ram Raju needs 20 …"*) | blocked and asked again |

### PLANNED (not in the code)
- Discount commands.
- Firm switching through the Vyapar UI.
- A voice command for index refresh.
- *"Change customer to X"* phrasing.
- Kannada/Hindi phrases.

---

## Known limitations

1. **Real speech with a human voice has not yet been verified.** The behaviour above was verified with text, plus
   simulated insertion into the command box in the way Wispr pastes.
2. **Names that contain number words** ("Shop One", "Two Brothers") can be split, because number words become
   digits. The sentence is then usually **blocked** and asked again rather than misread. This was found while
   writing this file (with a synthetic firm "Shop One").
3. **Only one firm per session.** The firm must already be selected in Vyapar.
4. **The keyboard must be in the command box** (green "Ready") when you dictate. Wispr types wherever the
   keyboard is.
5. **Don't use the mouse or keyboard while the engine types into Vyapar.** It stops safely ("Paused. Vyapar lost
   focus.").
6. **Only Vyapar 37.1.0 has been tested.**
7. **Clarification messages are functional, not polished.** For example *"An Item: what is 2?."* for *"Add 2 um at
   500"*.

---

## Discrepancies found while writing this file

| Where | Documentation said | Actual code |
|---|---|---|
| `voice/README.txt`, section "Parties / items / e-way bills" (corrected in the source and the transfer folder; still in the 2026-11-27 ZIP) | "search party raj" / "find item silk" list matches; "prepare e-way bill …" gives a readiness checklist; "create new party / create new item" commands | These belonged to the **removed classic window**. In the current command window: search is not supported ("search party raj" is read as customer "raj"); e-way bill is not supported; items are created only via the sale flow with yes/no; customers via *"Create it"* → *"Approve"*. |
| `voice/README.txt` | "Talk"/microphone wording in older sections | Already removed. Voice input is Wispr only. |
| Earlier guides | "Customer Ram Raju" style only | *"Change customer to X"* is **not** understood (see NOT SUPPORTED). |
| None | – | Names with number words: limitation found during verification (Known limitations #2). |

*Generated from the code on 2026-11-27. When a command changes, update this file, and add the exact sentence to
`voice/test/test_structured.py` or `voice/test/test_semantic.py`.*
