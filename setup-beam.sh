#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$SCRIPT_DIR"

RUNTIME_ONLY=false
TEST_ENV_FLAG=""
EXTRA_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --runtime-only) RUNTIME_ONLY=true ;;
    --test-environment|--test-environment=*) TEST_ENV_FLAG="$arg" ;;
    *) EXTRA_ARGS+=("$arg") ;;
  esac
done

detect_target() {
  local os arch
  os="$(uname -s)"
  arch="$(uname -m)"
  case "$os" in
    Linux) os="linux" ;;
    Darwin) os="darwin" ;;
    MINGW*|MSYS*|CYGWIN*)
      os="win32"
      # Git Bash may be x64 on Windows ARM. Match the installer's native target.
      local machine
      machine="$(MSYS2_ARG_CONV_EXCL='*' reg.exe query \
        'HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment' \
        /v PROCESSOR_ARCHITECTURE 2>/dev/null | awk '$1 == "PROCESSOR_ARCHITECTURE" {print $NF}' | tr -d '\r')" || machine=""
      case "${machine:-${PROCESSOR_ARCHITEW6432:-${PROCESSOR_ARCHITECTURE:-}}}" in
        ARM64) arch="arm64" ;;
        AMD64) arch="amd64" ;;
      esac
      ;;
    *) echo "unsupported OS: $os" >&2; return 1 ;;
  esac
  case "$arch" in
    x86_64|amd64) arch="x64" ;;
    arm64|aarch64) arch="arm64" ;;
    *) echo "unsupported arch: $arch" >&2; return 1 ;;
  esac
  printf '%s-%s\n' "$os" "$arch"
}

pin() {
  local pkg="$1" field="$2" target="${3:-}"
  awk -F '"' -v pkg="$pkg" -v field="$field" -v tgt="$target" '
    /^[[:space:]]*("[^"]+"[[:space:]]*:[[:space:]]*)?\{/ { path[++depth] = $2; next }
    /^[[:space:]]*\}[[:space:]]*,?[[:space:]]*$/ { delete path[depth--]; next }
    tgt == "" && path[2] == "packages" && path[3] == pkg && $2 == field && depth == 3 { print $4; exit }
    tgt != "" && path[2] == "packages" && path[3] == pkg && path[4] == "artifacts" && path[5] == tgt && $2 == field && depth == 5 { print $4; exit }
  ' "$REPO_ROOT/pm/lock.json"
}

mirror_field() {
  local field="$1"
  [ -f "$REPO_ROOT/pm/artifact-mirror.json" ] || return 0
  awk -F '"' -v field="$field" '$2 == field { print $4; exit }' "$REPO_ROOT/pm/artifact-mirror.json"
}

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    echo "no sha256 tool found" >&2
    return 1
  fi
}

TARGET="$(detect_target)"
BEAM_HOME_DIR="${BEAM_HOME:-$HOME/.beam}"
RUNTIME_DIR="${BEAM_RUNTIME_DIR:-$BEAM_HOME_DIR/tools}"
mkdir -p "$RUNTIME_DIR"

UV_VERSION="$(pin uv version)"
UV_URL="$(pin uv url "$TARGET")"
UV_SHA256="$(pin uv sha256 "$TARGET")"

if [ -z "$UV_URL" ] || [ -z "$UV_SHA256" ]; then
  echo "no uv artifact for $TARGET" >&2
  exit 1
fi

echo "pinned uv $UV_VERSION ($TARGET)"

UV_DIR="$RUNTIME_DIR/uv-$UV_VERSION-$TARGET"
UV_EXE="$UV_DIR/uv"
if [ "${TARGET#win32-}" != "$TARGET" ]; then
  UV_EXE="$UV_DIR/uv.exe"
fi

if [ ! -x "$UV_EXE" ]; then
  tmp_dir="$(mktemp -d)"
  trap 'rm -rf "$tmp_dir"' EXIT
  archive="$tmp_dir/uv-archive"
  downloaded=false

  if curl -fsSL -o "$archive" "$UV_URL"; then
    downloaded=true
  else
    mirror_origin="$(mirror_field origin)"
    mirror_prefix="$(mirror_field prefix)"
    if [ -n "$mirror_origin" ]; then
      mirror_url="${mirror_origin%/}/${mirror_prefix#/}${UV_SHA256}"
      if curl -fsSL -o "$archive" "$mirror_url"; then
        downloaded=true
      fi
    fi
  fi

  if [ "$downloaded" != true ]; then
    echo "failed to download uv for $TARGET" >&2
    exit 1
  fi

  actual_sha="$(sha256_file "$archive")"
  if [ "$actual_sha" != "$UV_SHA256" ]; then
    echo "uv sha256 mismatch: got $actual_sha (pinned $UV_SHA256)" >&2
    exit 1
  fi

  mkdir -p "$UV_DIR"
  if tar -xzf "$archive" -C "$tmp_dir" 2>/dev/null; then
    found_uv="$(find "$tmp_dir" -type f \( -name uv -o -name uv.exe \) | head -n 1 || true)"
    if [ -n "$found_uv" ]; then
      cp -f "$(dirname "$found_uv")"/* "$UV_DIR"/ 2>/dev/null || cp -f "$found_uv" "$UV_EXE"
      chmod +x "$UV_EXE" 2>/dev/null || true
    fi
  elif command -v unzip >/dev/null 2>&1 && unzip -oq "$archive" -d "$tmp_dir" 2>/dev/null; then
    found_uv="$(find "$tmp_dir" -type f \( -name uv -o -name uv.exe \) | head -n 1 || true)"
    if [ -n "$found_uv" ]; then
      cp -f "$(dirname "$found_uv")"/* "$UV_DIR"/ 2>/dev/null || cp -f "$found_uv" "$UV_EXE"
      chmod +x "$UV_EXE" 2>/dev/null || true
    fi
  fi
fi

[ -x "$UV_EXE" ] && "$UV_EXE" --version >/dev/null 2>&1 || exit 73

PY_PIN="$(pin python version | cut -d+ -f1 | cut -d. -f1,2)"
[ -n "$PY_PIN" ] || PY_PIN="3.14"

UV_SYSTEM_PYTHON=1 UV_NO_PROJECT=1 "$UV_EXE" python install --no-bin --no-registry "$PY_PIN" >/dev/null 2>&1 || true
BOOT_PY="$(UV_SYSTEM_PYTHON=1 UV_NO_PROJECT=1 "$UV_EXE" python find --managed-python "$PY_PIN" 2>/dev/null || true)"
if [ -z "$BOOT_PY" ]; then
  BOOT_PY="$("$UV_EXE" python find --system --no-project "$PY_PIN" 2>/dev/null || true)"
fi
BOOT_PY="${BOOT_PY%$'\r'}"

if [ -z "$BOOT_PY" ] || [ ! -x "$BOOT_PY" ] || ! "$BOOT_PY" --version >/dev/null 2>&1; then
  exit 73
fi

PM_ARGS=(install)
if [ -n "$TEST_ENV_FLAG" ]; then
  PM_ARGS+=("$TEST_ENV_FLAG")
elif [ "$RUNTIME_ONLY" = true ]; then
  PM_ARGS+=(--test-environment --trust-recorded)
fi

cd "$REPO_ROOT"
if ! "$BOOT_PY" -m pm.cli "${PM_ARGS[@]}" ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}; then
  echo "pm install failed" >&2
  exit 1
fi
if [ "$RUNTIME_ONLY" != true ] && [ -f "$REPO_ROOT/beam_cli/source_completion.py" ]; then
  "$BOOT_PY" -I -B -X utf8 "$REPO_ROOT/beam_cli/source_completion.py" --source "$REPO_ROOT"
fi
