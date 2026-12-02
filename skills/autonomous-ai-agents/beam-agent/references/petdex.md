# Petdex — Animated Pet Mascots

Browse, install, and select animated "pet" mascots from the public
[petdex](https://github.com/crafter-station/petdex) gallery. An installed pet
reacts to agent activity (idle, running a tool, reviewing, error, done) across
the Beam CLI, TUI, and desktop app. This skill drives the `beam pets` CLI
and the `display.pet` config — it does not generate sprites.

## When to Use

- The user wants a desktop/terminal mascot or asks about "pets" / petdex.
- The user wants to change, preview, or disable the active pet.
- Diagnosing why a pet isn't showing (terminal graphics support, config).

## Prerequisites

- Network access to `petdex.dev` for the gallery/manifest (read-only, no auth).
- Pillow (a core Beam dependency) for sprite decoding — already installed.
- For full-fidelity terminal rendering: a graphics-capable terminal (kitty,
  Ghostty, WezTerm, iTerm2, or sixel). Otherwise a truecolor Unicode
  half-block fallback is used automatically.

## How to Run

Use the `terminal` tool to run `beam pets <subcommand>`.

## Quick Reference

| Goal | Command |
| --- | --- |
| Browse the gallery | `beam pets list` (add a substring to filter: `beam pets list cat`) |
| List installed pets | `beam pets list --installed` |
| Install a pet | `beam pets install <slug>` (add `--select` to make it active) |
| Set the active pet | `beam pets select <slug>` (omit slug for a picker) |
| Resize the pet everywhere | `beam pets scale <factor>` (e.g. `0.5`, clamped 0.1–3.0) |
| Preview/animate in terminal | `beam pets show [slug] [--cycle] [--state run]` |
| Disable the pet | `beam pets off` |
| Remove a pet | `beam pets remove <slug>` |
| Diagnose setup | `beam pets doctor` |

## Procedure

1. Find a pet: `beam pets list <query>` and note its `slug`.
2. Install + activate: `beam pets install <slug> --select`.
3. Preview it: `beam pets show` (Ctrl+C to stop).
4. Confirm setup: `beam pets doctor` — shows the resolved pet, configured
   render mode, detected terminal graphics protocol, and effective mode.

Pets install into `<BEAM_HOME>/pets/<slug>/` (profile-aware). Selecting a pet
writes `display.pet.slug` + `display.pet.enabled` to `config.yaml`.

## Configuration

Under `display.pet` in `config.yaml`:

- `enabled` (bool) — master on/off.
- `slug` (str) — active pet; empty = first installed.
- `render_mode` — `auto` (detect) | `kitty` | `iterm` | `sixel` | `unicode` | `off`.
- `scale` (float) — on-screen size of the native 192×208 frames (default 0.33,
  clamped 0.1–3.0). One knob resizes every surface; set it with
  `beam pets scale <factor>`, the `/pet scale` slash command, or the desktop
  Appearance slider.
- `unicode_cols` (int) — width in columns for the Unicode fallback.

## Pitfalls

- A pet only shows once one is installed AND selected (`enabled: true`).
- Inside a pipe/redirect (no TTY) terminal rendering is disabled by design.
- The petdex npm CLI installs to `~/.codex/pets`; Beam uses its own
  profile-scoped `<BEAM_HOME>/pets/` instead — install through `beam pets`.

## Verification

- `beam pets doctor` reports `✓ ready` when a pet is installed, selected,
  enabled, and Pillow is importable.
