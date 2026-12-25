"""Tests for gateway/wake.py — push capability and internal event admission."""

from gateway.config import Platform
from gateway.platforms.event import MessageEvent, MessageType
from gateway.session import SessionSource
from gateway.wake import adapter_supports_push, admit_internal_event, WakeNotAccepted
import pytest


class PushAdapter:
    """Default adapter shape — no supports_async_delivery attribute."""

    def __init__(self, *, accept: bool = True):
        self.handled = []
        self.accept = accept

    async def handle_message(self, event):
        self.handled.append(event)
        event._gateway_accepted = self.accept


class NonPushAdapter:
    supports_async_delivery = False


def test_adapter_supports_push_default_true():
    assert adapter_supports_push(PushAdapter()) is True
    assert adapter_supports_push(NonPushAdapter()) is False


@pytest.mark.asyncio
async def test_admit_internal_event_requires_acceptance():
    source = SessionSource(platform=Platform.TELEGRAM, chat_id="chat-1", chat_type="group")
    event = MessageEvent(text="wake", message_type=MessageType.TEXT, source=source, internal=True)
    ok = PushAdapter(accept=True)
    await admit_internal_event(ok, event)
    assert len(ok.handled) == 1

    rejected = PushAdapter(accept=False)
    with pytest.raises(WakeNotAccepted):
        await admit_internal_event(rejected, event)
