// The bundle bakes the canonical BEAM_GUEST_ONBOARDING (scripts/releases/
// bundle_env.py), while a pre-rename bundle or a dev harness may still export
// the BEAM_ spelling: both are launch inputs. The spawn env writes the
// decision under both names so an inherited value can never outvote it for a
// consumer that reads either one.
export const GUEST_ONBOARDING_ENV = 'BEAM_GUEST_ONBOARDING'
export const LEGACY_GUEST_ONBOARDING_ENV = 'HERMES_GUEST_ONBOARDING'
export const GUEST_ONBOARDING_FLAG = '--guest-onboarding'

export function guestOnboardingEnabled(
  argv: readonly string[] = process.argv,
  env: NodeJS.ProcessEnv = process.env
): boolean {
  return (
    env[GUEST_ONBOARDING_ENV] === '1' ||
    env[LEGACY_GUEST_ONBOARDING_ENV] === '1' ||
    argv.includes(GUEST_ONBOARDING_FLAG)
  )
}

export function desktopBackendSpawnEnv(base: NodeJS.ProcessEnv, guestOnboarding: boolean): NodeJS.ProcessEnv {
  const stamped: string = guestOnboarding ? '1' : '0'

  return {
    ...base,
    [GUEST_ONBOARDING_ENV]: stamped,
    [LEGACY_GUEST_ONBOARDING_ENV]: stamped,
    // The desktop spawns `beam serve` directly — no systemd/launchd supervisor will
    // revive a failure exit, so EX_TEMPFAIL only severs the UI's websockets and drops
    // in-flight assistant messages (#118080). Tell the gateway to stay alive on
    // all-adapters-down and let the reconnect watcher recover instead. Written LAST
    // (same rule as the onboarding stamp) so no earlier spread can override it. Older
    // runtimes ignore the unknown variable and keep the historical exit behavior.
    GATEWAY_ON_ALL_ADAPTERS_DOWN: 'stay_alive'
  }
}
