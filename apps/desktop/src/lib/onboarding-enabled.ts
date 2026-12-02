export function isOnboardingEnabled(): boolean {
  return window.beamDesktop?.guestOnboardingEnabled === true
}
