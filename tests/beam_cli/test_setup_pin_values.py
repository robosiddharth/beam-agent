"""Cold setup consumes lock values before executing any downloaded tool."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import zipfile

import pytest

from pm.store import current_target


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.platforms("windows", "posix")
@pytest.mark.parametrize("missing_target", [False, True])
def test_cold_setup_uses_exact_lock_values(tmp_path, missing_target, real_bash):
    checkout = tmp_path / "checkout"
    (checkout / "pm").mkdir(parents=True)
    shutil.copy2(ROOT / "setup-beam.sh", checkout / "setup-beam.sh")
    # The bootstrap reads the artifact mirror beside the lock before selecting a pin.
    shutil.copy2(ROOT / "pm" / "artifact-mirror.json", checkout / "pm" / "artifact-mirror.json")
    lock = json.loads((ROOT / "pm" / "lock.json").read_text(encoding="utf-8"))
    target = current_target()
    uv_pin = lock["packages"]["uv"]
    artifact = uv_pin["artifacts"][target]
    if missing_target:
        del uv_pin["artifacts"][target]
    (checkout / "pm" / "lock.json").write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    corrupt = tmp_path / "corrupt-download"
    corrupt.write_bytes(b"intentional digest mismatch; this must never be executed\n")
    args = tmp_path / "curl-args"
    hook = tmp_path / "transport.sh"
    hook.write_text('''curl() {
    printf '%s\\n' "$@" > "$PROBE_ARGS"
    while [ "$#" -gt 0 ]; do
        if [ "$1" = -o ]; then
            cp "$PROBE_DOWNLOAD" "$2"
            return
        fi
        shift
    done
    return 37
}
''', encoding="utf-8")
    env = dict(os.environ, HOME=tmp_path.as_posix(), BEAM_HOME=(tmp_path / "home").as_posix(),
               BEAM_RUNTIME_DIR=(tmp_path / "tools").as_posix(), BASH_ENV=hook.as_posix(),
               PROBE_ARGS=args.as_posix(), PROBE_DOWNLOAD=corrupt.as_posix())
    result = subprocess.run([real_bash, str(checkout / "setup-beam.sh")], cwd=tmp_path,
                            env=env, capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
    assert result.returncode != 0, result.stdout + result.stderr
    if missing_target:
        assert not args.exists(), "a missing target must not select a sibling artifact"
        assert f"no uv artifact for {target}" in result.stderr
    else:
        assert args.read_text(encoding="utf-8").splitlines()[-1] == artifact["url"]
        assert f"pinned uv {uv_pin['version']} ({target})" in result.stdout
        assert f"pinned {artifact['sha256']})" in result.stderr
    assert not (checkout / ".env").exists()


@pytest.mark.platforms("windows")
@pytest.mark.parametrize("digest", ["valid", "missing", "wrong"])
def test_powershell_setup_only_installs_verified_archive(tmp_path, digest):
    """Exercise the real extraction path with a local, deliberately inert tool."""
    root = tmp_path / "checkout"
    (root / "pm").mkdir(parents=True)
    shutil.copy2(ROOT / "setup-beam.ps1", root)
    archive = tmp_path / "fixture.zip"
    # whoami rejects both uv command lines without provisioning anything.
    tool = (Path(os.environ["SystemRoot"]) / "System32" / "whoami.exe").read_bytes()
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("tools/uv.exe", tool)
        package.writestr("tools/uvx.exe", tool)
    target = current_target()
    artifact = {"url": "https://fixture.invalid/uv.zip"}
    if digest != "missing":
        artifact["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest() if digest == "valid" else "0" * 64
    packages = {"uv": {"version": "1", "artifacts": {target: artifact}}, "python": {"version": "3.14"}}
    (root / "pm" / "lock.json").write_text(json.dumps({"packages": packages}), encoding="utf-8")
    runtime = tmp_path / "runtime"
    env = dict(os.environ, BEAM_HOME=str(tmp_path / "profile"), BEAM_RUNTIME_DIR=str(runtime),
               PROBE_DOWNLOAD=str(archive), TEMP=str(tmp_path), TMP=str(tmp_path))
    command = r"""
    function Invoke-WebRequest {
        param($Uri, $OutFile, [switch]$UseBasicParsing)
        [IO.File]::Copy($env:PROBE_DOWNLOAD, $OutFile)
    }
    & .\setup-beam.ps1 -RuntimeOnly
    """
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            cwd=root, env=env, capture_output=True, timeout=45, check=False)
    installed = runtime / f"uv-1-{target}"
    assert result.returncode != 0
    if digest == "valid":
        for name in ("uv.exe", "uvx.exe"):
            assert (installed / name).is_file(), result.stderr
            assert (installed / name).read_bytes() == tool
    else:
        assert b"sha256" in result.stderr.lower()
        assert not (installed / "uv.exe").exists()
    assert not list(tmp_path.glob("beam-uv-*"))
