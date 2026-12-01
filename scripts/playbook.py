"""Reply playbook: run every kind of creator reply through the real engine and write docs/reply-playbook.md.

Uses the sandbox mailer and a throwaway local store (never production), and the real Gemini reader when LLM_API_KEY
is set (otherwise the rule reader). Usage:  python scripts/playbook.py   (reads .env.local if present)
"""
import datetime as dt, json, os, sys, tempfile
_env = __import__("pathlib").Path(__file__).resolve().parent.parent / ".env.local"
if _env.exists():
    for _l in _env.read_text().splitlines():
        if "=" in _l and not _l.startswith("#"):
            _k, _v = _l.split("=", 1); os.environ.setdefault(_k.strip(), _v.strip())
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "GOOGLE_CLIENT_ID"): os.environ.pop(k, None)
from pathlib import Path
from glowleaf import config, engine, store
from glowleaf.mailer import OutboxMailer
from glowleaf.samples import build_workbook

T0 = dt.datetime(2026, 12, 1, 4, 0, tzinfo=dt.timezone.utc)
CREATOR = [["C001", "Riya Kapoor", "riya@example.com", "Skincare", 10000, 14000]]
def invites(deliv="1 Reel + 2 Stories"):
    return [["INV-001", "C001", "Glow Serum Launch", "Vitamin C Glow Serum", deliv, dt.date(2026, 12, 20), "manager@example.com"]]

SCENARIOS = [
  ("Clear yes", ["Yes, I'm in! Excited to work with you."]),
  ("Not interested", ["I don't want to do this collaboration, thanks."]),
  ("Don't message me again", ["Please don't message me again."]),
  ("Polite decline, busy", ["This sounds lovely but I'm swamped with launches till January, so I'll sit this one out."]),
  ("Asks a fee within max", ["Could you do 12k? Then I'm happy to do it."]),
  ("Asks above max, then accepts max", ["I have 300k followers and another brand paid me 25k. I need 20,000.", "Fine, 14k works."]),
  ("Asks above max twice", ["I need 25k for this.", "Sorry, I can't go below 20k."]),
  ("Wants more, no number", ["Could you pay a bit more?", "Okay, 13000 then."]),
  ("Unclear, then unclear", ["Hmm, let me think about it.", "Not sure yet, depends on my schedule."]),
  ("Unclear, then yes", ["Maybe, what exactly would you need?", "Got it, yes let's do it."]),
  ("Asks exclusivity", ["Yes at 10k, but I'd need 3 months of category exclusivity."]),
  ("Ad usage", ["Count me in! One thing: you can't run my reel as a paid ad without an extra fee."]),
  ("Different deadline", ["Happy to do it, but can I post on 28 December instead?"]),
  ("Payment terms", ["Okay for 10k, but I need 50% advance before posting."]),
  ("Out of office", ["I'm out of office until 5 Dec with limited access to email. I'll reply when I'm back."]),
  ("Hinglish yes", ["Haan bilkul, kar lenge! 10k theek hai."]),
  ("Yes after the deal is closed", ["No thanks.", "Actually wait, yes I'm in!"]),
  ("Silence", []),
  ("Silence after counter", ["I need 20000."]),
]

def run(name, replies, deliv="1 Reel + 2 Stories"):
    tmp = Path(tempfile.mkdtemp()); config.DATA_DIR = tmp; store.set_store(store.FileStore(tmp))
    engine.set_mailer_factory(lambda mode: OutboxMailer()); engine.gmail_connected = lambda: False
    c = engine.upload(build_workbook(creators=CREATOR, invites=invites(deliv)), "t.xlsx", mode="sandbox", now=T0)
    cid, steps = c["id"], []
    n_out = len(c["outbox"])
    for k, text in enumerate(replies):
        out = engine.tick(cid, now=T0 + dt.timedelta(minutes=5 + k * 3), injected={"INV-001": text})
        inv = out["invites"][0]; r = (inv.get("readings") or [{}])[-1]
        new = out["outbox"][n_out:]; n_out = len(out["outbox"])
        steps.append({"reply": text, "read_as": {k2: r.get(k2) for k2 in ("intent", "fee", "terms", "source")},
                      "state": inv["state"], "on_table": inv["on_table"], "note": inv["note"],
                      "emails": [{"to": e["to"], "subject": e["subject"], "body": e["body"]} for e in new]})
    if name.startswith("Silence"):
        for m in (41, 82):
            base = 5 + 3 * len(replies)
            out = engine.tick(cid, now=T0 + dt.timedelta(minutes=base + m))
            new = out["outbox"][n_out:]; n_out = len(out["outbox"])
            steps.append({"reply": f"(no reply for {m} min)", "state": out["invites"][0]["state"], "note": out["invites"][0]["note"],
                          "emails": [{"to": e["to"], "subject": e["subject"], "body": e["body"]} for e in new]})
    final = engine.view(engine.load(cid))
    return {"name": name, "steps": steps, "summary": final["summary"]}


WHAT = {
 "Clear yes": "Confirms at the offered fee", "Not interested": "Short thank-you, closes as declined",
 "Don't message me again": "Sends nothing, ever again (also skipped in future campaigns)",
 "Polite decline, busy": "Short thank-you, closes as declined", "Asks a fee within max": "Agrees and confirms at their fee",
 "Asks above max, then accepts max": "One counter at the max (pressure ignored), then confirms",
 "Asks above max twice": "One counter at the max, then a polite no",
 "Wants more, no number": "Asks once for a number, then confirms if it is within the max",
 "Unclear, then unclear": "Asks once; still unclear is treated as a no",
 "Unclear, then yes": "Asks once (restating the offer), then confirms",
 "Asks exclusivity": "Neither yes nor no: holding note to creator, ESCALATION to manager",
 "Ad usage": "Neither yes nor no: holding note to creator, ESCALATION to manager",
 "Different deadline": "Off-brief change: holding note, ESCALATION to manager",
 "Payment terms": "Off-brief change: holding note, ESCALATION to manager",
 "Out of office": "Ignored; still waiting (the reminder and timeout still run)",
 "Hinglish yes": "Understood as a yes, confirms", "Yes after the deal is closed": "Nothing: once closed, an invitation never changes",
 "Silence": "One reminder after 40 min, closed as no response 40 min later (no email)",
 "Silence after counter": "Reminder with the max on the table, then no response",
 "Ad usage already in the brief": "Not escalated: the brief already covers ad usage, so it confirms",
}

def to_md(results):
    from glowleaf import config
    lines = ["# Reply playbook", "",
             "Every kind of creator reply, run through the real engine (`python scripts/playbook.py`). Creator Riya: standard fee",
             "₹10,000, approved max ₹14,000. Reader: " + ("Gemini, checked by code." if os.environ.get("LLM_API_KEY") else "rule reader."),
             f"Timers: reminder after {config.REMINDER_AFTER_MIN} min, closed {config.GIVE_UP_AFTER_MIN} min later.", "",
             "| # | Creator says | Read as | Desk does | Summary line |", "|---|---|---|---|---|"]
    for n, r in enumerate(results, 1):
        said = " → ".join(f"“{s['reply']}”" if not s['reply'].startswith('(') else s['reply'] for s in r["steps"]) or "(nothing)"
        read = " → ".join(((s.get("read_as") or {}).get("intent") or "–") + (f" {s['read_as']['fee']}" if (s.get('read_as') or {}).get('fee') else "")
                          + (" + " + ", ".join(t["type"] for t in s["read_as"]["terms"]) if (s.get("read_as") or {}).get("terms") else "")
                          for s in r["steps"] if s.get("read_as"))
        lines.append(f"| {n} | {said} | {read or '–'} | {WHAT.get(r['name'], '')} | `{r['summary'].replace('|', chr(92) + '|')}` |")
    lines += ["", "## The emails, word for word", ""]
    seen = set()
    for r in results:
        for s in r["steps"]:
            for e in s["emails"]:
                key = e["subject"].split(" ")[0] + e["body"][:60]
                if key in seen or e["subject"] == config.SUMMARY_SUBJECT and seen.intersection({"summary"}):
                    continue
                seen.add(key)
                if e["subject"] == config.SUMMARY_SUBJECT:
                    seen.add("summary")
                lines += [f"### {r['name']}: to {e['to']}", f"**Subject:** `{e['subject']}`", "", "```", e["body"], "```", ""]
    return "\n".join(lines)

if __name__ == "__main__":
    out = __import__("pathlib").Path(__file__).resolve().parent.parent / "docs" / "reply-playbook.md"
    results = [run(n, r) for n, r in SCENARIOS]
    results.append(run("Ad usage already in the brief", ["Sure, and yes you can use it in your ads."],
                       deliv="1 Reel + 2 Stories, incl. 30-day usage rights for paid ads"))
    out.write_text(to_md(results))
    for r in results:
        print(f"{r['name']:38s} {r['summary']}")
