// Beam Office Pack: the optional, downloadable office editors (Write / Sheets /
// Slides, based on VibeOffice, Apache 2.0). Nothing is bundled with the app —
// the pack is downloaded once into userData, served to a guest <webview> over
// a dedicated custom scheme, and removable (uninstall frees the disk).
//
// Machine facts live here in main (state-by-authority): installed-or-not, the
// downloaded manifest, and the protocol that serves pack files. The renderer
// mirrors status through the typed bridge (preload officePack section).

import fs from 'node:fs'
import fsp from 'node:fs/promises'
import path from 'node:path'

import { app, ipcMain, net, protocol, session, shell } from 'electron'
import { unzipSync } from 'fflate'

import { readOfficePackSettingsSync } from './office-pack-settings'

export const OFFICE_PACK_PROTOCOL = 'office-pack'

/** Where the pack installs. userData is per-install; deleting the folder IS
 *  the uninstall (no registry, no leftovers beyond this one directory). */
export function officePackRoot(): string {
  return path.join(app.getPath('userData'), 'office-pack')
}

/** Files the user saves FROM the editors land here (main intercepts the guest
 *  session's downloads), so they surface in Beam's file surfaces. */
export function officePackFilesRoot(): string {
  return path.join(app.getPath('userData'), 'office-pack-files')
}

export interface OfficePackApp {
  id: string
  page: string
  name: string
  kind: string
  ext?: string[]
}

export interface OfficePackManifest {
  id: string
  name: string
  version: string
  basedOn?: string
  homepage?: string
  apps: OfficePackApp[]
}

export type OfficePackStatus = { installed: false } | { installed: true; manifest: OfficePackManifest; root: string }

export type OfficePackProgress =
  | { phase: 'downloading'; received: number; total: number | null }
  | { phase: 'extracting' }
  | { phase: 'done'; manifest: OfficePackManifest }
  | { phase: 'error'; message: string }

const DEFAULT_SOURCE = 'https://codeload.github.com/SIDROBO-AI/BEAM-AI-OFFICE/zip/refs/heads/main'

function isOfficePackManifest(value: unknown): value is OfficePackManifest {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as OfficePackManifest).id === 'string' &&
    typeof (value as OfficePackManifest).version === 'string' &&
    Array.isArray((value as OfficePackManifest).apps) &&
    (value as OfficePackManifest).apps.length > 0
  )
}

async function readManifest(): Promise<OfficePackManifest | null> {
  try {
    const raw = await fsp.readFile(path.join(officePackRoot(), 'pack.json'), 'utf8')
    const parsed: unknown = JSON.parse(raw)

    return isOfficePackManifest(parsed) ? parsed : null
  } catch {
    return null
  }
}

async function status(): Promise<OfficePackStatus> {
  const manifest = await readManifest()

  return manifest ? { installed: true, manifest, root: officePackRoot() } : { installed: false }
}

/** Fetch the pack zip over the network and report download progress. */
async function fetchPackZip(sourceUrl: string, onProgress: (p: OfficePackProgress) => void): Promise<Uint8Array> {
  const res = await net.fetch(sourceUrl, { bypassCustomProtocolHandlers: true })

  if (!res.ok) {
    throw new Error(`Download failed: HTTP ${res.status} from ${sourceUrl}`)
  }

  const totalHeader = res.headers.get('content-length')
  const total = totalHeader ? Number(totalHeader) : null
  const reader = res.body?.getReader()

  if (!reader) {
    throw new Error('Download failed: empty response body')
  }

  const chunks: Uint8Array[] = []
  let received = 0

  for (;;) {
    const { done, value } = await reader.read()

    if (done) {
      break
    }

    if (value) {
      chunks.push(value)
      received += value.byteLength
      onProgress({ phase: 'downloading', received, total: total !== null && !Number.isNaN(total) ? total : null })
    }
  }

  const zip = new Uint8Array(received)
  let offset = 0

  for (const chunk of chunks) {
    zip.set(chunk, offset)
    offset += chunk.byteLength
  }

  return zip
}

/** Extract a codeload-style zip (one top-level `<repo>-<ref>/` folder) into a
 *  staging directory, validating pack.json before anything is swapped in. */
async function extractPack(
  zip: Uint8Array,
  stagingDir: string,
  onProgress: (p: OfficePackProgress) => void
): Promise<OfficePackManifest> {
  onProgress({ phase: 'extracting' })
  const entries = unzipSync(zip)
  // Strip the single shared top-level directory; refuse a zip with several
  // roots (not a codeload archive — do not guess).
  const names = Object.keys(entries)
  const roots = new Set(names.map(name => name.split('/')[0]))

  if (roots.size !== 1) {
    throw new Error(`Unexpected archive layout (${roots.size} top-level entries)`)
  }

  const prefix = `${roots.values().next().value as string}/`
  let manifest: OfficePackManifest | null = null

  for (const [name, data] of Object.entries(entries)) {
    if (!name.startsWith(prefix) || name === prefix) {
      continue
    }
    const rel = name.slice(prefix.length)
    const target = path.join(stagingDir, rel)

    if (!path.resolve(target).startsWith(path.resolve(stagingDir) + path.sep)) {
      throw new Error(`Refusing archive path outside the pack root: ${rel}`)
    }

    if (rel.endsWith('/')) {
      await fsp.mkdir(target, { recursive: true })

      continue
    }

    await fsp.mkdir(path.dirname(target), { recursive: true })
    await fsp.writeFile(target, data)

    if (rel === 'pack.json') {
      const parsed: unknown = JSON.parse(Buffer.from(data).toString('utf8'))

      if (!isOfficePackManifest(parsed)) {
        throw new Error('pack.json in the archive is not a valid Office Pack manifest')
      }

      manifest = parsed
    }
  }

  if (!manifest) {
    throw new Error('The archive does not contain a pack.json manifest')
  }

  return manifest
}

async function install(
  sourceUrl: string | undefined,
  onProgress: (p: OfficePackProgress) => void
): Promise<OfficePackStatus> {
  const url = sourceUrl && sourceUrl.trim() ? sourceUrl.trim() : DEFAULT_SOURCE

  try {
    const zip = await fetchPackZip(url, onProgress)
    const stagingDir = `${officePackRoot()}.staging-${Date.now()}`
    await fsp.mkdir(stagingDir, { recursive: true })

    try {
      const manifest = await extractPack(zip, stagingDir, onProgress)
      // Swap: remove any previous install, move staging in, drop the marker
      // only after pack.json is verified present at the final root.
      await fsp.rm(officePackRoot(), { recursive: true, force: true })
      await fsp.rename(stagingDir, officePackRoot())
      const finalManifest = await readManifest()

      if (!finalManifest) {
        throw new Error('Pack verification failed after install')
      }

      const result: OfficePackStatus = { installed: true, manifest: finalManifest, root: officePackRoot() }
      onProgress({ phase: 'done', manifest: finalManifest })

      return result
    } catch (error) {
      await fsp.rm(stagingDir, { recursive: true, force: true })
      throw error
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    onProgress({ phase: 'error', message })
    throw error
  }
}

async function uninstall(): Promise<{ ok: boolean }> {
  await fsp.rm(officePackRoot(), { recursive: true, force: true })

  return { ok: true }
}

export function registerOfficePackIpc(): void {
  ipcMain.handle('beam:office-pack:status', (): Promise<OfficePackStatus> => status())
  ipcMain.handle('beam:office-pack:install', async (event, sourceUrl?: string) => {
    const onProgress = (p: OfficePackProgress): void => {
      if (!event.sender.isDestroyed()) {
        event.sender.send('beam:office-pack:progress', p)
      }
    }

    return install(sourceUrl, onProgress)
  })
  ipcMain.handle('beam:office-pack:uninstall', (): Promise<{ ok: boolean }> => uninstall())
}

const CONTENT_TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.htm': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.otf': 'font/otf',
  '.txt': 'text/plain; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8',
  '.webmanifest': 'application/manifest+json',
  '.xml': 'application/xml',
  '.wasm': 'application/wasm'
}

async function handleOfficePackProtocolRequest(request: Request): Promise<Response> {
  const root = officePackRoot()
  const manifest = await readManifest()

  if (!manifest) {
    return new Response('Office Pack is not installed', { status: 404 })
  }

  let pathname: string

  try {
    const url = new URL(request.url)
    pathname = decodeURIComponent(url.pathname)
  } catch {
    return new Response('Bad request', { status: 400 })
  }

  const rel = pathname.replace(/^\/+/, '') || 'index.html'
  let filePath = path.resolve(root, rel)
  const resolvedRoot = path.resolve(root)

  if (!filePath.startsWith(resolvedRoot + path.sep) && filePath !== resolvedRoot) {
    return new Response('Forbidden', { status: 403 })
  }

  let stat = await fsp.stat(filePath).catch(() => null)

  if (stat?.isDirectory()) {
    filePath = path.join(filePath, 'index.html')
    stat = await fsp.stat(filePath).catch(() => null)
  }

  if (!stat?.isFile()) {
    return new Response('Not found', { status: 404 })
  }

  const type = CONTENT_TYPES[path.extname(filePath).toLowerCase()] ?? 'application/octet-stream'

  try {
    const data = await fsp.readFile(filePath)

    return new Response(new Uint8Array(data.buffer, data.byteOffset, data.byteLength), {
      status: 200,
      headers: {
        'content-type': type,
        'cache-control': 'no-cache'
      }
    })
  } catch {
    return new Response('Failed to read file', { status: 500 })
  }
}

/** Serve installed pack files to the guest webview. Only files under the pack
 *  root are reachable, directory requests resolve to index.html, and a
 *  missing pack answers 404 — the renderer's install gate is the UX, this is
 *  the hard boundary. */
export function registerOfficePackProtocol(): void {
  try {
    protocol.handle(OFFICE_PACK_PROTOCOL, handleOfficePackProtocolRequest)
  } catch {
    // Protocol already handled
  }
}

/** Guest session for the editors: its own partition (cookies/storage isolated
 *  from Beam's preview and app sessions) with downloads routed into Beam's
 *  office files folder — that is how a guest "Save" lands in the user's files
 *  without giving the guest any filesystem authority of its own. Beam Space's
 *  save location/mode (office-pack-settings.json) steers where that is. */
export const OFFICE_GUEST_PARTITION = 'persist:office-pack'

export function setupOfficePackGuestSession(): void {
  const guest = session.fromPartition(OFFICE_GUEST_PARTITION)

  try {
    guest.protocol.handle(OFFICE_PACK_PROTOCOL, handleOfficePackProtocolRequest)
  } catch {
    // Session protocol already handled
  }

  guest.on('will-download', (_event, item) => {
    const settings = readOfficePackSettingsSync()

    // A configured folder that no longer exists falls back to Beam's own
    // folder — the save never disappears.
    const dir = settings.saveDir && fs.existsSync(settings.saveDir) ? settings.saveDir : officePackFilesRoot()

    const safe = item.getFilename().replace(/[\\/:*?"<>|]/g, '_')

    if (settings.saveMode === 'ask') {
      // Native Save-As each time, pre-filled with the default location and
      // name. A canceled dialog cancels just this download.
      item.setSaveDialogOptions({ defaultPath: path.join(dir, safe) })

      return
    }

    fs.mkdirSync(dir, { recursive: true })
    item.setSavePath(path.join(dir, safe))
  })
  // The guest never opens anything by itself (GHSA-9f4c-93c8-jc8g class):
  // window.open and _blank are denied outright.
  guest.setPermissionRequestHandler((_wc, _permission, callback) => callback(false))

  ipcMain.removeHandler('beam:office-pack:openExternal')
  ipcMain.handle('beam:office-pack:openExternal', async (_event, rawUrl: unknown) => {
    const safe = isAuditedExternalUrl(rawUrl)

    if (!safe) {
      return false
    }
    await shell.openExternal(safe).catch(() => {})

    return true
  })
}

export function isAuditedExternalUrl(raw: unknown): string | null {
  if (typeof raw !== 'string') {
    return null
  }

  try {
    const parsed = new URL(raw.trim())

    if (parsed.protocol === 'http:' || parsed.protocol === 'https:' || parsed.protocol === 'mailto:') {
      return parsed.href
    }
  } catch {
    return null
  }

  return null
}

/** Webview attach prefs for the office guest: the Beam Space preload, and
 *  only for this partition (same ownership rule as the preview pane's). */
export function applyOfficeGuestAttachPrefs(
  webPreferences: { preload?: string },
  partition: string | undefined,
  preloadPath: string
): void {
  if (partition !== OFFICE_GUEST_PARTITION) {
    return
  }

  webPreferences.preload = preloadPath
}
