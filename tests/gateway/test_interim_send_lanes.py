"""Regression: every gateway-side mid-turn send lane is marked interim
(PR 85796 review, B5 + heartbeat/inactivity findings).

Seal-interception on stream-is-the-message adapters converts the first
unmarked send to an armed (chat, turn) key into draft(final=true). The
consumer's own interim lanes (commentary, tail flush) were marked, but
four gateway-side lanes that fire DURING a streaming turn were not:

  - long-running heartbeat ("⏳ Working — N min"), default every 180s
  - inactivity warning ("⚠️ No activity …")
  - plain-text approval fallback (button lane failed)
  - background-review notice

Live probe: the 3-minute heartbeat sealed the live stream with status
text; the real final then posted as a duplicate, and later frames were
silently swallowed by the seal tombstone.

These tests pin the helper's contract and the adapter-level behavior for
a heartbeat-shaped send; the lane wiring itself is a one-line metadata
wrap per call site (grep `_interim_metadata(` in gateway/run.py).
"""

import pytest

from gateway.run import _interim_metadata


class RecordingTransport:
    def __init__(self):
        self.ops = []

    async def send_outbound(self, payload, platform=None):
        self.ops.append(dict(payload))
        return {"success": True, "message_id": "m.1"}


class TestInterimMetadataHelper:


    def test_does_not_mutate_input(self):
        src = {"thread_id": "t1"}
        _interim_metadata(src)
        assert "_interim_send" not in src
