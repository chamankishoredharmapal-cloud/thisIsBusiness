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
]

TIPS = [
    "Hold F9 while you speak, release when you finish (or click MIC).",
    "One command at a time works best. Say numbers clearly: 'two', 'three fifty', '1500'.",
    "'Yes' and 'No' only answer the question the assistant just asked.",
    "The assistant never saves, prints or shares. You save the bill in Vyapar.",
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
