# Voice Bill: what to say

The assistant fills in a **sale bill in Vyapar** while you talk. It **never saves, prints or shares** a bill: you check
the bill on the screen and press **Save** in Vyapar yourself.

## How to talk to it

1. Start **StartVoice.cmd**. In the small "Vyapar Commands" window the line above the box must be green (**Ready**).
   Hold **Wispr Flow's key (Caps Lock)**, speak, let go. Wispr types the sentence into the box and it runs by itself.
   You can also type a command in the box and press **Enter**.
2. Say **one thing at a time**. Short sentences work best.
3. Wait for the answer, then say the next thing.
4. If you forget what to say, say **"Help"**. The full list appears on the screen.

The window always shows a reminder line: *Say: new sale · customer NAME · add 2 dhoti at 350 · review bill · items
complete · help*

---

## 1. Starting a bill

| Say | What happens |
|---|---|
| **New sale** | Starts a bill. You can also say: *start sale*, *create sale*, *I want to make one sale*. |
| **Next bill** | Keeps this bill open in its tab and starts another one. Also: *new bill*. |

## 2. Choosing the customer

| Say | What happens |
|---|---|
| **Customer Ram Raju** | Sets the customer. Also: *select customer Ram Raju*, *bill for Ram Raju*, *make a bill for Ram Raju*. |
| **Show customers** | Reads the customer names and shows all of them on the screen. Also: *customer list*, *show me the customer names*. |

If two customers have similar names, it asks: *"Which one? One: Lakshmi Silks. Two: Lakshmi Sarees."*
Answer **"the second one"** or say the full name.
If the name is not in Vyapar it says: *"Zebra Traders not found. Create or choose?"* Say another name, or **create**.
A new customer is only created after you hear the details and say **"Approve"**.

## 3. Adding items

**All at once** (fastest):

> **Add 2 dhoti at 350 each**
> **Add 5 silk sarees at 1500 each**

**Step by step**, if you prefer:

> You: **Add item dhoti**
> Assistant: *How many pieces?*
> You: **2**   (or *quantity 2*, *2 pieces*)
> Assistant: *What is the rate per piece?*
> You: **350**   (or *rate 350*, *three fifty*)
> Assistant: *Done.*

| Say | What happens |
|---|---|
| **Add another item** | It asks *"Which item?"*. Then say the item name. |
| **Add 3 more dhoti** | Adds 3 to the dhoti already on the bill (2 becomes 5). |
| **Add 1 more** | One more of the item you **just** added or changed. If that is not clear, it asks which item. |
| **Show items** | Reads the item names and shows all of them on the screen. Also: *item list*. |

**Any order works**: *20 DOD sarees at 500 each* · *DOD sarees, 20 pieces, 500 rupees per piece* ·
*Add 20 pieces of DOD sarees, rate 500* · *DOD sarees 500 rupees, quantity 20*, and several items in one sentence.
If it hears two quantities or two rates for one item, or a number it can't place, it adds **nothing** and asks
you to say that item again.

**An item that is not in Vyapar yet** is offered first, and only created when you say **yes**:

> You: **Add 3 wool shawl at 450**
> Assistant: *Wool Shawl is not in Vyapar. Create it as a new item: rate 450, IGST 5%, Pieces, HSN 5407? Yes or no.*
> You: **Yes** → *Created new item Wool Shawl: IGST 5%, Pcs, HSN 5407.* … *Done.*

- New items always get: **IGST 5%**, unit **Pieces**, HSN **5407**, the name you said, and the rate you said as
  its selling price. Change any of these later in Vyapar's item screen if needed.
- Name heard wrong? Say *"Call it silk stole"* before you say yes. Say **no** and nothing is created.
- No rate said? It asks *"Wool Shawl is a new item. What is the rate per piece?"* first. Answer with just the rate.
- If the name is close to an item you already have (*saree* → Silk Saree or Silk Saree Premium), it asks which one
  — it does **not** create a new one.
- If it could not catch the name, it says *"I didn't catch the item name. Say it again."*
- In a sentence with several items, the other items still go on the bill after you answer.

Other ways to say it that work: *put 2 dhoti at 350*, *give two dhoti, 350 rupees each*, *add a saree* (= 1 saree),
*add two dozen dhoti at 300* (= 24).

Numbers: say them normally: *two*, *twenty five*, *three fifty* (350), *one fifty* (150), *fifteen hundred* (1500),
*two thousand five hundred*, *1,500*.

## 4. Changing quantities and rates

| Say | What happens |
|---|---|
| **Change quantity to 4** | Changes the item you just added or changed. Also: *quantity 4*, *make that 4*, *give quantity four*. |
| **Change rate to 900** | Also: *rate is 900*, *rate 900*. |
| **Change the second item to 5** | Changes a specific row. |
| **Remove the dhoti** | Takes one item off the bill. Also: *remove the second item*. |
| **Put it back** | Undoes the last removal. |

If several items could be meant, it asks: *"Which one? One: Dhoti. Two: Cotton Towel."* Answer **"the first one"** or
say the item name.

## 5. Checking and finishing the bill

| Say | What happens |
|---|---|
| **Review bill** | Reads the customer, the items and the total. Also: *check bill*. |
| **Read total** | Reads only the total. Also: *what is the total*, *tell me the total*. |
| **Items complete** | Checks every row in Vyapar. The bill is then **ready**. Also: *done*, *that's all*. |
| **Save bill** | It explains: *"I never save bills."* **You** check the bill in Vyapar and press **Save**. |

When you save in Vyapar, the assistant confirms the invoice number, for example *"Saved. Invoice 7."*

## 6. Moving around and fixing mistakes

| Say | What happens |
|---|---|
| **Pause** / **Wait** | Holds this bill. |
| **Continue** / **Resume** | Carries on. |
| **Go back to Ram Raju's bill** | Switches to another open bill. |
| **What bills are open?** | Lists the open bills. |
| **Cancel** | While it is asking a question: cancels that question. With no question: asks if you want to cancel this bill. |
| **Cancel this bill** | Asks *"Cancel the Ram Raju bill? Yes or no."* Only a plain **"Yes"** cancels the bill (it was never saved). |
| **Help** / **What can I say?** | Says the main commands and shows this full list on the screen. |

## 7. Saved bills, payments and totals (read only)

| Say | What happens |
|---|---|
| **Show bill 25** | Customer, items, total, paid and pending for saved bill 25. |
| **How much is pending on bill 25?** · **How much has been paid on bill 25?** · **Is bill 25 paid?** | Read from Vyapar's company file. Nothing changes. |
| **Bill 1 of rajulu** | If two firms both have a bill 1, add *"of"* and the firm. |
| **Show unpaid bills** · **Show partly paid bills** · **Find Ram Raju's latest bill** | Lists saved bills. |
| **How much is outstanding?** · **Today's sales** · **How much does Ram Raju owe?** | Totals from Vyapar. |
| **Which firm?** | The firm on the open Sale form. |

## 8. Items and customers on their own

| Say | What happens |
|---|---|
| **Create item Woollen Cap, price 150** | Asks *"Create item Woollen Cap: price ₹150, IGST 5%, Pieces, HSN 5407? Yes or no."* **"Yes"** fills Vyapar's Add Item form; check it, then click **APPROVE** in the command window to save it (speaking never saves). No bill may be open in Vyapar. No price said → it asks for the price. |
| **Create customer Ravi Traders, no GST** | Asks yes or no; yes fills the Add Party form; click **APPROVE** to save it. Or say the GSTIN instead of *"no GST"*. |
| **Search item silk** · **Show item DOD sarees** · **Search customer ram** · **Show customer Ram Raju** | Finds names / shows details. |
| **Refresh the index** | Re-reads names from Vyapar. |

**Not switched on yet** (it explains and stops): *"Change the firm to …"*, *"Open bill 25"*, *"Mark bill 25 as
paid"*, *"Mark bill 25 partially paid, 10000 received"*, *"Mark bill 25 unpaid"*, *"Delete bill 25"*. Deleting will
need the password typed in the yellow password box **and** clicking CONFIRM in the command window.

If it hears *"maybe"*, two numbers, or a cut-off name (*"Delete bill maybe 25"*, *"Change the firm to Rani…"*), it
asks again and does nothing.

## Things to know

- **"Yes" and "No" only answer the question it just asked.** A "yes" said at any other time does nothing.
- If it did not understand, it tells you what you can say, for example *"I didn't understand. Try: add 2 dhoti at 350,
  review bill, or help."*
- It **never** saves, prints, shares or deletes a saved invoice, never changes a payment of a saved bill, and never
  changes an existing item. Customers and items are created only after you approve (*"Approve"* inside a bill,
  *"Yes"* for *"Create item / Create customer"*).
- New bill rows get **IGST 5%** unless you say another rate (*"GST 12%"*).
- English only for now. Mixed Kannada or Hindi sentences are not understood yet.
- If something looks wrong, look at the bill in Vyapar. The screen in Vyapar is always the truth.
