"""Sends the digest to WhatsApp through the Unified Hub on Usama's Mac.

GitHub Actions cannot reach the Mac, so each message is posted to the private ntfy topic HUB_TOPIC. The Hub reads
that topic every 2 minutes and sends each message in full to his personal WhatsApp chat (its FORWARD_TOPICS).
"""
import logging
import os

from src.notify import NtfyClient


log = logging.getLogger(__name__)

HUB_TITLE = "Job digest"
HEALTH_ALERT_BODY = "Posting the digest for the Hub (WhatsApp) failed, sent via ntfy instead"


def hub_client() -> NtfyClient:
    """The Hub topic, read by the Hub without a token, so it is posted to without one."""
    return NtfyClient(topic=os.environ.get("HUB_TOPIC", ""), token="")


def deliver(messages: list[str]) -> str:
    """Hub (WhatsApp) first. On any failure resend every message via the usual ntfy topic.

    Returns "whatsapp" (handed to the Hub), "ntfy" (fallback worked, health alert sent) or "failed".
    """
    hub = hub_client()
    if all(hub.send(title=HUB_TITLE, body=message) for message in messages):
        return "whatsapp"
    log.warning("Hub topic post failed, falling back to ntfy")
    ntfy = NtfyClient()
    delivered = [ntfy.send(title="Job digest", body=message) for message in messages]
    if not all(delivered):
        return "failed"
    ntfy.send(title="Job digest health", body=HEALTH_ALERT_BODY, priority=5)
    return "ntfy"
