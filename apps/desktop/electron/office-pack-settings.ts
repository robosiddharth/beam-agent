// Beam Space settings — the user's cross-cutting defaults for the Office Pack
// editors (identity, saving, language, look, fonts). Electron is authoritative
// (machine-scoped fact, per state-by-authority); the renderer edits through
// the typed bridge and the office guest preload reads it via a synchronous
// channel before the editors' own scripts run.
//
// Scope: per-machine (userData), pack-independent — settings survive an
// uninstall/reinstall of the pack on purpose.
//
// Empty sentinels mean "leave the editor's own default alone": the guest
// preload seeds ONLY keys the user explicitly set here, so a value changed
// inside an editor's own Tools > Options is never clobbered by Beam.

import fs from 'node:fs'
import fsp from 'node:fs/promises'
import path from 'node:path'

import { app, dialog, ipcMain } from 'electron'

import { buildOfficeGuestSeed } from './office-guest-preload'

export type OfficePackLang = '' | 'en' | 'fr' | 'de' | 'zh-CN' | 'zh-Hant' | 'ja' | 'ko'
export type OfficePackLook = '' | 'classic' | 'paper' | 'paper2016'

export interface OfficePackSettings {
  /** Author name for track changes/comments (Write) and file creator (Sheets). '' = editor default. */
  userName: string
  /** Initials beside markup comments. '' = editor default. */
  userInitials: string
  /** Where saved files land. null = Beam's office-pack-files folder. */
  saveDir: string | null
  /** 'ask' = native Save-As dialog on every save; 'default' = straight to saveDir. */
  saveMode: 'ask' | 'default'
  /** UI language of the suite; '' = the suite's own default (auto). */
  lang: OfficePackLang
  /** Suite chrome; '' = suite default. 'paper2016' is the ribbon layout. */
  look: OfficePackLook
  /** Default font for new spreadsheets (the editors read it there); '' = editor default. */
  defaultFont: string
  /** Default font size in pt; 0 = editor default. */
  defaultFontSize: number
  /** Spell-check-as-you-type (Write/Slides). */
  spell: boolean
}

export const DEFAULT_OFFICE_PACK_SETTINGS: OfficePackSettings = {
  userName: '',
  userInitials: '',
  saveDir: null,
  saveMode: 'default',
  lang: '',
  look: '',
  defaultFont: '',
  defaultFontSize: 0,
  spell: true
}

const LANGS = new Set(['', 'en', 'fr', 'de', 'zh-CN', 'zh-Hant', 'ja', 'ko'])
const LOOKS = new Set(['', 'classic', 'paper', 'paper2016'])

export function officePackSettingsPath(): string {
  return path.join(app.getPath('userData'), 'office-pack-settings.json')
}

/** Keep only known fields with plausible values; everything else falls back to
 *  its default. The file is user-editable JSON in userData — never trust it. */
function sanitize(raw: unknown): OfficePackSettings {
  const value = (typeof raw === 'object' && raw !== null ? raw : {}) as Record<string, unknown>

  const str = (key: keyof OfficePackSettings): string =>
    typeof value[key] === 'string' ? (value[key] as string) : ''

  const lang = str('lang')
  const look = str('look')
  const size = value.defaultFontSize
  const saveMode = value.saveMode
  const saveDir = value.saveDir

  return {
    userName: str('userName').slice(0, 120),
    userInitials: str('userInitials').slice(0, 12),
    saveDir: typeof saveDir === 'string' && saveDir.trim() ? saveDir : null,
    saveMode: saveMode === 'ask' ? 'ask' : 'default',
    lang: (LANGS.has(lang) ? lang : '') as OfficePackLang,
    look: (LOOKS.has(look) ? look : '') as OfficePackLook,
    defaultFont: str('defaultFont').slice(0, 80),
    defaultFontSize: typeof size === 'number' && size > 0 && size <= 400 ? size : 0,
    spell: typeof value.spell === 'boolean' ? value.spell : DEFAULT_OFFICE_PACK_SETTINGS.spell
  }
}

export async function readOfficePackSettings(): Promise<OfficePackSettings> {
  try {
    return sanitize(JSON.parse(await fsp.readFile(officePackSettingsPath(), 'utf8')))
  } catch {
    return { ...DEFAULT_OFFICE_PACK_SETTINGS }
  }
}

/** Synchronous read for the guest seed channel (sendSync replies in one tick)
 *  and the download interceptor. A missing or corrupt file is the default. */
export function readOfficePackSettingsSync(): OfficePackSettings {
  try {
    return sanitize(JSON.parse(fs.readFileSync(officePackSettingsPath(), 'utf8')))
  } catch {
    return { ...DEFAULT_OFFICE_PACK_SETTINGS }
  }
}

export async function writeOfficePackSettings(patch: unknown): Promise<OfficePackSettings> {
  const current = await readOfficePackSettings()
  const next = sanitize({ ...current, ...(typeof patch === 'object' && patch !== null ? patch : {}) })
  await fsp.writeFile(officePackSettingsPath(), JSON.stringify(next, null, 2), 'utf8')

  return next
}

export function registerOfficePackSettingsIpc(): void {
  ipcMain.handle('beam:office-pack-settings:get', (): Promise<OfficePackSettings> => readOfficePackSettings())
  ipcMain.handle('beam:office-pack-settings:set', (_event, patch: unknown): Promise<OfficePackSettings> =>
    writeOfficePackSettings(patch)
  )
  ipcMain.handle('beam:office-pack-settings:pickSaveDir', async (): Promise<string | null> => {
    const result = await dialog.showOpenDialog({
      title: 'Choose where Office files are saved',
      defaultPath: readOfficePackSettingsSync().saveDir || app.getPath('documents'),
      properties: ['openDirectory', 'createDirectory']
    })

    return result.canceled || result.filePaths.length === 0 ? null : result.filePaths[0]
  })
  // The office guest preload asks for its seed synchronously: it must answer
  // before the guest's first script runs, and a promise cannot.
  ipcMain.on('beam:office-pack-settings:guest-seed', event => {
    event.returnValue = buildOfficeGuestSeed(readOfficePackSettingsSync())
  })
}
