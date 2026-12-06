/**
 * Settings > Beam Space — the cross-cutting defaults for the Office Pack
 * editors (Write / Sheets / Slides): who the author is, where saves land,
 * and the suite's language/look/fonts. Per-app editing behavior stays in
 * each editor's own Tools > Options — this page only owns what spans all
 * three apps, and empty values mean "leave the editor's default alone" so
 * nothing the user tuned inside an editor gets clobbered.
 *
 * Writes go through the typed bridge; Electron owns the file and the office
 * guest preload seeds the editors from it before their scripts run.
 */

import { useStore } from '@nanostores/react'
import { type ReactNode, useEffect, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useI18n } from '@/i18n'
import { FolderOpen, Palette, Save, Users } from '@/lib/icons'
import { cn } from '@/lib/utils'
import { $officePackSettings, refreshOfficePackSettings, saveOfficePackSettings } from '@/store/office-pack-settings'

import type { OfficePackSettings } from '../../../electron/office-pack-settings'

import { ListRow, SectionHeading, SettingsContent, ToggleRow } from './primitives'
import { SETTING_IDS, settingElementId } from './settings-manifest'

const CONTROL_TEXT = 'text-[length:var(--conversation-caption-font-size)]'
const CAPTION = 'text-[length:var(--conversation-caption-font-size)] text-(--ui-text-tertiary)'

function Caption({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn(CAPTION, className)}>{children}</p>
}

const OFFICE_SPACE_IDS = SETTING_IDS['office-space']

interface LangOption {
  id: string
  label: string
}

// The suite's own language list (common/lang.js in the pack), proper names.
const LANGS: LangOption[] = [
  { id: 'en', label: 'English' },
  { id: 'fr', label: 'Français' },
  { id: 'de', label: 'Deutsch' },
  { id: 'zh-CN', label: '简体中文' },
  { id: 'zh-Hant', label: '繁體中文' },
  { id: 'ja', label: '日本語' },
  { id: 'ko', label: '한국어' }
]

/** A text field that drafts locally and commits on blur/Enter, so typing
 *  neither rewrites the settings file per keystroke nor fights async reads. */
function DraftInput({
  commit,
  disabled,
  placeholder,
  value
}: {
  commit: (value: string) => void
  disabled?: boolean
  placeholder?: string
  value: string
}) {
  const [draft, setDraft] = useState(value)

  useEffect(() => {
    setDraft(value)
  }, [value])

  return (
    <Input
      className={cn('h-8 w-full min-w-40 text-xs', CONTROL_TEXT)}
      disabled={disabled}
      onBlur={() => {
        if (draft !== value) {
          commit(draft)
        }
      }}
      onChange={event => setDraft(event.target.value)}
      onKeyDown={event => {
        if (event.key === 'Enter') {
          event.currentTarget.blur()
        }
      }}
      placeholder={placeholder}
      value={draft}
    />
  )
}

export function OfficeSpaceSettings() {
  const { t } = useI18n()
  const copy = t.settings.officeSpace
  const settings = useStore($officePackSettings)

  if (!window.beamDesktop?.officePackSettings) {
    return (
      <SettingsContent>
        <Caption>{t.settings.officeSpace.title}</Caption>
      </SettingsContent>
    )
  }

  if (!settings) {
    return (
      <SettingsContent>
        <SectionHeading icon={Palette} page title={copy.title} />
        <Caption className="mb-3">{copy.intro}</Caption>
      </SettingsContent>
    )
  }

  const save = (patch: Partial<OfficePackSettings>): void => {
    void saveOfficePackSettings(patch)
  }

  const pickSaveDir = async (): Promise<void> => {
    const dir = await window.beamDesktop.officePackSettings.pickSaveDir()

    if (dir) {
      save({ saveDir: dir })
    }
  }

  const langValue = settings.lang || 'auto'
  const lookValue = settings.look || 'auto'
  const fontShown = settings.defaultFont || ''
  const sizeShown = settings.defaultFontSize ? String(settings.defaultFontSize) : ''

  return (
    <SettingsContent>
      <SectionHeading icon={Palette} page title={copy.title} />
      <Caption className="mb-3">{copy.intro}</Caption>

      <SectionHeading icon={Users} title={copy.identityTitle} />
      <ListRow
        action={
          <div className="flex w-full flex-col gap-2">
            <div className="flex items-center gap-2">
              <Caption className="w-14 shrink-0">{copy.userName}</Caption>
              <DraftInput
                commit={value => save({ userName: value })}
                placeholder="e.g. Ada Lovelace"
                value={settings.userName}
              />
            </div>
            <div className="flex items-center gap-2">
              <Caption className="w-14 shrink-0">{copy.userInitials}</Caption>
              <DraftInput
                commit={value => save({ userInitials: value })}
                placeholder="e.g. AL"
                value={settings.userInitials}
              />
            </div>
          </div>
        }
        description={copy.identityDesc}
        id={settingElementId(OFFICE_SPACE_IDS.identity)}
        title={copy.identityTitle}
      />

      <SectionHeading icon={Save} title={copy.savingTitle} />
      <ListRow
        action={
          <Select
            onValueChange={value => save({ saveMode: value as OfficePackSettings['saveMode'] })}
            value={settings.saveMode}
          >
            <SelectTrigger aria-label={copy.saveMode} className={cn('min-w-48', CONTROL_TEXT)}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ask">{copy.askEachTime}</SelectItem>
              <SelectItem value="default">{copy.straightToFolder}</SelectItem>
            </SelectContent>
          </Select>
        }
        id={settingElementId(OFFICE_SPACE_IDS.saveMode)}
        title={copy.saveMode}
      />
      <ListRow
        action={
          <>
            <Button className="gap-1.5" onClick={() => void pickSaveDir()} size="sm" type="button" variant="outline">
              <FolderOpen />
              {copy.chooseFolder}
            </Button>
            {settings.saveDir && (
              <Button
                className="gap-1.5"
                onClick={() => save({ saveDir: null })}
                size="sm"
                type="button"
                variant="ghost"
              >
                {copy.beamFolder}
              </Button>
            )}
          </>
        }
        below={
          settings.saveDir ? <Caption className="mt-2 font-mono text-[10.5px]">{settings.saveDir}</Caption> : undefined
        }
        description={copy.saveDirDesc}
        id={settingElementId(OFFICE_SPACE_IDS.saveDir)}
        title={copy.saveDir}
      />

      <SectionHeading icon={Palette} title={copy.editorsTitle} />
      <ListRow
        action={
          <Select
            onValueChange={value => save({ lang: (value === 'auto' ? '' : value) as OfficePackSettings['lang'] })}
            value={langValue}
          >
            <SelectTrigger aria-label={copy.language} className={cn('min-w-48', CONTROL_TEXT)}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="auto">{copy.languageAuto}</SelectItem>
              {LANGS.map(lang => (
                <SelectItem key={lang.id} value={lang.id}>
                  {lang.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
        description={copy.languageDesc}
        id={settingElementId(OFFICE_SPACE_IDS.language)}
        title={copy.language}
      />
      <ListRow
        action={
          <Select
            onValueChange={value => save({ look: (value === 'auto' ? '' : value) as OfficePackSettings['look'] })}
            value={lookValue}
          >
            <SelectTrigger aria-label={copy.look} className={cn('min-w-48', CONTROL_TEXT)}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="auto">{copy.languageAuto}</SelectItem>
              <SelectItem value="classic">{copy.lookClassic}</SelectItem>
              <SelectItem value="paper">{copy.lookPaper}</SelectItem>
              <SelectItem value="paper2016">{copy.lookRibbon}</SelectItem>
            </SelectContent>
          </Select>
        }
        description={copy.lookDesc}
        id={settingElementId(OFFICE_SPACE_IDS.look)}
        title={copy.look}
      />
      <ListRow
        action={
          <div className="flex items-center gap-2">
            <DraftInput
              commit={value => save({ defaultFont: value })}
              placeholder={copy.fontPlaceholder}
              value={fontShown}
            />
            <Input
              aria-label={copy.fontSize}
              className={cn('h-8 w-20 text-xs', CONTROL_TEXT)}
              onBlur={event => {
                const size = Number.parseInt(event.target.value, 10)

                if (!Number.isNaN(size) && size > 0 && size !== settings.defaultFontSize) {
                  save({ defaultFontSize: size })
                }
              }}
              placeholder={copy.fontPlaceholder}
              type="number"
              value={sizeShown}
            />
          </div>
        }
        description={copy.fontDesc}
        id={settingElementId(OFFICE_SPACE_IDS.font)}
        title={copy.fontTitle}
      />
      <ToggleRow
        checked={settings.spell}
        description={copy.spellDesc}
        id={settingElementId(OFFICE_SPACE_IDS.spell)}
        label={copy.spell}
        onChange={on => save({ spell: on })}
      />

      <div className="mt-4 flex flex-col gap-2">
        <Button
          className="self-start"
          onClick={() => void refreshOfficePackSettings()}
          size="sm"
          type="button"
          variant="outline"
        >
          Reload
        </Button>
        <Caption>{copy.recoveryNote}</Caption>
      </div>
    </SettingsContent>
  )
}
