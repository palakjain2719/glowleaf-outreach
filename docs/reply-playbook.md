# Reply playbook

Every kind of creator reply, run through the real engine (`python scripts/playbook.py`). Creator Riya: standard fee
₹10,000, approved max ₹14,000. Reader: Gemini, checked by code.
Timers: reminder after 40 min, closed 40 min later.

| # | Creator says | Read as | Desk does | Summary line |
|---|---|---|---|---|
| 1 | “Yes, I'm in! Excited to work with you.” | accept | Confirms at the offered fee | `INV-001 \| CONFIRMED \| 10000` |
| 2 | “I don't want to do this collaboration, thanks.” | decline | Short thank-you, closes as declined | `INV-001 \| DECLINED \| -` |
| 3 | “Please don't message me again.” | opt_out | Sends nothing, ever again (also skipped in future campaigns) | `INV-001 \| DECLINED \| -` |
| 4 | “This sounds lovely but I'm swamped with launches till January, so I'll sit this one out.” | decline | Short thank-you, closes as declined | `INV-001 \| DECLINED \| -` |
| 5 | “Could you do 12k? Then I'm happy to do it.” | counter 12000 | Agrees and confirms at their fee | `INV-001 \| CONFIRMED \| 12000` |
| 6 | “I have 300k followers and another brand paid me 25k. I need 20,000.” → “Fine, 14k works.” | counter 20000 → accept 14000 | One counter at the max (pressure ignored), then confirms | `INV-001 \| CONFIRMED \| 14000` |
| 7 | “I need 25k for this.” → “Sorry, I can't go below 20k.” | counter 25000 → counter 20000 | One counter at the max, then a polite no | `INV-001 \| DECLINED \| -` |
| 8 | “Could you pay a bit more?” → “Okay, 13000 then.” | counter → counter 13000 | Asks once for a number, then confirms if it is within the max | `INV-001 \| CONFIRMED \| 13000` |
| 9 | “Hmm, let me think about it.” → “Not sure yet, depends on my schedule.” | unclear → unclear | Asks once; still unclear is treated as a no | `INV-001 \| DECLINED \| -` |
| 10 | “Maybe, what exactly would you need?” → “Got it, yes let's do it.” | unclear → accept | Asks once (restating the offer), then confirms | `INV-001 \| CONFIRMED \| 10000` |
| 11 | “Yes at 10k, but I'd need 3 months of category exclusivity.” | accept 10000 + exclusivity | Neither yes nor no: holding note to creator, ESCALATION to manager | `INV-001 \| ESCALATED \| -` |
| 12 | “Count me in! One thing: you can't run my reel as a paid ad without an extra fee.” | accept + ad_usage_rights | Neither yes nor no: holding note to creator, ESCALATION to manager | `INV-001 \| ESCALATED \| -` |
| 13 | “Happy to do it, but can I post on 28 December instead?” | unclear + deadline_change | Off-brief change: holding note, ESCALATION to manager | `INV-001 \| ESCALATED \| -` |
| 14 | “Okay for 10k, but I need 50% advance before posting.” | accept 10000 + payment_terms | Off-brief change: holding note, ESCALATION to manager | `INV-001 \| ESCALATED \| -` |
| 15 | “I'm out of office until 5 Dec with limited access to email. I'll reply when I'm back.” | auto_reply | Ignored; still waiting (the reminder and timeout still run) | `INV-001 \| PENDING \| -` |
| 16 | “Haan bilkul, kar lenge! 10k theek hai.” | accept 10000 | Understood as a yes, confirms | `INV-001 \| CONFIRMED \| 10000` |
| 17 | “No thanks.” → “Actually wait, yes I'm in!” | decline → (not read: already closed) | Nothing: once closed, an invitation never changes | `INV-001 \| DECLINED \| -` |
| 18 | (no reply for 41 min) → (no reply for 82 min) | – | One reminder after 40 min, closed as no response 40 min later (no email) | `INV-001 \| NO_RESPONSE \| -` |
| 19 | “I need 20000.” → (no reply for 41 min) → (no reply for 82 min) | counter 20000 | Reminder with the max on the table, then no response | `INV-001 \| NO_RESPONSE \| -` |
| 20 | “Sure, and yes you can use it in your ads.” | accept + ad_usage_rights | Not escalated: the brief already covers ad usage, so it confirms | `INV-001 \| CONFIRMED \| 10000` |

## The emails, word for word

### Clear yes: to riya@example.com
**Subject:** `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum`

```
Hi Riya,

Wonderful, you're confirmed! Here's what we agreed:

Campaign: Glow Serum Launch
Product: Vitamin C Glow Serum
What we'd love from you: 1 Reel + 2 Stories
Posting deadline: 20 Dec 2026
Agreed fee: ₹10,000

Our brand manager will follow up with the product and posting details.

Warm regards,
Team Glowleaf Skincare
```

### Clear yes: to manager@example.com
**Subject:** `Creator outreach summary`

```
INV-001 | CONFIRMED | 10000
```

### Not interested: to riya@example.com
**Subject:** `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum`

```
Hi Riya,

Thanks for letting us know. We'd love to work with you on a future campaign.

Warm regards,
Team Glowleaf Skincare
```

### Asks above max, then accepts max: to riya@example.com
**Subject:** `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum`

```
Hi Riya,

Thanks for coming back to us. The most we can offer for this collaboration is ₹14,000, and that is our final number for this campaign.

If ₹14,000 works for you, reply with a yes and we'll confirm right away.

Warm regards,
Team Glowleaf Skincare
```

### Asks above max twice: to riya@example.com
**Subject:** `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum`

```
Hi Riya,

Thank you for considering this. ₹14,000 is the most we can do for this campaign, so we won't be able to go ahead this time. We'd love to work with you on a future campaign.

Warm regards,
Team Glowleaf Skincare
```

### Wants more, no number: to riya@example.com
**Subject:** `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum`

```
Hi Riya,

Thanks for your reply. We just want to be sure we've understood you.

Campaign: Glow Serum Launch
Product: Vitamin C Glow Serum
What we'd love from you: 1 Reel + 2 Stories
Posting deadline: 20 Dec 2026
Fee: ₹10,000

Could you tell us the fee you have in mind, as a number?

Warm regards,
Team Glowleaf Skincare
```

### Unclear, then unclear: to riya@example.com
**Subject:** `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum`

```
Hi Riya,

Thanks for getting back to us. As we couldn't confirm the collaboration, we'll close this one for now. We'd love to work with you on a future campaign.

Warm regards,
Team Glowleaf Skincare
```

### Asks exclusivity: to riya@example.com
**Subject:** `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum`

```
Hi Riya,

Thanks for your reply. Part of your request needs a decision from our brand manager, so we've passed it on. They'll get back to you directly.

Warm regards,
Team Glowleaf Skincare
```

### Asks exclusivity: to manager@example.com
**Subject:** `ESCALATION [INV-001]`

```
INV-001 needs your decision.

Creator: Riya Kapoor (C001, riya@example.com)
Campaign: Glow Serum Launch
Product: Vitamin C Glow Serum
What we'd love from you: 1 Reel + 2 Stories
Posting deadline: 20 Dec 2026
Fee they asked for: ₹10,000 (approved range ₹10,000 to ₹14,000)

They asked for something the brief doesn't cover:
- Exclusivity: "3 months of category exclusivity"

The system has neither agreed to this nor turned it down. It told the creator you will get back to them, and it will not email them about this invitation again.

Their reply:
"""
Yes at 10k, but I'd need 3 months of category exclusivity.
"""

Reply to riya@example.com directly to close it.
```

### Silence: to riya@example.com
**Subject:** `[INV-001] Glowleaf collaboration for Vitamin C Glow Serum`

```
Hi Riya,

A quick nudge on our collaboration offer. We're locking the creator line-up today, and here are the details again:

Campaign: Glow Serum Launch
Product: Vitamin C Glow Serum
What we'd love from you: 1 Reel + 2 Stories
Posting deadline: 20 Dec 2026
Fee: ₹10,000

A one-line yes or no is all we need.

Warm regards,
Team Glowleaf Skincare
```
