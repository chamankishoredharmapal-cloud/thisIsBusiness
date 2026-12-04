"""Speaking protocol V1: the command reference shown in the UI and spoken by HELP (single source of truth).
VOICE_COMMAND_GUIDE.md (project root) explains the same commands for shop staff."""

HELP_SPOKEN = ("You can say: new sale. Customer, then the name. Add 2 dhoti at 350 each. "
               "Review bill. Items complete. All commands are on the screen.")

GUIDE = [
    ("Starting a bill", [
        ("New sale", "start a bill (also: start sale, create sale, I want to make one sale)"),
        ("Next bill", "keep this bill open and start another (also: new bill)"),
    ]),
    ("Selecting a customer", [
        ("Customer Ram Raju", "set the customer (also: select customer ..., bill for ..., make a bill for ...)"),
        ("Show customers", "read the customer names (also: customer list, show me the customer names)"),
    ]),
    ("Adding items", [
        ("Add 2 dhoti at 350 each", "item, quantity and rate in one sentence (also: put 2 dhoti at 350)"),
        ("Add item dhoti", "step by step: it asks 'How many pieces?' then 'What is the rate per piece?'"),
        ("Quantity 2  /  Rate 350", "answer those questions (just '2' or '350' also works)"),
        ("Add another item", "it asks which item"),
        ("Add 3 more dhoti", "3 more of an item already on the bill"),
        ("Add 1 more", "1 more of the item you just added or changed"),
        ("Show items", "read the item names (also: item list)"),
    ]),
    ("Changing quantities and rates", [
        ("Change quantity to 4", "the item you just added or changed (also: quantity 4, make that 4)"),
        ("Change rate to 900", "(also: rate is 900, rate 900)"),
        ("Change the second item to 5", "a specific row"),
        ("Remove the dhoti", "take one item off the bill (also: remove the second item)"),
        ("Put it back", "undo the last removal"),
    ]),
    ("Reviewing a bill", [
        ("Review bill", "read the customer, items and total (also: check bill)"),
        ("Read total", "the total only (also: what is the total)"),
        ("Items complete", "check every row in Vyapar; the bill is then ready (also: done, that's all)"),
        ("Save bill", "explains: YOU check the bill and press Save in Vyapar. The assistant never saves."),
    ]),
    ("Navigation and recovery", [
        ("Pause  /  Wait", "hold this bill"),
        ("Continue  /  Resume", "carry on"),
        ("Go back to Ram Raju's bill", "switch to another open bill"),
        ("What bills are open?", "list the open bills"),
        ("Cancel", "cancel the question being asked; with no question: cancel this bill (asks yes or no)"),
        ("Cancel this bill", "asks 'Cancel the ... bill? Yes or no.' Only a plain YES cancels it"),
        ("Help  /  What can I say?", "this list"),
    ]),
    ("Saved bills and payments (read from Vyapar's company file, read-only)", [
        ("Show bill 25", "customer, items, total, paid and balance (also: review bill 25, bill 25 details)"),
        ("How much is pending on bill 25?", "balance of one bill (also: what is pending on bill 25)"),
        ("How much has been paid on bill 25?", "paid amount of one bill"),
        ("Is bill 25 paid?", "paid / partly paid / unpaid (also: status of bill 25)"),
        ("Bill 1 of rajulu", "the same number in two firms: add 'of' and the firm"),
        ("Show unpaid bills  /  Show partly paid bills", "list of saved bills by payment status"),
        ("Find Ram Raju's latest bill", "also: unpaid bills for Ram Raju"),
        ("How much is outstanding?", "total pending on all saved bills, per firm"),
        ("Today's sales", "bills saved today and their total"),
        ("How much does Ram Raju owe?", "also: how much has Ram Raju paid?"),
    ]),
    ("Items, customers and firm", [
        ("Create item Woollen Cap, price 150", "asks for the price if you don't say it; defaults IGST 5%, Pieces, "
                                               "HSN 5407; yes fills Vyapar's form; you click APPROVE in this window to save; no bill may be open"),
        ("Create customer Ravi Traders, no GST", "or: GSTIN 36AAACR1234A1Z4; optional phone; yes fills the form; click APPROVE to save"),
        ("Search item saree  /  Show item DOD sarees", "find names / one item's price, HSN, unit, tax"),
        ("Search customer ram  /  Show customer Ram Raju", "find names / one customer's bills and balance"),
        ("Which firm?", "the firm shown on the open Sale form"),
        ("Refresh index", "re-read names from Vyapar (read-only)"),
    ]),
    ("Not switched on yet (they explain and stop)", [
        ("Change the firm to Rani Lu", "waits for a supervised check of Vyapar's firm selector"),
        ("Open bill 25", "waits for a supervised check of Vyapar's bill preview; 'show bill 25' works now"),
        ("Mark bill 25 as paid / partly paid 10000 / unpaid", "waits for the payment tests and your authorization"),
        ("Delete bill 25", "will need the password + the CONFIRM click; test company only; not switched on"),
    ]),
]

TIPS = [
    "Hold Wispr Flow's own dictation shortcut while you speak and release it when you finish; Wispr types the "
    "sentence into the command box. This window has no microphone and no hotkey of its own.",
    "One command at a time works best. Say numbers clearly: 'two', 'three fifty', '1500'.",
    "'Yes' and 'No' only answer the question the assistant just asked.",
    "The assistant never saves, prints or shares a bill. You save the bill in Vyapar.",
    "A password is only ever typed by hand in the password box. A spoken password is never used.",
    "Speaking never saves a record. New items / customers are saved only when you click APPROVE in this window.",
    "Anything uncertain (a 'maybe', two numbers, a cut-off name) is asked again, never guessed.",
]


def reference_text() -> str:
    out = []
    for title, rows in GUIDE:
        out.append(title.upper())
        for say, what in rows:
            out.append(f"  “{say}”  – {what}")
        out.append("")
    out.append("TIPS")
    out += [f"  • {t}" for t in TIPS]
    return "\n".join(out)


STRIP = "Say: new sale · customer NAME · add 2 dhoti at 350 · review bill · items complete · help"
