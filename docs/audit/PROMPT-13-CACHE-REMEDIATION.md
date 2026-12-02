# PROMPT 13 — P0 Cache Isolation and Lifetime Remediation

## 1. Verified root cause

**`beam_constants.py:153` `_HOME_KEY_CACHE`:** unbounded `dict[str,str]` with no TTL, no eviction, no `threading.Lock`. Keys are raw path strings, values are `normcase(resolve(strict=True))`. Only existing paths are stored (strict failure returns lenient without storing — correct for missing homes). Risk: symlink/junction retarget, home swap, or drive remount after caching returns a stale resolved key indefinitely → `ToolRegistry` scope key (`beam_home_key` used at `current_scope_key` / `agent/agent_init.py:60`, `beam_cli/auth.py:33`, `agent/account_usage_cache.py:44-47`) aliases two profiles to one scope. No `reset` on context change except tests (`reset_beam_home_key_cache` at `:182`).

**`tools/registry.py:228` `_check_fn_cache`:** already correct — TTL 30s (`_CHECK_FN_TTL_SECONDS` at `:223`), grace 60s, max 512, prune (`_prune_check_fn_caches` at `:251-260`), lock (`_check_fn_cache_lock` at `:232`), profile-scoped key `(fn, scope)` via `check_fn_cache_scope()` (`:263-291` resolves override path, `CHECK_FN_CACHE_BYPASS` for browser-controller / fail-closed). No change needed.

## 2. Exact files changed

- `beam_constants.py` — imports `threading`, `time` added; `_HOME_KEY_CACHE` now `dict[str, tuple[str, float]]` (key + `time.monotonic` stamp) + `_HOME_KEY_CACHE_TTL_SECONDS = 30.0`, `_HOME_KEY_CACHE_MAX = 256`, `_HOME_KEY_CACHE_LOCK`. `beam_home_key` checks TTL under lock, resolves outside lock, stores under lock with FIFO eviction; `reset_beam_home_key_cache` clears under lock. Missing/invalid paths still not cached; `beam_home_key` signature/return unchanged.
- `tests/test_cache_isolation_p13.py` — new, 7 deterministic tests (no sleeps).

No billing, `@hermes/shared`, marketplace, deps, tokens, cron, turn-loop, signing, packaging, or R2 harness touched.

## 3. Design decision (TTL rationale)

TTL = **30 s**, aligned with `_CHECK_FN_TTL_SECONDS` (probe timescales are human-scale — symlink retargets, `mkdir` between cache probe and use are human actions). Stale window bounded to 30 s while hits avoid `Path.resolve` syscall per registry lookup. Size cap 256 bounds growth (comment “handful of homes” + multiplex profiles). Lock is lightweight; resolve happens outside it so slow filesystems never hold the global lock.

## 4. Profile-isolation and invalidation

- Keys remain raw-path strings → distinct homes/profiles never share entries.
- TTL expiry pops stale entries before re-resolving.
- `reset_beam_home_key_cache()` (lock-guarded) clears all (already used by tests; no new invalidation hook — profile create/delete paths should call it in a later batch).
- Env/config changes: `get_beam_home()` override/`BEAM_HOME` changes produce different raw keys automatically; no cache poisoning.
- Missing/invalid: `OSError` on `resolve(strict=True)` → lenient `resolve(strict=False)` without caching (unchanged).
- Concurrency: all dict mutations under `_HOME_KEY_CACHE_LOCK`; concurrent `beam_home_key` calls return identical keys (test 7).

## 5. Regression tests added

`tests/test_cache_isolation_p13.py` (7 tests): home switching, profile override switching, TTL expiry refresh (TTL 0 via monkeypatch), reset invalidation, missing-not-cached, repeat-hit avoids re-resolve (monkeypatched `Path.resolve` counter), concurrent access (8 threads × 50 calls = 400 identical results). Deterministic, no `sleep`.

## 6. Commands and verification results

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_cache_isolation_p13.py
# 7 passed in 0.98s (later 7 passed in 0.85s)

& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_remediation_batch_9.py tests/agent/test_billing_links.py tests/beam_cli/test_beam_billing_request.py
# 9 passed

& ".\.venv\Scripts\python.exe" -m pytest -q tests/test_beam_constants.py
# 3 failed, 43 passed, 6 skipped (R2 unchanged; harness at tests/test_beam_constants.py:531-533 untouched)

& ".\.venv\Scripts\python.exe" -m ruff check tests/test_cache_isolation_p13.py
# All checks passed!
# beam_constants.py ruff still reports 26 pre-existing PLW0127 self-assignments
# (R3, out of scope — requires approval; untouched).
```

## 7. Remaining risks / `_check_fn_cache` disposition

- `_check_fn_cache`: **left unchanged** — profile-scoped by `(fn, scope)` with TTL + max + lock; multiplex boundary verified at `registry.py:263-291`. No cross-profile leak found.
- `_HOME_KEY_CACHE` stale window is 30 s, not zero — a symlink retarget within 30 s still resolves stale. Accepted tradeoff to keep registry fast; sub-second correctness would require per-call `stat`, defeating the cache.
- `reset_beam_home_key_cache` is explicit only; profile create/delete callers not audited for calling it — later batch should wire it.
- R2/R3 baselines preserved; no behavior change beyond bounded lifetime.

## 8. Approval-required

Wire `reset_beam_home_key_cache()` into profile create/delete/migrate paths (touches profile lifecycle) — requires approval (architectural, not in this batch).

## Classification

**FIXED AND VERIFIED.**
