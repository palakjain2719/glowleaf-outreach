"""Every rule, timer and wording knob in one place."""
from __future__ import annotations

import os
from pathlib import Path


def secret(name: str) -> str:
    return (os.environ.get(name) or "").strip()


ROOT = Path(__file__).resolve().parent.parent
ON_VERCEL = bool(os.environ.get("VERCEL"))
DATA_DIR = Path("/tmp/glowleaf-data") if ON_VERCEL else ROOT / "data"

BRAND = "Glowleaf Skincare"
TIMEZONE = "Asia/Kolkata"

# ---------------------------------------------------------------- timers (minutes after our last email)
# The owner wants every invitation dealt with within two hours of the upload.
# One reminder after REMINDER_AFTER_MIN of silence; NO_RESPONSE after GIVE_UP_AFTER_MIN more.
# HARD_STOP_MIN is the backstop: anything still waiting then is closed as NO_RESPONSE.
REMINDER_AFTER_MIN = int(os.environ.get("REMINDER_AFTER_MIN") or 40)
GIVE_UP_AFTER_MIN = int(os.environ.get("GIVE_UP_AFTER_MIN") or 40)
HARD_STOP_MIN = int(os.environ.get("HARD_STOP_MIN") or 115)

# ---------------------------------------------------------------- summary statuses (exact strings from the brief)
CONFIRMED, DECLINED, NO_RESPONSE, ESCALATED = "CONFIRMED", "DECLINED", "NO_RESPONSE", "ESCALATED"
SUMMARY_SUBJECT = "Creator outreach summary"
# Creator email subject. Default (chosen by the brand): "Glowleaf collaboration for <product> - [INV-001]".
# The brief asks for subjects that START with "[INV-001]"; set SUBJECT_ID_FIRST=1 to switch to
# "[INV-001] Glowleaf collaboration for <product>" without a code change.
SUBJECT_ID_FIRST = (os.environ.get("SUBJECT_ID_FIRST") or "").strip().lower() in ("1", "true", "yes")

# ---------------------------------------------------------------- off-brief asks that only the manager can decide
# If the brief (deliverables text) already mentions the topic, the ask is covered and is not escalated.
TERM_KEYWORDS = {
    "exclusivity": ["exclusiv", "non-compete", "non compete", "competitor"],
    "ad_usage_rights": ["usage right", "paid ad", "paid media", "whitelist", "boost", "reuse", "re-use",
                        "repurpose", "ads usage", "ad usage", "spark ad", "partnership ad"],
}
TERM_LABELS = {"exclusivity": "Exclusivity", "ad_usage_rights": "Right to reuse content in ads",
               "deliverables_change": "Change to the deliverables", "deadline_change": "Change to the posting deadline",
               "payment_terms": "Payment terms (advance, timing, method)", "other": "Other request"}

# ---------------------------------------------------------------- Gemini
MODEL_CANDIDATES = [m.strip() for m in (os.environ.get("GEMINI_MODELS") or
                    "gemini-flash-latest,gemini-2.5-flash,gemini-2.0-flash").split(",") if m.strip()]
GEMINI_API_VERSION = "v1beta"
THINKING_BUDGET = 0
LLM_RETRIES = 1
LLM_TEMPERATURE = 0.0

# ---------------------------------------------------------------- Google
GOOGLE_SCOPES = ["openid", "email",
                 "https://www.googleapis.com/auth/gmail.send",
                 "https://www.googleapis.com/auth/gmail.readonly"]
GOOGLE_REDIRECT_PATH = "/api/google/callback"
