"""A guest kept for connectors only never serves inference through the credential pool.

A guest that carried inference in a build with the free-tier launch gate leaves a ``device_code``
row in ``credential_pool.beam``. In a process without the gate (plain CLI, gateway) the pool must
drop that row instead of handing its welcome-host token to the runtime.
"""

from beam_cli import anon_auth
from tests.beam_cli.anon_portal import install_portal


def test_guest_pool_row_is_dropped_when_the_free_tier_is_off(monkeypatch, tmp_path):
    from agent.credential_pool import load_pool
    from beam_cli.auth_beam import resolve_beam_runtime_credentials

    install_portal(monkeypatch, tmp_path)
    assert anon_auth.is_guest_state(anon_auth.ensure_portal_identity(explicit=True))
    resolve_beam_runtime_credentials()  # the guest now carries an inference token
    assert any(e.source == "device_code" for e in load_pool("beam").entries())

    monkeypatch.delenv("BEAM_GUEST_ONBOARDING")

    assert not any(e.source == "device_code" for e in load_pool("beam").entries())
    assert anon_auth.has_guest()
