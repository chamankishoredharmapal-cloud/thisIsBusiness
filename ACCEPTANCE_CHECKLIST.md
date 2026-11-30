# Vyapar Commands: manual acceptance checklist

Do this on the production computer after `Setup.cmd` says **SETUP COMPLETE**. Use the TEST company, or a
customer and items you can safely use for practice. **Never press Save in Vyapar during acceptance.** Every bill
here is cancelled.

Before you start:
- [ ] Vyapar is open, with no sale form and no dialog showing.
- [ ] `CheckSystem.cmd` ends with **READY**. Write down the Wispr key it shows: ______
- [ ] Note the counts from `voice\logs\system-check.txt` ("company file readable"):
      transactions ____  parties ____  items ____
- [ ] Double-click `StartVoice.cmd`. The *Vyapar Commands (Wispr)* window opens, and the line above the box is
      green: **"Ready"**.

| # | Test | What you do | Pass when | ✓ |
|---|---|---|---|---|
| 1 | Real Wispr dictation | Hold Wispr's key, say **"Show items"**, release | The words appear in the box on their own and the item list is shown. Nothing changes in Vyapar. | ☐ |
| 2 | One-item bill | Say **"Make a sale for ‹customer›, 2 ‹item› at 100 each"** | Vyapar shows a new sale with that customer and 1 row (quantity 2, rate 100, IGST 5%). The window shows the same. Not saved. | ☐ |
| 3 | Review | Say **"Check the bill"** | The total it reads equals the total in Vyapar (200 + 5% = 210). | ☐ |
| 4 | Multi-item bill | Say **"Add 3 ‹item A› at 120 and 5 pieces of ‹item B›, rate 50"** | Two more rows, with the right quantity and rate on each. Nothing mixed up between them. | ☐ |
| 5 | Ambiguous command | Say **"‹item›, 20 pieces, 30 pieces, at 100"** | It says it heard two quantities and asks you to repeat. **Nothing** is added. | ☐ |
| 6 | Ambiguous name | Say a name that matches two items (e.g. **"2 saree at 500"** when there are two sarees) | It asks which one. Nothing is added until you answer. | ☐ |
| 7 | New item: no | Say **"Add 1 ‹new name› at 100"**, then **"No"** | It first asks *"… is not in Vyapar. Create it as a new item: rate 100, IGST 5%, Pieces, HSN 5407? Yes or no."* After "No", nothing is created. | ☐ |
| 8 | New item: yes | Say **"Add 1 ‹new name› at 100"**, then **"Yes"** | It says *"Created new item …"*. The item exists in Vyapar with IGST 5%, Pieces, HSN 5407, rate 100, and a row is added. | ☐ |
| 9 | Save is refused | Say **"Save the bill"** | It says it never saves. Vyapar is unchanged. | ☐ |
| 10 | Cancel | Say **"Cancel this bill"**, then **"Yes"** | It says *"Bill cancelled."* and the sale form closes **without** saving. | ☐ |
| 11 | Index refresh | Run `RefreshBusinessIndex.cmd` | It prints **[OK]** and the item count is one higher (the item from step 8). | ☐ |

Afterwards:
- [ ] Transactions are the **same** as before (`CheckSystem.cmd`). Items: +1 (step 8 only). Parties: same.
- [ ] Delete the practice item from step 8 in Vyapar if you don't want to keep it.
- [ ] If anything failed, keep `voice\logs\pipeline-YYYYMMDD.jsonl` and `voice\logs\agent-YYYYMMDD.jsonl`. They
      show what Wispr typed, how it was understood and what happened in Vyapar.

Accepted by: ______________   Date: __________   Computer: __________   Vyapar version: ________
