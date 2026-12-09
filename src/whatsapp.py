import logging
import os
import time

import requests

from src.notify import NtfyClient


log = logging.getLogger(__name__)

CALLMEBOT_URL = "https://api.callmebot.com/whatsapp.php"
SEND_GAP_SECONDS = 3
REQUEST_TIMEOUT_SECONDS = 30
HEALTH_ALERT_BODY = "WhatsApp digest send failed, sent via ntfy instead"
_SUCCESS_MARKERS = ("message queued", "message sent")


class CallMeBotClient:
    def __init__(self, phone: str | None = None, apikey: str | None = None):
        self.phone = phone if phone is not None else os.environ.get("CALLMEBOT_PHONE", "")
        self.apikey = apikey if apikey is not None else os.environ.get("CALLMEBOT_APIKEY", "")
        self._has_sent = False

    def send(self, text: str) -> bool:
        """Send one WhatsApp message. Never raises; never logs the key or full URL."""
        if not self.phone or not self.apikey:
            log.warning("CALLMEBOT_PHONE/CALLMEBOT_APIKEY not set, skipping WhatsApp")
            return False
        if self._has_sent:
            time.sleep(SEND_GAP_SECONDS)
        self._has_sent = True
        try:
            resp = requests.get(
                CALLMEBOT_URL,
                params={"phone": self.phone, "text": text, "apikey": self.apikey},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
        except requests.RequestException as e:
            log.warning("CallMeBot request failed: %s", type(e).__name__)
            return False
        body = resp.text.lower()
        ok = resp.status_code == 200 and any(marker in body for marker in _SUCCESS_MARKERS)
        if not ok:
            log.warning("CallMeBot rejected message (HTTP %s)", resp.status_code)
        return ok


def deliver(messages: list[str]) -> str:
    """WhatsApp first. On any failure resend every message via ntfy.

    Returns "whatsapp", "ntfy" (fallback worked, health alert sent) or "failed".
    """
    client = CallMeBotClient()
    if all(client.send(message) for message in messages):
        return "whatsapp"
    ntfy = NtfyClient()
    delivered = [ntfy.send(title="Job digest", body=message) for message in messages]
    if not all(delivered):
        return "failed"
    ntfy.send(title="Job digest health", body=HEALTH_ALERT_BODY, priority=5)
    return "ntfy"
