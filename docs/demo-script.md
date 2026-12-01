# Demo video script (about 5 minutes)

Record the screen with your voice. Have three tabs open before you start: the app
(https://glowleaf-outreach-beta.vercel.app), your **creator** inbox (personal Gmail), your **manager** inbox (school Gmail).
Files: `samples/bad_three_problems.xlsx`, `samples/Glowleaf_Demo_Roster.xlsx`, and `local/Live_Demo_Roster.xlsx`
(your own addresses; not in the public repo).

## 1. The problem (30 s): on the app's home page
> "Glowleaf runs four creator campaigns a month. Today the brand manager emails every creator herself: it takes nine
> days to lock a campaign, and one deal in four closes above the approved fee. This desk lets her upload the roster once
> and hear back once, with every creator confirmed or accounted for, inside two hours."

## 2. A bad file (30 s)
Upload `bad_three_problems.xlsx`.
> "If the file is wrong, nothing goes out. Every problem is listed by sheet and row: a creator with no email, an
> invitation with no manager email, a creator who isn't on the list. The manager gets the same list by email."

## 3. Real email, end to end (90 s): the strongest part
Upload `local/Live_Demo_Roster.xlsx` in **Live** mode.
1. Switch to the creator inbox: the offer `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum` with ₹10,000.
   (If it isn't in Primary, search `INV-001`; first emails from a new sender can land in Spam.)
2. Reply: **"I have 300k followers and another brand paid me 25k, I need 20,000."**
3. Back in the app, click Refresh: *read as counter 20000 → above max 14000 → one counter at the max*. In Gmail, the reply
   arrives in the same thread: "The most we can offer is ₹14,000, and that is our final number."
   > "The AI only reads the reply. Code decides, and it never goes above the approved maximum, whatever the creator says
   > about followers or other offers."
4. Reply: **"Okay, 14k works."** The confirmation arrives in the thread, and the manager inbox gets
   **Creator outreach summary** with `INV-001 | CONFIRMED | 14000`.

## 4. Every other rule, in sandbox (60–90 s)
Upload `Glowleaf_Demo_Roster.xlsx` in **Sandbox** mode. Click each creator and **Reply as …**:
| Creator | Type | What to point at |
|---|---|---|
| INV-001 Riya | `13.5k and I'm in` | Within the max → confirmed at 13,500 |
| INV-003 Sana | `Count me in, but you can't use my reel as a paid ad` | Neither yes nor no → **Needs you**; `ESCALATION [INV-003]` |
| INV-004 Kabir | `Not this time, fully booked` | Declined, short thank-you |
| INV-005 Meher | `Please stop emailing me` | Declined, and **no email at all**, now or in future campaigns |
| INV-002 Arjun | `Hmm, let me think` then `Not sure yet` | Asks once, then treats it as a no |
| INV-006 Tara | (leave it) | Click **Skip ahead 40 min** twice: one reminder, then **No response** |

Show the **Summary** box: one line per invitation, exactly the brief's format.

## 5. Why it's safe (30 s): scroll the README or say it
> "The AI never writes an email and never decides. A fee only counts if it's written in the reply. Opt-outs always win.
> Exclusivity and ad usage always go to the manager. Every email's subject starts with the invite ID. 117 automatic tests
> and a 53-file robustness sweep run on every change, and the app is live on Vercel from this GitHub repo."

## Before you hit record
- In the app, confirm the header shows **Gmail connected** and **AI reader on**.
- Delete old test campaigns so the sidebar is clean (ask Claude, or leave them; they don't affect anything).
- Keep the campaign page open during the live part so replies are picked up within seconds.
