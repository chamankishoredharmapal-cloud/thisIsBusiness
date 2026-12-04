# Vyapar Voice Commands: reference

This is the single reference for what you can say, how it is understood, and what the system does.

**Update 2026-11-30:** business operations (saved bills, payments, dashboard queries, item / customer master, firm) were added in [section 13](#13-business-operations-registry-security-and-execution). They are verified OFFLINE (fixture company file + simulated Vyapar); none of them has been run against live Vyapar yet.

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
| 6 | Firm | `From the firm Main Branch, add a sale for …` · `Which firm?` | PARTIALLY SUPPORTED (checks / reads; switching is GATED, see 13) |
| 7 | Corrections | `Change quantity to 4` · `Change the rate of dhoti to 380` · `Make it 5` · `Remove the cotton towel` · `Put it back` | IMPLEMENTED |
| 8 | Review / total | `Review bill` · `Check the bill` · `Read total` · `Items complete` | IMPLEMENTED |
| 8 | Payment received | `Received 500 in cash` · `Paid in full` · `No payment` | IMPLEMENTED |
| 9 | Cancel | `Cancel this bill` → `Yes` / `No` | IMPLEMENTED |
| 9 | Save / print / share | `Save the bill` · `Print` | Refused by design (the assistant never saves or prints) |
| 10 | Refresh Business Index | `Refresh the index` · `RefreshBusinessIndex.cmd`; automatic on every start | IMPLEMENTED |
| 11 | Help / lists | `Help` · `What can I say?` · `Show customers` · `Show items` | IMPLEMENTED |
| 11 | Pause / resume | `Wait` · `Continue` | IMPLEMENTED |
| 12 | Discounts, e-way bills | – | NOT SUPPORTED |
| 13 | Saved bills | `Show bill 25` · `Show unpaid bills` · `Find Ram Raju's latest bill` | IMPLEMENTED (read-only, offline-verified) |
| 13 | Payment queries | `How much is pending on bill 25?` · `How much has been paid on bill 25?` · `Is bill 25 paid?` | IMPLEMENTED (read-only, offline-verified) |
| 13 | Dashboard queries | `Today's sales` · `How much is outstanding?` · `How much does Ram Raju owe?` | IMPLEMENTED (read-only, offline-verified) |
| 13 | Item / customer master | `Create item Woollen Cap, price 150` · `Create customer Ravi Traders, no GST` · `Search item silk` · `Show customer Ram Raju` | IMPLEMENTED (offline-verified; live run pending) |
| 13 | Change firm · open bill | `Change the firm to Rani Lu` · `Open bill 25` | GATED (designed + validated; refused until live discovery) |
| 13 | Payment changes | `Mark bill 25 as paid` · `Mark bill 25 partially paid, 10000 received` · `Mark bill 25 unpaid` | GATED (AUTH + CONFIRM) |
| 13 | Delete a saved bill | `Delete bill 25` | GATED (AUTH + CONFIRM) |

---

## How the system works (safety model)

```
You speak -> Wispr Flow (speech-to-text only) -> text in the command box
  -> interpreter (rules, no AI model) + Business Index lookup -> strict command JSON
  -> safety validator (blocks broken / ambiguous commands, asks instead)
  -> existing deterministic Vyapar engine (the ONLY component that types into Vyapar) -> Vyapar UI
```

Business operations (section 13) take the same road with one more, central gate:
```
text -> ops_nlu (strict command or a clarification) -> operations.validate (registry: fields, types, consistency)
  -> executor: identify (read-only) -> activation -> security level FROM THE REGISTRY
  -> [password typed by hand] -> [manual APPROVE / CONFIRM click] -> engine (LiveBill / MasterRun via InputGate)
  -> verification read back from Vyapar -> SUCCESS only when verified -> audit record (never a password)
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
11. **Security is decided by the executor, never by the interpreter.** The level of every operation comes from the
    registry (`vvoice/operations.py`); a command carrying extra fields such as `confirmed` or `security` is rejected.
12. **Destructive operations need the password AND a spoken yes.** The password is typed by hand in the password
    box; a spoken or pasted password is never used, never logged.
13. **Phase 2 operations are refused until switched on** in `voice\config.json` → `live_operations`, AND the
    engine has the Vyapar step. Both are off/absent today.
14. **Success means verified.** An operation is SUCCESS only after the result was read back from Vyapar.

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
- **Which firm?** (`SHOW_CURRENT_FIRM`, IMPLEMENTED): reads the firm shown on the open Sale form (UI read, no input).
- **`Change the firm to Rani Lu` / `Switch to Rajulu` / `Use Rani Lu`** (`CHANGE_FIRM`): understood, the firm is
  resolved exactly (ambiguous → *"I found multiple possible firms. Which one do you mean?"*; cut-off
  *"Change the firm to Rani..."* → *"Which firm? Say the full firm name."*), then **GATED**: *"Changing the firm by
  voice isn't switched on yet. Do it in Vyapar yourself."* See section 13.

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

## 10. Business Index refresh — IMPLEMENTED (also by voice since 2026-11-30)

- The index (`data/firms.json`, `customers.json`, `items.json`, `business-index.json`) is built **read-only** from the
  company file by `Setup.cmd`, every time `StartVoice.cmd` starts, and after the assistant creates an item or
  customer.
- **Manual refresh:** run `RefreshBusinessIndex.cmd` (for customers or items added in Vyapar while the window was
  open).
- **By voice:** IMPLEMENTED (2026-11-30). *"Refresh the index"* / *"Reload the names"* → *"Business Index
  refreshed: 2 firms, … customers, … items."* (read-only).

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
| *"Change customer to X"* | read as a customer named "to X", which is not found and asked. Say *"Customer X."* instead. |
| Firm switching (inside a sale sentence) | *"Switch it in Vyapar first."* (`Change the firm to X` is GATED, section 13) |
| Price questions (*"what is the rate of dhoti?"*) | not understood |
| Editing items of a **saved** invoice | not supported |
| Deleting / changing the payment of a saved invoice | GATED (section 13): explained and stopped |
| Kannada / Hindi / mixed sentences | not supported (English only) |
| A verb between customer and items (*"Ram Raju needs 20 …"*) | blocked and asked again |

### PLANNED (not in the code)
- Discount commands.
- Live Vyapar steps for the GATED operations (section 13): firm selector, bill preview, delete, payment edit.
- *"Change customer to X"* phrasing.
- Kannada/Hindi phrases.

---

## 13. Business operations: registry, security and execution

Added 2026-11-30. Code: `voice/vvoice/operations.py` (registry, security levels, validator), `ops_nlu.py`
(understanding), `executor.py` (the only execution path), `queries.py` (read-only company-file data through the
dashboard's connector), `auth.py` (password), `audit.py` (audit trail). Tests: `voice/test/test_operations.py`.

**Verification level.** Everything in this section is verified **offline**: a fixture company file in a temp folder,
the simulated Vyapar (`FakeOperator`), and the real command window built without a Vyapar connection. **Nothing here
has been run against live Vyapar.** The read-only queries use the same connector the dashboard already uses on the
real company file (`dashboard/connector`).

### 13.1 Security levels (enforced by the executor)

| Level | What it takes | Operations |
|---|---|---|
| **SAFE** | runs at once | all reads (bill / payment / dashboard queries, search, show, which firm, refresh index), CHANGE_FIRM, OPEN_BILL |
| **CONFIRM** | spoken **yes** = PREPARE only (Vyapar's form filled and read back); the **APPROVE click** in the command window commits (Phase 2.5) | CREATE_ITEM, CREATE_CUSTOMER and in-sale creation (the sale flow's "cancel this bill" of an UNSAVED draft is still confirmed by a spoken yes) |
| **AUTH + CONFIRM** | the password typed by hand in the password box, then the **CONFIRM click** in the command window (no spoken yes) | DELETE_BILL, CANCEL_INVOICE, RECORD_PAYMENT, UPDATE_PAYMENT, MARK_PAID, MARK_PARTIAL, MARK_UNPAID (all gated: registered isolated test company only) |

> **Phase 2.5 (2026-12-01):** see `SECURITY_POLICY.md`. Persistent writes are journalled; an uncertain result is `UNKNOWN_OUTCOME`, never retried, and blocks further writes until reconciled in the window. The emergency stop voids pending approvals until RESUME is clicked. With no sale open, a bare fragment ("Build two.") does nothing; item / customer creation is never offered for junk or command words.

How it cannot be bypassed: the executor takes the level from the registry by operation name; a command with any
undeclared field (`confirmed`, `security`, `password`, …) is INVALID_COMMAND; a handler runs only through
`_execute()`, which needs a ticket issued by the executor for exactly that command (SHA-256 fingerprint), at the
registry's level, confirmed / authenticated as required, unused and younger than 180 s. Tested offline: forged
ticket, unconfirmed ticket, confirmed-but-unauthenticated ticket, ticket for another bill, expired and reused
tickets — all refused. Every sale-flow intent is also looked up in the registry before it runs; an unregistered
intent is refused.

**Password.** `SetPassword.cmd` stores a salted PBKDF2-HMAC-SHA256 hash (600 000 iterations, 16-byte salt) in
`voice\auth.json` (local, ignored by git, never shipped, removed by `UNINSTALL.cmd`). 3 wrong passwords end the
operation; 5 in a row lock authentication for 5 minutes. While a password is asked for, any dictated sentence is
hidden from the window and the logs, and pasted / dictated text in the password box is thrown away.

**Audit.** Every attempt at a non-read operation (and every clarification of one) appends a record to
`voice\logs\audit.jsonl`: time, session, user, operation, security, command, target (bill / firm / customer / item),
auth (`not_required` / `ok` / `failed:WRONG` / `not_configured` / `locked`), confirmation, execution,
verification, result, message. Each password attempt is recorded (result only). Records are hash-chained:
`audit.verify_chain()` detects a removed or edited line. Password-like fields are dropped at any depth.

### 13.2 Activation (Phase 2 operations)

`CHANGE_FIRM`, `OPEN_BILL`, `DELETE_BILL`, `UPDATE_PAYMENT`, `MARK_PAID`, `MARK_PARTIAL`, `MARK_UNPAID` are fully
defined, validated and security-checked, but **refused** unless BOTH:
1. `voice\config.json` → `"live_operations": {"<NAME>": true}` (the template ships all `false`), and
2. the Vyapar engine has the step (`LiveBill.select_firm`, `open_bill_preview`, `record_payment`, `delete_bill`).
   `select_firm`, `open_bill_preview` and `record_payment` are implemented and offline-tested (awaiting live
   validation on a disposable test company); `delete_bill` is not yet implemented pending live discovery of
   Vyapar's delete confirmation dialog, and `live_operations` ships all `false`.

Before refusing, the bill is identified (read-only) and shown, and the refusal is audited. Example:
*"Delete bill 2 of rajulu: customer …, amount ₹…, dated …. Deleting bills by voice isn't switched on yet. Do it in
Vyapar yourself."*

### 13.3 Operations

`firm` is optional everywhere: say *"bill 1 of rajulu"*. If the same bill number exists in two firms and no firm is
said, the answer is *"Bill 1 exists in rajulu and ranilu. Say: bill 1 of rajulu."* (never guessed).

| Operation | Say | Required | Optional | Level | Status |
|---|---|---|---|---|---|
| SHOW_CURRENT_FIRM | `Which firm?` · `Current firm` | – | – | SAFE | IMPLEMENTED |
| CHANGE_FIRM | `Change the firm to Rani Lu` · `Switch to Rajulu` · `Use Rani Lu` | firm | – | SAFE | GATED |
| CREATE_ITEM | `Create item Woollen Cap, price 150` · `Create DOD Sarees, pieces, HSN 5407, 5 percent IGST` | name, price | unit (Pieces only), hsn, tax | CONFIRM | IMPLEMENTED |
| SEARCH_ITEM | `Search item silk` · `Find item silk` | query | – | SAFE | IMPLEMENTED |
| SHOW_ITEM | `Show item DOD sarees` · `Item details of dhoti` | name | – | SAFE | IMPLEMENTED |
| REFRESH_BUSINESS_INDEX | `Refresh the index` | – | – | SAFE | IMPLEMENTED |
| CREATE_CUSTOMER | `Create customer Ravi Traders, no GST, phone 9876543210` · `… GSTIN 36AAACR1234A1Z4` | name, GSTIN **or** no GST | phone, address | CONFIRM | IMPLEMENTED |
| SEARCH_CUSTOMER | `Search customer ram` · `Search party raj` | query | – | SAFE | IMPLEMENTED |
| SHOW_CUSTOMER | `Show customer Ram Raju` | name | – | SAFE | IMPLEMENTED |
| REVIEW_BILL | `Show bill 25` · `Review bill 25` · `Bill 25 details` | bill_number | firm | SAFE | IMPLEMENTED |
| SEARCH_BILL | `Show unpaid bills` · `Show partially paid bills` · `Find Ram Raju's latest bill` · `Unpaid bills for Ram Raju` | customer / status / latest (at least one) | firm | SAFE | IMPLEMENTED |
| OPEN_BILL | `Open bill 25` | bill_number | firm | SAFE | GATED (preview only, never View/Edit) |
| DELETE_BILL | `Delete bill 25` | bill_number | firm | AUTH + CONFIRM | GATED |
| BILL_PAYMENT_STATUS | `Is bill 25 paid?` · `Status of bill 25` | bill_number | firm | SAFE | IMPLEMENTED |
| BILL_PAID_AMOUNT | `How much has been paid on bill 25?` | bill_number | firm | SAFE | IMPLEMENTED |
| BILL_BALANCE | `How much is pending on bill 25?` · `What is pending on bill 25?` | bill_number | firm | SAFE | IMPLEMENTED |
| PAYMENT_HISTORY | `Payment history of bill 25` · `Show the payments on bill 25` | bill_number | firm | SAFE | GATED (Payment-In link meaning not verified; answers with the verified paid/balance totals) |
| RECORD_PAYMENT | `Received 5000 cash for bill 25` · `Got 5000 by cash against bill 25` | bill_number, amount, payment_type | firm | AUTH + CONFIRM | GATED |
| UPDATE_PAYMENT | `Set the paid amount on bill 25 to 10000 total` | bill_number, amount_paid, payment_type | status, firm | AUTH + CONFIRM | GATED |
| MARK_PAID | `Mark bill 25 as paid in cash` | bill_number, payment_type | amount_paid (must equal the total), firm | AUTH + CONFIRM | GATED |
| MARK_PARTIAL | `Mark bill 25 partially paid, 10000 received` · `Bill 25 is partially paid, I received 10000` | bill_number, amount_paid, payment_type | firm | AUTH + CONFIRM | GATED |
| MARK_UNPAID | `Mark bill 25 unpaid` | bill_number | firm | AUTH + CONFIRM | DISABLED (needs a payment reversal; never done by voice) |
| TODAY_SALES | `Today's sales` · `How much did we sell today?` | – | firm | SAFE | IMPLEMENTED |
| OUTSTANDING | `How much is outstanding?` · `Total outstanding` | – | firm | SAFE | IMPLEMENTED |
| CUSTOMER_BALANCE | `How much does Ram Raju owe?` · `How much has Ram Raju paid?` | customer | – | SAFE | IMPLEMENTED |

**Read-only data.** Amounts come from a fresh read of the company file each time (SQLite `mode=ro` +
`query_only`, online backup under Vyapar's normal shared lock, unchanged-during-read check), never from the Business
Index. Field meanings as verified 2026-11-26: total = cash + balance, pending = `txn_current_balance`,
paid = total − pending. Status: fully paid (pending 0), unpaid (paid 0), partly paid. If Vyapar is writing at that
moment: *"Vyapar is saving right now. Ask again in a moment."*

**CREATE_ITEM.** No bill may be open in Vyapar, because Alt+A over a bill would discard it: *"A Sale bill is open in
Vyapar. Finish or cancel it, then say this again."* An existing name (exact / alias / normalized) → *"X already
exists in Vyapar. Nothing was created."* No price → *"What is the selling price of X?"* Only an answer-shaped price
is accepted. Defaults: Pieces, HSN 5407, IGST 5% (`item_defaults`). They are filled in before the command is
logged, so the logged command is the executed one. Then *"Create item X: price ₹150, IGST 5%, Pieces, HSN 5407? Yes
or no."* → Vyapar's Add Item form (existing MasterRun, no-bill mode), read back and compared, saved with the
approval file, proven in the company file, Business Index refreshed and checked → SUCCESS. Any mismatch →
EXECUTION_FAILED (form discarded) or VERIFICATION_FAILED. A sale sentence (*"add item dhoti"*, *"create the item X
and then create the sale …"*) is never turned into a CREATE_ITEM. Units other than Pieces are refused (*"By voice I
can only create items in Pieces."*). CREATE_CUSTOMER works the same way with the Add Party form.

**Payments (C03, offline-complete, GATED).** Every payment write is **one new Payment-In of an exact amount**
against one invoice (Vyapar's row menu *Receive Payment*). `amount` (RECORD_PAYMENT) is this payment; `amount_paid`
(UPDATE_PAYMENT / MARK_*) is the **total** the bill should show afterwards, and the difference is recorded as one
payment. The payment type must be spoken; only **Cash** is accepted (choosing a bank/UPI account in the Payment-In
form is not verified); a missing type is asked, never assumed. Refused before any password: more than the balance /
total; MARK_PARTIAL equal to the total; MARK_PAID with a different amount; status and amount disagreeing; no change;
the same payment on the same bill within 15 minutes (*"already recorded at HH:MM"*); anything that would **lower**
the paid amount (a reversal - never done by voice; MARK_UNPAID is disabled). The preview names the change:
*"Bill 25 of Firm, Ram Raju, total ₹52,000: record a new Cash payment of ₹10,000. Paid changes from ₹0 to ₹10,000,
balance ₹42,000 (partly paid)."* Right before the write the bill is re-read and must still show the approved paid
and balance. Afterwards paid and balance must have moved by exactly the payment, the total, firm and customer must be
unchanged and **no other bill may have changed**; anything else is UNKNOWN_OUTCOME (never retried; writes blocked
until reconciled). The live engine step (`record_payment`) does not exist yet: finding a specific invoice row in
Vyapar's sale list has not been captured live.

**DELETE_BILL (C04, offline-complete, GATED).** Identify (read-only, exactly one bill, firm-exact) → a bill showing
**any amount received is refused** (deleting it would affect a linked payment) → permanent-delete preview with
customer / date / amount / payment status → password → CONFIRM click → the bill is re-read and must be unchanged →
engine step → re-read: the bill must be gone and **no other bill may have changed** → SUCCESS; anything else →
UNKNOWN_OUTCOME. *"No"* → *"Deletion was cancelled."* No bulk deletion. The live engine step (`delete_bill`) does not
exist: Vyapar's delete confirmation has never been observed.

### 13.4 Never guessed (asked instead, nothing done)

| Said | Reply |
|---|---|
| `Delete bill maybe 25` · `Delete bill 25 or 26` | *"I can't safely tell which bill you mean. Say the bill number clearly, like: bill 25."* (audited) |
| `Delete bill 25 and bill 26` | *"I heard more than one bill number. Say one bill number."* |
| `Mark it paid` | *"Which saved bill? Say: mark bill 25 as paid. For the bill you are making now, say: fully paid."* |
| `Mark bill 25 partially paid` | *"How much has been paid on bill 25 in total?"* |
| `Mark bill 25 unpaid, 500 received` | *"Unpaid, but you also said an amount. Which is it?"* |
| `Change the firm to Rani...` | *"Which firm? Say the full firm name."* |
| `Give him ten` | *"Who is the customer, and which item? …"* |
| `How much does he owe?` | *"Which customer? Say the customer's name."* |
| `Create item 5 caps` | *"I didn't catch the item name. …"* |

A new command while an operation waits for a yes or a password cancels that operation (audited) and runs the new
command. A read (*"how much is outstanding?"*) is answered and the question stays open.

### 13.5 Command window

For every business operation the window shows **Command** (operation, fields, security level), **Firm** (from the
Sale form), **Status** (SUCCESS, NEEDS_INPUT, CONFIRMATION_REQUIRED, AUTH_REQUIRED, NOT_ACTIVATED, AMBIGUOUS,
NOT_FOUND, DUPLICATE, NOT_READY, INVALID_COMMAND, AUTH_FAILED, CONFIRMATION_CANCELLED, EXECUTION_FAILED,
VERIFICATION_FAILED) and **Verified** (what was read back, and from where). The password box appears only for an
AUTH + CONFIRM operation. Voice input is Wispr Flow's own hold-to-talk shortcut; the window has no microphone and no
hotkey of its own.

---

## Known limitations

1. **Real speech with a human voice has not yet been verified.** The behaviour above was verified with text, plus
   simulated insertion into the command box in the way Wispr pastes.
2. **Names that contain number words** ("Shop One", "Two Brothers") can be split, because number words become
   digits. The sentence is then usually **blocked** and asked again rather than misread. This was found while
   writing this file (with a synthetic firm "Shop One").
3. **Only one firm per session.** The firm must already be selected in Vyapar (voice switching is GATED).
4. **The keyboard must be in the command box** (green "Ready") when you dictate. Wispr types wherever the
   keyboard is.
5. **Don't use the mouse or keyboard while the engine types into Vyapar.** It stops safely ("Paused. Vyapar lost
   focus.").
6. **Only Vyapar 37.1.0 has been tested.**
7. **Clarification messages are functional, not polished.** For example *"An Item: what is 2?."* for *"Add 2 um at
   500"*.
8. **Business operations are verified offline only** (section 13). Live Vyapar runs are pending.

---

## Discrepancies found while writing this file

| Where | Documentation said | Actual code |
|---|---|---|
| `voice/README.txt`, section "Parties / items / e-way bills" (corrected in the source and the transfer folder; still in the 2026-11-27 ZIP) | "search party raj" / "find item silk" list matches; "prepare e-way bill …" gives a readiness checklist; "create new party / create new item" commands | These belonged to the **removed classic window**. Since 2026-11-30 the command window has its own search / create commands again (section 13). E-way bill is still not supported. |
| `voice/README.txt` | "Talk"/microphone wording in older sections | Already removed. Voice input is Wispr only. |
| Earlier guides | "Customer Ram Raju" style only | *"Change customer to X"* is **not** understood (see NOT SUPPORTED). |
| None | – | Names with number words: limitation found during verification (Known limitations #2). |

*Generated from the code on 2026-11-27. When a command changes, update this file, and add the exact sentence to
`voice/test/test_structured.py` or `voice/test/test_semantic.py`.*
