/**
 * The curated Beam plugin catalog as the Desktop sees it.
 *
 * The Capabilities -> Plugins tab embeds the catalog page (`CATALOG_PICKER_URL`)
 * and resolves `beam://plugin/install?catalog=<name>` deep links against the
 * backend's `plugins.catalog.lookup` RPC first, falling back to `PLUGIN_CATALOG_URL`
 * only when connected to an older backend that predates the RPC.
 *
 * Everything here only classifies — nothing installs. Callers open the Install
 * Plugin dialog, which still requires the user's explicit confirmation.
 */

import type { ConnectionState } from '@beam/shared'
import type { ReadableAtom } from 'nanostores'

import { isMissingRpcMethod } from '@/lib/gateway-rpc'
import { BACKEND_BOOT_WAIT_TIMEOUT_MS, withTimeout } from '@/lib/with-timeout'
import { activeGatewayProfileKey, requestGatewayForProfile } from '@/store/gateway'
import { $gatewayState } from '@/store/session'

const CUSTOM_ORIGIN =
  typeof import.meta !== 'undefined' && typeof import.meta.env?.VITE_BEAM_CATALOG_ORIGIN === 'string'
    ? import.meta.env.VITE_BEAM_CATALOG_ORIGIN.trim().replace(/\/+$/, '')
    : ''

export const CATALOG_ORIGIN = CUSTOM_ORIGIN || 'https://hermes-agent.nousresearch.com'
export const CATALOG_PICKER_URL = `${CATALOG_ORIGIN}/marketplace?kind=plugins&embed=picker`
export const PLUGIN_CATALOG_URL = `${CATALOG_ORIGIN}/docs/api/plugins.json`
export const PLUGIN_CATALOG_DOCS_URL = `${CATALOG_ORIGIN}/docs/user-guide/features/plugin-catalog`

/** Catalog names are directory names under `plugin-catalog/`; anything else is not a lookup key. */
export const PLUGIN_CATALOG_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/

const FETCH_TIMEOUT_MS = 15_000
const LOOKUP_TIMEOUT_MS = 20_000

/** The fields an install needs — the same ones the embedded picker posts on a pick. */
export interface PluginCatalogEntry {
  name: string
  repo: string
  /** Reviewed pin (40-hex) the backend installs at; may be missing on a malformed feed. */
  sha?: string
  /** Sub-directory of a monorepo the plugin lives in; empty when the repo root is the plugin. */
  subdir?: string
  /** The description's first sentence: what the plugin does, in one line. */
  summary?: string
  /** official / verified / community; badges the install dialog. */
  tier?: string
}

export type PluginCatalogLookupError = 'invalid_name' | 'unavailable' | 'unknown'

export type PluginCatalogLookup =
  { ok: false; error: PluginCatalogLookupError } | { ok: true; entry: PluginCatalogEntry }

export interface CatalogLookupReply {
  entry?: unknown
  status?: string
}

export type CatalogRequest = (
  method: 'plugins.catalog.lookup',
  params: { name: string }
) => Promise<CatalogLookupReply | null | undefined>

function firstSentence(text: string): string | undefined {
  const flat = text.split(/\s+/).filter(Boolean).join(' ')
  const end = flat.indexOf('. ')

  return (end >= 0 ? flat.slice(0, end + 1) : flat) || undefined
}

function asEntry(raw: unknown): null | PluginCatalogEntry {
  if (!raw || typeof raw !== 'object') {
    return null
  }

  const row = raw as Record<string, unknown>

  const text = (field: 'description' | 'name' | 'repo' | 'sha' | 'subdir' | 'tier'): string | undefined => {
    const value = row[field]

    return typeof value === 'string' ? value : undefined
  }

  const name = text('name')
  const repo = text('repo')

  if (!name || !repo) {
    return null
  }

  return {
    name,
    repo,
    sha: text('sha') || undefined,
    subdir: text('subdir') || undefined,
    summary: firstSentence(text('description') ?? ''),
    tier: text('tier') || undefined
  }
}

export function sendWhenGatewayOpen<T>(
  send: () => Promise<T>,
  {
    state = $gatewayState,
    timeoutMs = BACKEND_BOOT_WAIT_TIMEOUT_MS
  }: {
    state?: ReadableAtom<ConnectionState>
    timeoutMs?: number
  } = {}
): Promise<T> {
  if (state.get() === 'open') {
    return send()
  }

  let stop = () => {}

  const opened = new Promise<void>(resolve => {
    stop = state.listen(next => {
      if (next === 'open') {
        stop()
        resolve()
      }
    })
  })

  return withTimeout(opened, timeoutMs, 'Beam backend did not connect', () => stop()).then(send)
}

const activeProfileRequest: CatalogRequest = (method, params) =>
  sendWhenGatewayOpen(() =>
    withTimeout(
      requestGatewayForProfile<CatalogLookupReply>(activeGatewayProfileKey(), method, params, LOOKUP_TIMEOUT_MS),
      LOOKUP_TIMEOUT_MS,
      `request timed out: ${method}`
    )
  )

async function lookupFromFeed(name: string, fetchImpl: typeof fetch): Promise<PluginCatalogLookup> {
  let rows: unknown

  try {
    const response = await fetchImpl(PLUGIN_CATALOG_URL, {
      cache: 'no-cache',
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS)
    })

    if (!response.ok) {
      return { ok: false, error: 'unavailable' }
    }

    if (response.url) {
      const finalHost = new URL(response.url).hostname.toLowerCase()
      const expectedHost = new URL(CATALOG_ORIGIN).hostname.toLowerCase()

      if (finalHost !== expectedHost) {
        return { ok: false, error: 'unavailable' }
      }
    }

    rows = (await response.json()) as unknown
  } catch {
    return { ok: false, error: 'unavailable' }
  }

  if (!Array.isArray(rows)) {
    return { ok: false, error: 'unavailable' }
  }

  const match = rows.map(asEntry).find(entry => entry?.name === name)

  return match ? { ok: true, entry: match } : { ok: false, error: 'unknown' }
}

/**
 * Look one name up in the live catalog via `plugins.catalog.lookup`, falling back
 * to the feed URL only if the connected backend predates the RPC.
 */
export async function lookupPluginCatalogEntry(
  name: string,
  options: typeof fetch | { fetchImpl?: typeof fetch; request?: CatalogRequest } = {}
): Promise<PluginCatalogLookup> {
  const trimmed = name.trim()

  if (!PLUGIN_CATALOG_NAME_RE.test(trimmed)) {
    return { ok: false, error: 'invalid_name' }
  }

  const normalized =
    typeof options === 'function' ? { fetchImpl: options } : options

  const fetchImpl = normalized.fetchImpl ?? ((...args) => fetch(...args))
  const request = normalized.request ?? activeProfileRequest

  let reply: CatalogLookupReply | null | undefined

  try {
    reply = await request('plugins.catalog.lookup', { name: trimmed })
  } catch (error) {
    return isMissingRpcMethod(error) ? lookupFromFeed(trimmed, fetchImpl) : { ok: false, error: 'unavailable' }
  }

  const status = reply?.status

  if (status === 'found') {
    const entry = asEntry(reply?.entry)

    return entry ? { ok: true, entry } : { ok: false, error: 'unavailable' }
  }

  return {
    ok: false,
    error: status === 'unknown' || status === 'invalid_name' ? status : 'unavailable'
  }
}
