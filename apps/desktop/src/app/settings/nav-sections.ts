import type { SettingsView } from './types'

export interface SettingsNavSection {
  labelKey: 'general' | 'modelsReasoning' | 'securityAccess'
  views: readonly SettingsView[]
}

export const SETTINGS_NAV_SECTIONS: readonly SettingsNavSection[] = [
  {
    labelKey: 'modelsReasoning', // AGENT
    views: ['config:model', 'providers', 'config:chat', 'config:workspace', 'config:browser', 'plugins']
  },
  {
    labelKey: 'securityAccess', // ACCESS & SAFETY
    views: ['config:safety', 'gateway', 'keys', 'vault']
  },
  {
    labelKey: 'general', // APP
    views: [
      'config:appearance',
      'office-space',
      'config:memory',
      'config:voice',
      'sessions',
      'notifications',
      'keybinds',
      'config:advanced',
      'about'
    ]
  }
]
