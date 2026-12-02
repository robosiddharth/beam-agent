// Typed re-export of the pure path core. See data-paths.mjs for the rules.

export interface BeamHomeOptions {
  home: string
  env?: NodeJS.ProcessEnv
  platform?: NodeJS.Platform
  directoryExists?: (filePath: string) => boolean
  readWindowsHome?: () => string | null
}

export {
  desktopUserDataOverride,
  platformDefaultBeamHome,
  resolveDesktopBeamHome,
  resolveDesktopUserData
} from './data-paths.mjs'
