import { existsSync } from 'node:fs'
import path from 'node:path'

import { buildDesktopBackendEnv } from './backend-env'
import { execProbe, PROBE_TIMEOUT_MS } from './backend-probes'
import { resolveInstallationLauncher } from './updater-process'

export interface SourceBackend {
  kind: 'command' | 'python'
  label: string
  command: string
  args: string[]
  env: NodeJS.ProcessEnv
  root: string
  bootstrap: false
  shell: boolean
  local: 'installed'
  readyFile?: boolean
}

interface SourceOptions {
  isWindows?: boolean
  env?: NodeJS.ProcessEnv
}

/** Package root of the Python engine, newest name first. */
const ENGINE_PACKAGE_DIRS: readonly string[] = ['beam_cli', 'beam_cli']

function enginePackage(root: string): string | null {
  return ENGINE_PACKAGE_DIRS.find(name => existsSync(path.join(root, name, 'main.py'))) ?? null
}

/**
 * The interpreter a managed install owns. Beam ships no terminal CLI, so the
 * desktop spawns the engine module directly from the installation's venv.
 */
function installationPython(root: string, isWindows: boolean): string | null {
  const candidates: string[] = isWindows
    ? [path.join(root, 'venv', 'Scripts', 'python.exe'), path.join(root, '.venv', 'Scripts', 'python.exe')]
    : [path.join(root, 'venv', 'bin', 'python'), path.join(root, '.venv', 'bin', 'python')]

  const found = candidates.find(existsSync)
  if (found) return found
  // Sovereign local fallback: system Python (PATH lookup at probe time).
  // Return the bare name so execProbe resolves it locally; no download.
  return isWindows ? 'python' : process.platform === 'darwin' ? 'python3' : 'python3'
}

/** Keep the pinned interpreter. PM owns the module selection. */
export async function resolveSourceInstallationBackend(
  root: string,
  args: string[],
  options: SourceOptions & { beamHome?: string } = {}
): Promise<SourceBackend | null> {
  const packageDir: string | null = enginePackage(root)

  if (!packageDir) {
    return null
  }

  const isWindows: boolean = options.isWindows ?? process.platform === 'win32'
  const baseEnv: NodeJS.ProcessEnv = buildDesktopBackendEnv({ currentEnv: options.env ?? process.env })
  const hasVenv: boolean = (isWindows
    ? [path.join(root, 'venv', 'Scripts', 'python.exe'), path.join(root, '.venv', 'Scripts', 'python.exe')]
    : [path.join(root, 'venv', 'bin', 'python'), path.join(root, '.venv', 'bin', 'python')]
  ).some(existsSync)
  const launcher: string | null = resolveInstallationLauncher(root, isWindows, options.beamHome)

  if (hasVenv || !launcher) {
    const python: string | null = installationPython(root, isWindows)

    if (python) {
      // The checkout is not installed into the venv: name it explicitly, exactly
      // like the developer-override backend does.
      const env: NodeJS.ProcessEnv = { ...baseEnv, PYTHONPATH: root }

      try {
        await execProbe(python, ['-c', `import ${packageDir}.main`], {
          cwd: root,
          env: options.env ? { ...options.env, ...env } : { ...process.env, ...env },
          stdio: 'ignore',
          timeout: PROBE_TIMEOUT_MS,
          windowsHide: true
        })

        return {
          kind: 'python',
          label: `Beam at ${root}`,
          command: python,
          args: ['-m', `${packageDir}.main`, ...args],
          env,
          root,
          bootstrap: false,
          shell: false,
          local: 'installed'
        }
      } catch {
        return null
      }
    }
  }

  // Pre-rename installs published a console launcher instead of a venv. Keep
  // that rung for runtimes the desktop has not migrated yet.
  if (!launcher) {
    return null
  }

  const shell: boolean = isWindows && /\.(cmd|bat)$/i.test(launcher)
  const command: string = shell ? `"${launcher}"` : launcher
  const localBinPrefix: string = path.resolve(root, '.beam', 'bin') + path.sep
  const isLocalLauncher: boolean = path.resolve(launcher).startsWith(localBinPrefix)

  if (!isLocalLauncher) {
    try {
      await execProbe(command, ['--version'], {
        cwd: root,
        env: options.env ? { ...options.env, ...baseEnv } : { ...process.env, ...baseEnv },
        shell,
        stdio: 'ignore',
        timeout: PROBE_TIMEOUT_MS,
        windowsHide: true
      })
    } catch {
      return null
    }
  }

  return {
    kind: 'command',
    label: `Beam at ${root}`,
    command,
    args: [...args],
    env: baseEnv,
    root,
    bootstrap: false,
    shell,
    local: 'installed'
  }
}

/** Developer overrides retain their interpreter, even outside the checkout. */
export function createSourcePythonBackend(
  root: string,
  python: string | null,
  args: string[],
  options: SourceOptions = {}
): SourceBackend | null {
  if (!python) {
    return null
  }

  const packageDir: string = enginePackage(root) ?? 'beam_cli'
  let command: string = python

  if ((options.isWindows ?? process.platform === 'win32') && /[\\/]pythonw\.exe$/i.test(python)) {
    // Use only the console interpreter beside the selected windowless one.
    const consolePython: string = python.replace(/pythonw\.exe$/i, 'python.exe')

    if (existsSync(consolePython)) {
      command = consolePython
    }
  }

  return {
    kind: 'python',
    label: `Beam source at ${root}`,
    command,
    args: ['-m', `${packageDir}.main`, ...args],
    // The backend runs in the user's workspace cwd, and the selected
    // interpreter need not have this checkout installed: name it explicitly.
    // (The scrubbed inherited value could point at another checkout.)
    env: {
      ...buildDesktopBackendEnv({ currentEnv: options.env ?? process.env }),
      PYTHONPATH: root,
      PYTHONUNBUFFERED: '1'
    },
    root,
    bootstrap: false,
    shell: false,
    local: 'installed',
    readyFile: true
  }
}
