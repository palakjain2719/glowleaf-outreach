# What we took from reviewing another Glowleaf build ("Creator Desk")

We tested a classmate-style build at glowleaf-creator-desk-two.vercel.app on 1 Dec 2026 (2 broken files, a 6-creator
file, 9 replies). We did not change it. These are the gaps we found and what this build does about each.

| Gap seen | Why it costs marks | What this build does | Test |
|---|---|---|---|
| "Count me in! ...you can't run my reel as a paid ad" was CONFIRMED | Brief: off-brief asks (ad usage, exclusivity) must go to the manager, never agreed | Broad ad-usage / exclusivity patterns + a code safety net that adds the term even if the AI misses it | `test_reader_rules.py::test_one_reply_outcomes`, `test_llm_missing_ad_term_is_caught_by_code` |
| "Not this time, I'm fully booked" read as unclear; bare "No." logged as unclear | Wastes the one clarification; wrong reason in the log | Decline phrases cover "not this time", "fully booked", a bare "No." | same |
| No AI key in production ("keyword rules") | Real replies are messy | Gemini reads replies when `LLM_API_KEY` is set; the rule reader is the fallback, and code checks every AI answer (fee must appear in the text, opt-out always wins) | `test_llm_*` |
| Email mode "Record only", no inbound address | Brief: creators are reachable by email only | Live mode sends from Gmail and reads replies from the same threads (or any email whose subject has the invite ID) | `mailer.GmailMailer` |
| Escalation subject `[INV-004] ESCALATION [INV-004]: ...` | Brief gives the subject exactly: `ESCALATION [INV-004]` | Exactly `ESCALATION [INV-004]` | `test_engine.py::test_full_campaign` |
| Product column not used | Creators should know what they are posting about | Product appears in the offer and confirmation | `test_full_campaign` |
| Settings page editable by anyone | A visitor can change timers or email mode mid-grading | No settings page: timers come from env vars; Gmail connect needs `OPERATOR_KEY` | - |
| Seeded campaigns from another brand in the sidebar | Looks unfinished to a reviewer | No seed data | - |
| Reminder after 2 min in production | Fine for a demo, but not the brief's two-hour shape | 40 / 40 min, hard stop at 115 min (all inside two hours); sandbox has "Skip ahead" for demos | `test_hard_stop_closes_everything_within_two_hours` |

What Creator Desk did well, and we kept: every file error listed by row in one go and emailed to the manager;
nothing sent on a bad file; one counter at the max then a polite no; "reply as creator" for testing without email;
the exact summary line format.
