/**
 * Privacy destination helpers — derive a safe, user-facing destination label.
 *
 * Data comes from the runtime provider row (`ModelOptionProvider.api_url`),
 * not a hardcoded list. Credentials, userinfo, query, fragment, and path are
 * never displayed — only `hostname` (includes port in URL copy, not shown).
 */

const LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '0.0.0.0', '[::1]'])

export function sanitizeDestinationHost(apiUrl: string | null | undefined): string {
  if (!apiUrl?.trim()) {
    return ''
  }

  try {
    const parsed = new URL(apiUrl.trim())

    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return ''
    }
    const host = parsed.hostname

    return host ?? ''
  } catch {
    return ''
  }
}

export type DestinationKind = 'local' | 'remote' | 'unknown'

export function destinationKind(apiUrl: string | null | undefined): DestinationKind {
  const host = sanitizeDestinationHost(apiUrl)

  if (!host) {
    return 'unknown'
  }

  return LOOPBACK_HOSTS.has(host.toLowerCase()) ? 'local' : 'remote'
}

export function describeDestination(apiUrl: string | null | undefined, providerLabel?: string): string {
  const kind = destinationKind(apiUrl)
  const host = sanitizeDestinationHost(apiUrl)

  if (kind === 'local') {
    return 'a local endpoint on this machine'
  }

  if (kind === 'remote') {
    return host
  }

  if (providerLabel?.trim()) {
    return `${providerLabel.trim()} (the endpoint you configured)`
  }

  return 'the endpoint you configured'
}
