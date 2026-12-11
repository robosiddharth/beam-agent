# Remote SSH Setup (Linux, macOS & Windows)

Beam Desktop connects to remote machines exclusively over SSH tunnels. No public `beam` command is added to `PATH`; remote hosts use the private launcher under `<install>/.beam/bin/beam` (or `.beam\bin\beam.exe` / `.beam\bin\beam.cmd` on Windows) to run the messaging gateway service and handle updates.

## Prerequisites

- **SSH access** from your Desktop machine to the remote host (key-based auth recommended).
- **Linux / macOS remote:** `git` and `curl` installed; user systemd (`loginctl enable-linger` for boot persistence) or macOS `launchd`.
- **Windows remote:** PowerShell 5.1+ and OpenSSH Server enabled.

## Run

### Linux / macOS (automatic from Desktop)

1. Open **Settings → Gateway → Add SSH connection** and enter your host, user, and key.
2. Click **Install Beam**. Desktop runs the pinned `scripts/install.sh --non-interactive --gateway-service --commit <sha>` over SSH, writes `.beam-bootstrap-complete`, and starts the gateway service.

### Linux / macOS (manual fallback)

```bash
curl -fsSL https://raw.githubusercontent.com/robosiddharth/beam-agent/<pinned-commit>/scripts/install.sh | \
  bash -s -- --non-interactive --gateway-service --commit <pinned-commit>
```

### Windows remote (copy-paste PowerShell script)

Open **Install manually → Windows** in the SSH form and paste the generated pinned-commit PowerShell script into an elevated or user PowerShell session on the Windows host. It downloads `scripts/install.ps1`, installs into `%USERPROFILE%\.beam\beam-agent`, resolves the private `.beam\bin\beam.exe` (or `beam.cmd`), and runs `gateway install --if-missing --start-now` without modifying `PATH`.

## Verify

- **Linux / macOS:** `~/.beam/beam-agent/.beam/bin/beam gateway status`
- **Windows:** `& "$env:USERPROFILE\.beam\beam-agent\.beam\bin\beam.exe" gateway status`
- Confirm `beam` is not on `PATH` (`command -v beam` / `where.exe beam` returns nothing).

## Update & Repair

- **From Desktop:** click **Repair Beam** (re-runs installer stages idempotently without wiping config) or trigger an update from Settings.
- **On Windows remote:** `& "$env:USERPROFILE\.beam\beam-agent\.beam\bin\beam.exe" update`

## Uninstall

- **Linux / macOS:** `~/.beam/beam-agent/.beam/bin/beam uninstall`
- **Windows:** `& "$env:USERPROFILE\.beam\beam-agent\.beam\bin\beam.exe" uninstall`

## Troubleshooting

- **Systemd service does not survive logout (Linux):** run `sudo loginctl enable-linger "$USER"`.
- **Installer cannot find `git` / `curl`:** install `git` and `curl` via your OS package manager and click **Repair Beam**.
- **Windows execution policy blocks script:** run with `powershell -ExecutionPolicy Bypass -File ...` as shown in the generated script.
