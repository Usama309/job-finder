from src.whatsapp import HEALTH_ALERT_BODY, deliver

HUB = "https://ntfy.sh/hub-forward-test-topic"
NTFY = "https://ntfy.sh/phone-topic"


def _env(monkeypatch, hub="hub-forward-test-topic"):
    monkeypatch.setenv("HUB_TOPIC", hub)
    monkeypatch.setenv("NTFY_TOPIC", "phone-topic")
    monkeypatch.setenv("NTFY_TOKEN", "phone-token")


def test_deliver_posts_every_message_to_the_hub_topic_without_token(monkeypatch, responses):
    _env(monkeypatch)
    responses.post(HUB, status=200)
    assert deliver(["part 1", "part 2"]) == "whatsapp"
    sent = [c.request for c in responses.calls]
    assert [r.body for r in sent] == [b"part 1", b"part 2"]
    assert all(r.headers["Title"] == "Job digest" for r in sent)
    assert all("Authorization" not in r.headers for r in sent)


def test_deliver_falls_back_to_ntfy_with_health_alert(monkeypatch, responses):
    _env(monkeypatch)
    responses.post(HUB, status=500)
    responses.post(NTFY, status=200)
    assert deliver(["a", "b"]) == "ntfy"
    ntfy_calls = [c.request for c in responses.calls if c.request.url == NTFY]
    assert [r.body for r in ntfy_calls] == [b"a", b"b", HEALTH_ALERT_BODY.encode()]
    assert ntfy_calls[-1].headers["Priority"] == "5"
    assert ntfy_calls[0].headers["Authorization"] == "Bearer phone-token"


def test_deliver_without_hub_topic_goes_to_ntfy(monkeypatch, responses):
    _env(monkeypatch, hub="")
    responses.post(NTFY, status=200)
    assert deliver(["only"]) == "ntfy"
    assert all(c.request.url == NTFY for c in responses.calls)


def test_deliver_reports_failed_when_both_fail(monkeypatch, responses):
    _env(monkeypatch)
    responses.post(HUB, status=500)
    responses.post(NTFY, status=500)
    assert deliver(["x"]) == "failed"
