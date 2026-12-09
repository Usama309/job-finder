import pytest

from src.whatsapp import CallMeBotClient, deliver

URL = "https://api.callmebot.com/whatsapp.php"


@pytest.fixture(autouse=True)
def no_sleep(mocker):
    return mocker.patch("src.whatsapp.time.sleep")


def test_callmebot_200_with_error_body_is_failure(responses):
    responses.get(URL, body="APIKey is invalid", status=200)
    assert CallMeBotClient("+920000000000", "bad").send("hi") is False


def test_callmebot_queued_is_success(responses):
    responses.get(URL, body="Message queued. You will receive it in a few seconds.", status=200)
    assert CallMeBotClient("+920000000000", "k").send("hi") is True


def test_callmebot_message_sent_is_success(responses):
    responses.get(URL, body="Message SENT", status=200)
    assert CallMeBotClient("+920000000000", "k").send("hi") is True


def test_callmebot_non_200_is_failure(responses):
    responses.get(URL, body="Message queued", status=500)
    assert CallMeBotClient("+920000000000", "k").send("hi") is False


def test_callmebot_network_error_returns_false_without_leaking_key(responses, caplog):
    import requests

    responses.get(URL, body=requests.ConnectionError(f"boom {URL}?apikey=SECRETKEY"))
    assert CallMeBotClient("+920000000000", "SECRETKEY").send("hi") is False
    assert "SECRETKEY" not in caplog.text


def test_callmebot_without_credentials_makes_no_request(responses, monkeypatch):
    monkeypatch.delenv("CALLMEBOT_PHONE", raising=False)
    monkeypatch.delenv("CALLMEBOT_APIKEY", raising=False)
    assert CallMeBotClient().send("hi") is False
    assert len(responses.calls) == 0


def test_callmebot_reads_env(responses, monkeypatch):
    monkeypatch.setenv("CALLMEBOT_PHONE", "+921111111111")
    monkeypatch.setenv("CALLMEBOT_APIKEY", "envkey")
    responses.get(URL, body="Message queued")
    assert CallMeBotClient().send("hello") is True
    query = responses.calls[0].request.params
    assert query["phone"] == "+921111111111" and query["apikey"] == "envkey" and query["text"] == "hello"


def test_consecutive_sends_wait_three_seconds(responses, no_sleep):
    responses.get(URL, body="Message queued")
    client = CallMeBotClient("+920000000000", "k")
    client.send("a")
    no_sleep.assert_not_called()
    client.send("b")
    no_sleep.assert_called_once_with(3)


def test_deliver_all_whatsapp(mocker):
    send = mocker.patch.object(CallMeBotClient, "send", return_value=True)
    ntfy = mocker.patch("src.whatsapp.NtfyClient")
    assert deliver(["a", "b"]) == "whatsapp"
    assert send.call_count == 2
    ntfy.return_value.send.assert_not_called()


def test_deliver_falls_back_to_ntfy(mocker):
    mocker.patch.object(CallMeBotClient, "send", return_value=False)
    ntfy = mocker.patch("src.whatsapp.NtfyClient")
    assert deliver(["a", "b"]) == "ntfy"
    assert ntfy.return_value.send.call_count == 3
    ntfy.return_value.send.assert_any_call(title="Job digest", body="a")
    ntfy.return_value.send.assert_called_with(
        title="Job digest health", body="WhatsApp digest send failed, sent via ntfy instead", priority=5
    )


def test_deliver_stops_whatsapp_at_first_failure_and_sends_all_via_ntfy(mocker):
    send = mocker.patch.object(CallMeBotClient, "send", side_effect=[True, False, True])
    ntfy = mocker.patch("src.whatsapp.NtfyClient")
    assert deliver(["a", "b", "c"]) == "ntfy"
    assert send.call_count == 2
    assert ntfy.return_value.send.call_count == 4


def test_deliver_returns_failed_when_ntfy_also_fails(mocker):
    mocker.patch.object(CallMeBotClient, "send", return_value=False)
    ntfy = mocker.patch("src.whatsapp.NtfyClient")
    ntfy.return_value.send.return_value = False
    assert deliver(["a", "b"]) == "failed"
    assert ntfy.return_value.send.call_count == 2


def test_deliver_without_credentials_uses_ntfy(mocker, monkeypatch, responses):
    monkeypatch.delenv("CALLMEBOT_PHONE", raising=False)
    monkeypatch.delenv("CALLMEBOT_APIKEY", raising=False)
    ntfy = mocker.patch("src.whatsapp.NtfyClient")
    assert deliver(["a"]) == "ntfy"
    assert len(responses.calls) == 0
    assert ntfy.return_value.send.call_count == 2
