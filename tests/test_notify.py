import os
import responses
from src.notify import NtfyClient


@responses.activate
def test_ntfy_posts_to_topic(monkeypatch):
    monkeypatch.setenv("NTFY_TOPIC", "test-topic")
    responses.add(responses.POST, "https://ntfy.sh/test-topic", status=200)
    NtfyClient().send(title="hello", body="world")
    assert len(responses.calls) == 1
    req = responses.calls[0].request
    assert req.headers["Title"] == "hello"
    assert req.body == b"world"


@responses.activate
def test_ntfy_uses_max_priority_on_failure(monkeypatch):
    monkeypatch.setenv("NTFY_TOPIC", "test-topic")
    responses.add(responses.POST, "https://ntfy.sh/test-topic", status=200)
    NtfyClient().send(title="all failed", body="x", priority=5)
    assert responses.calls[0].request.headers["Priority"] == "5"


@responses.activate
def test_ntfy_swallows_errors(monkeypatch):
    """ntfy failure must not crash the run."""
    monkeypatch.setenv("NTFY_TOPIC", "test-topic")
    responses.add(responses.POST, "https://ntfy.sh/test-topic", status=500)
    NtfyClient().send(title="t", body="b")  # must not raise


def test_redact_masks_url_password():
    from src.notify import redact
    out = redact("connect failed postgresql://user:s3cret@db.host:5432/postgres")
    assert "s3cret" not in out
    assert "postgresql://***@db.host:5432/postgres" in out


def test_redact_masks_env_secret_value(monkeypatch):
    from src.notify import redact
    monkeypatch.setenv("RAPIDAPI_KEY", "abc123key")
    assert redact("bad header abc123key rejected") == "bad header *** rejected"


def test_redact_leaves_normal_text_unchanged(monkeypatch):
    from src.notify import redact
    monkeypatch.delenv("RAPIDAPI_KEY", raising=False)
    assert redact("KeyError: 'title' at https://example.com/a") == "KeyError: 'title' at https://example.com/a"


def test_redact_env_url_secret_with_at_in_password(monkeypatch):
    from src.notify import redact
    url = "postgresql://u:p@ss@db.host:5432/postgres"
    monkeypatch.setenv("SUPABASE_DB_URL", url)
    assert "p@ss" not in redact(f"failed for {url}")


def test_redact_percent_encoded_secret(monkeypatch):
    from src.notify import redact
    monkeypatch.setenv("RAPIDAPI_KEY", "key with/slash+plus")
    out = redact("GET ?k=key%20with%2Fslash%2Bplus and ?k=key+with%2Fslash%2Bplus")
    assert "slash" not in out


def test_redact_decoded_db_password_alone(monkeypatch):
    from src.notify import redact
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://u:pa%40ss%2Fword@db.host:5432/postgres")
    assert "pa@ss/word" not in redact("auth failed, password pa@ss/word rejected")


def test_redact_userinfo_with_unencoded_at(monkeypatch):
    from src.notify import redact
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    assert redact("postgresql://u:p@ss@host:5432/db") == "postgresql://***@host:5432/db"


def test_redact_skips_tiny_secret(monkeypatch):
    from src.notify import redact
    monkeypatch.setenv("NTFY_TOKEN", "ab")
    assert redact("cab table") == "cab table"


def test_ntfy_send_returns_true_on_2xx(monkeypatch, responses):
    monkeypatch.setenv("NTFY_TOPIC", "test-topic")
    responses.post("https://ntfy.sh/test-topic", status=200)
    assert NtfyClient().send(title="t", body="b") is True


def test_ntfy_send_returns_false_without_topic_and_makes_no_call(monkeypatch, responses):
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    assert NtfyClient().send(title="t", body="b") is False
    assert len(responses.calls) == 0


def test_ntfy_send_returns_false_on_500(monkeypatch, responses):
    monkeypatch.setenv("NTFY_TOPIC", "test-topic")
    responses.post("https://ntfy.sh/test-topic", status=500)
    assert NtfyClient().send(title="t", body="b") is False


def test_redact_masks_hub_and_ntfy_topics(monkeypatch):
    from src.notify import redact
    monkeypatch.setenv("HUB_TOPIC", "hub-topic-abc")
    monkeypatch.setenv("NTFY_TOPIC", "secret-topic-xyz")
    out = redact("post to hub-topic-abc and secret-topic-xyz failed")
    assert "hub-topic-abc" not in out and "secret-topic-xyz" not in out
