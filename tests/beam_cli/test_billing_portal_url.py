"""Portal-URL removal contract (beam_billing has no hosted base).

Replaces the Portal HTTP test suite removed in Batch 2. The failure mode is
now local: every billing endpoint raises without touching the network, and
no hosted portal URL is constructed.
"""

from __future__ import annotations

import pytest

from beam_cli import beam_billing as nb


def test_beam_billing_raises_without_portal_url():
    with pytest.raises(nb.BillingError) as ei:
        nb.get_billing_state()
    assert ei.value.portal_url is None
    assert "https://portal.beam.ai" not in str(ei.value).lower()


def test_no_portal_helpers_remain():
    assert not hasattr(nb, "_absolutize_portal_url")
    assert not hasattr(nb, "_raise_for_error")
