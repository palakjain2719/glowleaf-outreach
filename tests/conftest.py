import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from glowleaf import config, engine, llm, store  # noqa: E402
from glowleaf.mailer import OutboxMailer  # noqa: E402

T0 = dt.datetime(2026, 12, 1, 4, 0, tzinfo=dt.timezone.utc)


class RecordingMailer(OutboxMailer):
    """Sandbox mailer that also keeps a flat list of what was sent (to, subject, body)."""
    sent: list = []

    def send(self, to, subject, body, thread_id=None, reply_to_message_id=None):
        RecordingMailer.sent.append({"to": to, "subject": subject, "body": body})
        return super().send(to, subject, body, thread_id, reply_to_message_id)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    store.set_store(store.FileStore(tmp_path))
    llm.set_llm(None)
    RecordingMailer.sent = []
    engine.set_mailer_factory(lambda mode: RecordingMailer())
    monkeypatch.setattr(engine, "gmail_connected", lambda: False)
    yield
    engine.set_mailer_factory(None)
    llm.set_llm(None)


@pytest.fixture
def sent():
    return RecordingMailer.sent
