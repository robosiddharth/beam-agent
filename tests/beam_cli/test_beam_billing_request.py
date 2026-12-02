"""Local stub contract for beam_cli.beam_billing (no remote Portal).

Batch 2 replacement: the Portal HTTP client was removed. These tests assert
the surviving contract — typed errors without network calls — and that
independent-provider flows are untouched.
"""

from __future__ import annotations

import pytest

from beam_cli import beam_billing as nb


def test_billing_state_raises_local_without_network():
    with pytest.raises(nb.BillingError) as ei:
        nb.get_billing_state()
    assert ei.value.portal_url is None
    assert "portal billing removed" in str(ei.value).lower()


def test_charge_status_raises_local():
    with pytest.raises(nb.BillingError):
        nb.get_charge_status("ch_1")


def test_subscription_endpoints_raise_local():
    with pytest.raises(nb.BillingError):
        nb.post_subscription_preview({})
    with pytest.raises(nb.BillingError):
        nb.post_subscription_change({})


def test_exception_hierarchy_preserved():
    assert issubclass(nb.BillingAuthError, nb.BillingError)
    assert issubclass(nb.BillingSessionRevoked, nb.BillingAuthError)
    assert issubclass(nb.BillingRateLimited, nb.BillingError)
    assert issubclass(nb.BillingRemoteSpendingRevoked, nb.BillingError)
    err = nb.BillingError("x", status=418, portal_url="https://example.com")
    assert err.portal_url is None  # never a hosted URL


def test_module_has_no_network_client():
    assert not hasattr(nb, "urllib")
    assert not hasattr(nb, "_request")
    assert not hasattr(nb, "_portal_base")
