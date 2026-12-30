"""Drive provider errors through the desktop backend and its real session store."""

from pathlib import Path

import pytest

from tests.e2e.core.windows._helpers import make_home, nonce, persisted_messages
from tests.e2e.core.windows._rpc import StdioGateway
from tests.fakes.fake_llm_provider import Error, FakeLLMServer, Text


pytestmark = [pytest.mark.platforms("windows"), pytest.mark.integration]


@pytest.mark.parametrize("status", [429, 503])
def test_transient_provider_failure_saves_one_reply(tmp_path: Path, status: int):
    question = nonce("RETRY-QUESTION")
    answer = nonce("RETRY-ANSWER")
    failure = Error(status, "Rate limit exceeded" if status == 429 else "Service unavailable", retry_after=2)
    with FakeLLMServer([failure, Text(answer)]) as server:
        home = make_home(tmp_path, server.base_url)
        # The shared fixture caps ordinary API calls at a single attempt.
        home.update_config(lambda cfg: cfg["agent"].update(api_max_retries=2))
        gateway = StdioGateway(home)
        try:
            reply = gateway.turn(question)
        finally:
            gateway.close()
        attempts = [record for record in server.requests if record["kind"] == "main"]
    assert answer in reply
    assert [attempt["response"] for attempt in attempts] == ["Error", "Text"]
    first, retry = attempts
    assert first["body"]["messages"] == retry["body"]["messages"]
    if status == 429:
        assert retry["t"] - first["t"] >= 1.95
    rows = persisted_messages(home)
    for role, marker in [("user", question), ("assistant", answer)]:
        assert sum(row["role"] == role and marker in (row["content"] or "") for row in rows) == 1
