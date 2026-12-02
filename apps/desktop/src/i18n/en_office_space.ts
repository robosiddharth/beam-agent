import type { OfficeSpaceTranslations } from './types_office_space'

// Settings > Beam Space, composed by en.ts as `settings.officeSpace`.
export const enOfficeSpace: OfficeSpaceTranslations = {
  title: 'Beam Space',
  intro:
    'Defaults for the Office Pack editors (Write, Sheets, Slides). Each editor’s own Tools > Options stays authoritative for per-app behavior.',
  identityTitle: 'Your identity',
  identityDesc: 'Used as the author on tracked changes, comments, and files you save.',
  userName: 'Name',
  userInitials: 'Initials',
  savingTitle: 'Saving',
  saveMode: 'Save flow',
  askEachTime: 'Ask where to save each time',
  straightToFolder: 'Save straight to my folder',
  saveDir: 'Save location',
  saveDirDesc: 'Files you save in the editors land here.',
  beamFolder: "Beam's Office folder",
  chooseFolder: 'Choose…',
  editorsTitle: 'Editors',
  language: 'Language',
  languageDesc: 'Menus and buttons of all three editors.',
  languageAuto: 'Editor default (auto)',
  look: 'Look',
  lookDesc: 'The suite’s chrome. Paper 2016 is the ribbon layout.',
  lookClassic: 'Office 2003 style',
  lookPaper: 'Paper',
  lookRibbon: 'Paper 2016 (ribbon)',
  fontTitle: 'Default font (Sheets)',
  fontDesc: 'Font and size for new spreadsheets. Write and Slides keep their own defaults.',
  fontPlaceholder: 'Editor default',
  fontSize: 'Size',
  spell: 'Spell check as you type',
  spellDesc: 'Checked continuously in Write and Slides.',
  recoveryNote: 'Unsaved changes are kept automatically for recovery — nothing to configure.'
}
