"""Regression tests for _apply_profile_override BEAM_HOME guard (issue #22502).

When BEAM_HOME is set to the beam root (e.g. systemd hardcodes
BEAM_HOME=/root/.beam), _apply_profile_override must still read
active_profile and update BEAM_HOME to the profile directory.

When BEAM_HOME is already a profile directory (.../profiles/<name>),
_apply_profile_override must trust it and return without re-reading
active_profile (child-process inheritance contract).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest


@pytest.fixture(autouse=True)
def _platform_home(tmp_path, monkeypatch):
    monkeypatch.setattr("beam_constants._get_platform_default_beam_home", lambda: tmp_path / ".beam")


def _run_apply_profile_override(
    tmp_path, monkeypatch, *, beam_home: str | None, active_profile: str | None,
    argv: list[str] | None = None, extra_env: dict[str, str] | None = None,
    create_active_profile: bool = True,
):
    """Run _apply_profile_override in isolation.

    Returns the value of os.environ["BEAM_HOME"] after the call,
    or None if unset.
    """
    beam_root = tmp_path / ".beam"
    beam_root.mkdir(parents=True, exist_ok=True)

    if active_profile is not None:
        (beam_root / "active_profile").write_text(active_profile, encoding="utf-8")

    if create_active_profile and active_profile and active_profile != "default":
        (beam_root / "profiles" / active_profile).mkdir(parents=True, exist_ok=True)
        (beam_root / "profiles" / active_profile / "config.yaml").write_text(
            "{}\n", encoding="utf-8")  # identity marker

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    if beam_home is not None:
        monkeypatch.setenv("BEAM_HOME", beam_home)
    else:
        monkeypatch.delenv("BEAM_HOME", raising=False)

    monkeypatch.setattr(sys, "argv", argv or ["beam", "gateway", "start"])

    # Scrub supervisor markers the host environment may carry (systemd-run
    # CI runners export INVOCATION_ID) so each test controls them explicitly.
    for var in (
        "BEAM_SUPERVISED_CHILD",
        "BEAM_S6_SUPERVISED_CHILD",
        "INVOCATION_ID",
        "BEAM_GATEWAY_EXTERNAL_SUPERVISOR",
    ):
        monkeypatch.delenv(var, raising=False)

    for key, value in (extra_env or {}).items():
        monkeypatch.setenv(key, value)

    from beam_cli.main import _apply_profile_override
    _apply_profile_override()

    return os.environ.get("BEAM_HOME")


@pytest.mark.parametrize("argv", [
    ["beam", "profile", "list"],
    ["beam", "profile", "use", "default"],
    ["beam", "uninstall"],
    ["beam", "uninstall", "--dry-run"],
    ["beam", "uninstall", "--help"],
])
@pytest.mark.parametrize("exported_home", [False, True])
def test_missing_sticky_profile_allows_recovery_commands(
    tmp_path, monkeypatch, capsys, argv, exported_home,
):
    root = tmp_path / ".beam"
    result = _run_apply_profile_override(
        tmp_path, monkeypatch, beam_home=str(root) if exported_home else None,
        active_profile="ray",
        create_active_profile=False, argv=argv,
    )

    assert result == str(root)
    assert "saved profile 'ray' no longer exists; running this recovery command" in capsys.readouterr().err
    if argv[1:3] == ["profile", "use"]:
        from beam_cli.profile_cmd import cmd_profile

        cmd_profile(SimpleNamespace(profile_action="use", profile_name="default"))
        assert not (root / "active_profile").exists()
    else:
        assert (root / "active_profile").read_text(encoding="utf-8-sig") == "ray"


@pytest.mark.parametrize("argv, expect_hint", [
    (["beam", "chat"], True),
    (["beam", "uninstall", "--data"], True),
    (["beam", "uninstall", "--dat", "--yes"], True),
    (["beam", "uninstall", "--full", "--yes"], True),
    (["beam", "uninstall", "--fu"], True),
    (["beam", "uninstall", "--full", "--data"], True),
    (["beam", "-p", "ray", "uninstall"], False),  # explicit -p keeps the create hint
])
def test_missing_profile_still_blocks_other_or_explicit_commands(
    tmp_path, monkeypatch, capsys, argv, expect_hint,
):
    with pytest.raises(SystemExit) as exc:
        _run_apply_profile_override(
            tmp_path, monkeypatch, beam_home=str(tmp_path / ".beam"),
            active_profile="ray", create_active_profile=False, argv=argv,
        )
    assert exc.value.code == 1
    assert ("beam profile use default" in capsys.readouterr().err) is expect_hint


class TestApplyProfileOverrideBeamHomeGuard:
    """Regression guard for issue #22502.

    Verifies that BEAM_HOME pointing to the beam root does NOT suppress
    the active_profile check, while BEAM_HOME already pointing to a
    profile directory IS trusted as-is.
    """

    def test_beam_home_at_root_with_active_profile_is_redirected(
        self, tmp_path, monkeypatch
    ):
        """BEAM_HOME=/root/.beam + active_profile=coder must redirect
        BEAM_HOME to .../profiles/coder.

        Bug scenario from #22502: systemd sets BEAM_HOME to the beam root
        and the user switches to a profile via `beam profile use`.
        Before the fix, the guard returned early and active_profile was ignored.
        """
        beam_root = tmp_path / ".beam"
        beam_root.mkdir(parents=True, exist_ok=True)

        result = _run_apply_profile_override(
            tmp_path,
            monkeypatch,
            beam_home=str(beam_root),
            active_profile="coder",
        )

        assert result is not None, "BEAM_HOME must be set after profile redirect"
        assert "profiles" in result, (
            f"Expected BEAM_HOME to point into profiles/ dir, got: {result!r}"
        )
        assert result.endswith("coder"), (
            f"Expected BEAM_HOME to end with 'coder', got: {result!r}"
        )


    @pytest.mark.platforms("posix")
    def test_sudo_explicit_profile_resolves_invoking_users_profile(self, tmp_path, monkeypatch):
        """sudo elias ... should resolve `-p elias` under SUDO_USER, not root."""
        root_home = tmp_path / "root"
        user_home = tmp_path / "home" / "beam"
        profile_dir = user_home / ".beam" / "profiles" / "elias"
        profile_dir.mkdir(parents=True, exist_ok=True)
        (profile_dir / "config.yaml").write_text(
            "{}\n", encoding="utf-8")  # identity marker: a bare dir does not resolve
        (root_home / ".beam").mkdir(parents=True, exist_ok=True)

        monkeypatch.setattr(Path, "home", lambda: root_home)
        monkeypatch.setenv("SUDO_USER", "beam")
        monkeypatch.delenv("BEAM_HOME", raising=False)
        monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
        monkeypatch.setattr(sys, "argv", ["beam", "-p", "elias", "gateway", "install", "--system"])

        import pwd

        monkeypatch.setattr(pwd, "getpwnam", lambda name: SimpleNamespace(pw_dir=str(user_home)))

        from beam_cli.main import _apply_profile_override, _resolve_sudo_user_profile_env
        _apply_profile_override()

        assert os.environ.get("BEAM_HOME") == str(profile_dir)
        assert sys.argv == ["beam", "gateway", "install", "--system"]
        # Same identity gate as ``-p`` without sudo: a marker-less shell is not a profile.
        (user_home / ".beam" / "profiles" / "ghost" / "cron").mkdir(parents=True)
        assert _resolve_sudo_user_profile_env("ghost") is None




class TestSupervisedChildIgnoresStickyProfile:
    """The reserved default gateway s6 slot must not follow active_profile.

    Inside the Docker s6 image the ``gateway-default`` service slot runs a
    bare ``beam gateway run`` (no ``-p``) to mean "the root BEAM_HOME
    profile". The run-script exports ``BEAM_S6_SUPERVISED_CHILD=1``.
    Without a guard, ``_apply_profile_override`` would read the sticky
    ``active_profile`` file (set by e.g. the dashboard profile switcher) and
    redirect the reserved default gateway into that profile — producing a
    duplicate gateway for the active profile and no real default gateway.
    """


    def test_non_supervised_run_still_follows_active_profile(
        self, tmp_path, monkeypatch
    ):
        """Without the sentinel, a normal `beam gateway run` still honors
        active_profile — the guard is scoped strictly to supervised children."""
        result = _run_apply_profile_override(
            tmp_path,
            monkeypatch,
            beam_home=None,
            active_profile="briefer",
            argv=["beam", "gateway", "run"],
        )

        assert result is not None
        assert result.endswith("briefer")

    def test_supervised_named_profile_flag_still_wins(self, tmp_path, monkeypatch):
        """A supervised named-profile slot passes ``-p <name>`` explicitly;
        that must still resolve (the sentinel guard only skips the sticky
        active_profile fallback, never an explicit flag)."""
        beam_root = tmp_path / ".beam"
        beam_root.mkdir(parents=True, exist_ok=True)
        (beam_root / "active_profile").write_text("briefer", encoding="utf-8")
        for name in ("briefer", "coder"):
            (beam_root / "profiles" / name).mkdir(parents=True, exist_ok=True)
            (beam_root / "profiles" / name / "config.yaml").write_text(
                "{}\n", encoding="utf-8")  # identity marker

        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        monkeypatch.delenv("BEAM_HOME", raising=False)
        monkeypatch.setenv("BEAM_S6_SUPERVISED_CHILD", "1")
        monkeypatch.setattr(sys, "argv", ["beam", "-p", "coder", "gateway", "run"])

        from beam_cli.main import _apply_profile_override
        _apply_profile_override()

        result = os.environ.get("BEAM_HOME")
        assert result is not None
        assert result.endswith("coder")



class TestGeneralizedSupervisorMarkers:
    """Regression tests for issue #74872.

    A systemd/launchd/Scheduled-Task supervised gateway launch pins its
    profile identity via the unit's BEAM_HOME (root home for the default
    profile). It must NEVER follow the sticky ``active_profile`` file —
    otherwise the default-profile gateway silently assumes another profile's
    identity (logs + Telegram bot token) and double-polls that profile's
    token. Markers: BEAM_SUPERVISED_CHILD (generalized, exported by
    generated units), INVOCATION_ID (systemd, gateway commands only), and
    BEAM_GATEWAY_EXTERNAL_SUPERVISOR (explicit opt-in).
    """

    def _root_home(self, tmp_path):
        beam_root = tmp_path / ".beam"
        beam_root.mkdir(parents=True, exist_ok=True)
        return beam_root

    def test_supervised_child_marker_skips_active_profile(
        self, tmp_path, monkeypatch
    ):
        """BEAM_SUPERVISED_CHILD=1 + root BEAM_HOME must keep the
        default profile's home even when active_profile names another
        profile (the #74872 identity-assumption vector)."""
        beam_root = self._root_home(tmp_path)
        result = _run_apply_profile_override(
            tmp_path,
            monkeypatch,
            beam_home=str(beam_root),
            active_profile="telegram_nick",
            argv=["beam", "gateway", "run"],
            extra_env={"BEAM_SUPERVISED_CHILD": "1"},
        )
        assert result == str(beam_root), (
            f"supervised default gateway was redirected to {result!r}"
        )

    def test_systemd_invocation_id_skips_active_profile_for_gateway(
        self, tmp_path, monkeypatch
    ):
        """INVOCATION_ID (systemd service child) must suppress the sticky
        redirect for gateway commands — covers units installed before the
        BEAM_SUPERVISED_CHILD marker existed."""
        beam_root = self._root_home(tmp_path)
        result = _run_apply_profile_override(
            tmp_path,
            monkeypatch,
            beam_home=str(beam_root),
            active_profile="telegram_nick",
            argv=["beam", "gateway", "run"],
            extra_env={"INVOCATION_ID": "deadbeef" * 4},
        )
        assert result == str(beam_root)

    def test_invocation_id_does_not_affect_non_gateway_commands(
        self, tmp_path, monkeypatch
    ):
        """INVOCATION_ID leaks into every descendant of a systemd-launched
        process (CI runners, user services). Non-gateway commands must keep
        honoring the sticky active_profile."""
        beam_root = self._root_home(tmp_path)
        result = _run_apply_profile_override(
            tmp_path,
            monkeypatch,
            beam_home=str(beam_root),
            active_profile="coder",
            argv=["beam", "chat"],
            extra_env={"INVOCATION_ID": "deadbeef" * 4},
        )
        assert result is not None
        assert result.endswith("coder")

    def test_external_supervisor_marker_skips_active_profile(
        self, tmp_path, monkeypatch
    ):
        beam_root = self._root_home(tmp_path)
        result = _run_apply_profile_override(
            tmp_path,
            monkeypatch,
            beam_home=str(beam_root),
            active_profile="telegram_nick",
            argv=["beam", "gateway", "run"],
            extra_env={"BEAM_GATEWAY_EXTERNAL_SUPERVISOR": "1"},
        )
        assert result == str(beam_root)

    def test_desktop_ssh_serve_child_skips_active_profile(self, tmp_path, monkeypatch):
        """A Desktop-owned `serve --ssh-session-token-file` child names its profile explicitly
        (or none for the root home); the remote host's sticky active_profile must not re-home
        it, or Settings read one profile's config.yaml while the user edits another."""
        beam_root = self._root_home(tmp_path)
        result = _run_apply_profile_override(
            tmp_path,
            monkeypatch,
            beam_home=str(beam_root),
            active_profile="telegram_nick",
            argv=["beam", "serve", "--isolated", "--host", "127.0.0.1", "--port", "0",
                  "--ssh-session-token-file", "/tmp/x/y.token"],
        )
        assert result == str(beam_root)

    def test_generated_systemd_unit_exports_supervised_marker(
        self, tmp_path, monkeypatch
    ):
        """The generated systemd unit must carry the marker so fresh installs
        are protected without relying on the INVOCATION_ID heuristic."""
        monkeypatch.setenv("BEAM_HOME", str(tmp_path / "home"))
        (tmp_path / "home").mkdir()
        from beam_cli.gateway import generate_systemd_unit

        unit = generate_systemd_unit()
        assert 'Environment="BEAM_SUPERVISED_CHILD=1"' in unit

    def test_generated_launchd_plist_exports_supervised_marker(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("BEAM_HOME", str(tmp_path / "home"))
        (tmp_path / "home").mkdir()
        from beam_cli.gateway import generate_launchd_plist

        plist = generate_launchd_plist()
        assert "<key>BEAM_SUPERVISED_CHILD</key>" in plist


class TestS6ContainerGatewayRun:
    """Inside the s6 image a bare ``gateway run`` (the image's CMD) redirects to the supervised
    ``gateway-default`` slot. It must keep that root identity whatever ``active_profile`` says;
    otherwise every container boot starts the named slot the reconciler registered down."""

    def test_the_redirected_run_keeps_the_root_home_despite_the_active_profile(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("beam_cli.service_manager._s6_running", lambda: True)
        root = tmp_path / ".beam"
        result = _run_apply_profile_override(
            tmp_path, monkeypatch, beam_home=str(root), active_profile="coder",
            argv=["beam", "gateway", "run"],
        )
        assert result == str(root)

    def test_a_foreground_run_and_other_verbs_still_follow_the_active_profile(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("beam_cli.service_manager._s6_running", lambda: True)
        root = tmp_path / ".beam"
        for argv in (["beam", "gateway", "run", "--no-supervise"], ["beam", "chat"]):
            result = _run_apply_profile_override(
                tmp_path, monkeypatch, beam_home=str(root), active_profile="coder", argv=argv,
            )
            assert result == str(root / "profiles" / "coder"), argv
