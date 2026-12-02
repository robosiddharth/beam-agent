import { contextBridge, ipcRenderer, webFrame, webUtils } from 'electron'

import type { DesktopProfileRoute } from './desktop-profile'
import type { HudModifierApi, HudModifierStatus } from './hud-modifier-types'
import { customWindowControlsEnabled } from './window-controls'

// Which translucency the OS can back. Asked synchronously because the renderer
// needs it before its first paint, and answered by main because deciding it
// needs `os.release()` — a sandboxed preload may only require electron, events,
// timers and url, so importing node:os here throws before contextBridge runs
// and takes the ENTIRE bridge down with it (window.beamDesktop undefined =>
// "Desktop IPC bridge is unavailable"). No reply means no glass, which degrades
// to an ordinary opaque window rather than a page thinned over nothing.
const translucencySupport = ipcRenderer.sendSync('beam:translucency:support')
const hudWindowing = ipcRenderer.sendSync('beam:hud:windowing')
const hudNativeDrag = hudWindowing?.nativeDrag === true

const launchFlags: { localModels?: boolean; guestOnboarding?: boolean } | undefined =
  ipcRenderer.sendSync('beam:feature-flags')

// Local, sanitized skin payload for the first renderer theme paint. This does
// not wait on `gateway.ready`, so an unreachable remote primary cannot force
// the built-in palette over the skin configured on this machine.
const localSkin = ipcRenderer.sendSync('beam:skin:local')

import { unwrapExpectedNotFound } from './api-expected-404'

contextBridge.exposeInMainWorld('beamDesktop', {
  glassSupported: translucencySupport?.glass === true,
  translucencySupported: translucencySupport?.translucency === true,
  // Launch-flag fact: the app was started with --local, so the renderer may
  // show the local-models surfaces. Static for the window's lifetime.
  localModelsEnabled: launchFlags?.localModels === true,
  // Launch-flag fact: the Beam free tier is on for this launch
  // (BEAM_GUEST_ONBOARDING=1 or --guest-onboarding). Read-only; the same
  // decision is stamped onto every backend the app spawns.
  guestOnboardingEnabled: launchFlags?.guestOnboarding === true,
  localSkin: localSkin && typeof localSkin === 'object' ? localSkin : null,
  getConnection: (profile, opts) => ipcRenderer.invoke('beam:connection', profile, opts),
  // Loopback origin that hosts YouTube's player for the file:// renderer.
  getEmbedHostOrigin: () => ipcRenderer.invoke('beam:embed-host:origin'),
  // Registry-scoped backend resolution: { connectionId, profile } → descriptor.
  getConnectionFor: payload => ipcRenderer.invoke('beam:connection:for', payload),
  getProfileRoutes: profiles => ipcRenderer.invoke('beam:plugin-profile-routes', profiles),
  revalidateConnection: () => ipcRenderer.invoke('beam:connection:revalidate'),
  touchBackend: (profile, options) => ipcRenderer.invoke('beam:backend:touch', profile, options),
  getPoolLimits: () => ipcRenderer.invoke('beam:pool-limits:get'),
  setPoolLimits: limits => ipcRenderer.invoke('beam:pool-limits:set', limits),
  getGatewayWsUrl: profile => ipcRenderer.invoke('beam:gateway:ws-url', profile),
  // Registry-scoped fresh WS URL: { connectionId, profile } → result shape of
  // getGatewayWsUrl, minted against that connection's backend.
  getGatewayWsUrlFor: payload => ipcRenderer.invoke('beam:gateway:ws-url-for', payload),
  // Union agent roster across every registered connection.
  getAgentRoster: () => ipcRenderer.invoke('beam:agents:roster'),
  openSessionWindow: (sessionId, opts) => ipcRenderer.invoke('beam:window:openSession', sessionId, opts),
  openSessionInTerminal: (sessionId, opts) => ipcRenderer.invoke('beam:window:openInTerminal', sessionId, opts),
  openWindow: (options?: DesktopProfileRoute) => ipcRenderer.invoke('beam:window:openInstance', options),
  openWorkspaceWindow: (subroute?: string) => ipcRenderer.invoke('beam:window:openWorkspace', subroute),
  openBrowserWindow: tabId => ipcRenderer.invoke('beam:window:openBrowser', tabId),
  windowRelay: {
    send: payload => ipcRenderer.send('beam:window:relay', payload),
    onMessage: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:window:relay', listener)

      return () => ipcRenderer.removeListener('beam:window:relay', listener)
    }
  },
  onBrowserPopoutClosed: callback => {
    const listener = (_event, tabId) => callback(tabId)
    ipcRenderer.on('beam:browser-popout:closed', listener)

    return () => ipcRenderer.removeListener('beam:browser-popout:closed', listener)
  },
  claimAmbientCue: key => ipcRenderer.invoke('beam:ambient:claim', key),
  windowControls: {
    custom: customWindowControlsEnabled(),
    minimize: () => ipcRenderer.send('beam:window-control', 'minimize'),
    toggleMaximize: () => ipcRenderer.send('beam:window-control', 'toggle-maximize'),
    close: () => ipcRenderer.send('beam:window-control', 'close')
  },
  wakeIndicator: {
    getState: () => ipcRenderer.invoke('beam:wake-indicator:get'),
    setState: state => ipcRenderer.send('beam:wake-indicator:set', state),
    onState: callback => {
      const listener = (_event, state) => callback(state)
      ipcRenderer.on('beam:wake-indicator:state', listener)

      return () => ipcRenderer.removeListener('beam:wake-indicator:state', listener)
    }
  },
  chatOnboarding: {
    size: mode => ipcRenderer.send('beam:window:size', mode)
  },
  petOverlay: {
    // Main renderer → main process: window lifecycle + drag. `request` is
    // `{ bounds, screen }`; resolves with the screen bounds it actually used.
    open: request => ipcRenderer.invoke('beam:pet-overlay:open', request),
    close: () => ipcRenderer.invoke('beam:pet-overlay:close'),
    setBounds: bounds => ipcRenderer.send('beam:pet-overlay:set-bounds', bounds),
    setIgnoreMouse: ignore => ipcRenderer.send('beam:pet-overlay:ignore-mouse', ignore),
    // Flip the overlay focusable (and focus it) while the composer needs keys.
    setFocusable: focusable => ipcRenderer.send('beam:pet-overlay:set-focusable', focusable),
    // Main renderer → overlay (forwarded by main): push the latest pet state.
    pushState: payload => ipcRenderer.send('beam:pet-overlay:state', payload),
    // Overlay → main renderer (forwarded by main): pop back in / composer submit.
    control: payload => ipcRenderer.send('beam:pet-overlay:control', payload),
    // Overlay subscribes to state pushes.
    onState: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:pet-overlay:state', listener)

      return () => ipcRenderer.removeListener('beam:pet-overlay:state', listener)
    },
    // Main renderer subscribes to overlay control messages.
    onControl: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:pet-overlay:control', listener)

      return () => ipcRenderer.removeListener('beam:pet-overlay:control', listener)
    }
  },
  // HUD mode: the chrome-free floating chat. A full app renderer (own gateway)
  // sized as a floating bar, so it mounts the real composer. Main owns the
  // window; `onChanged` keeps every window's toggle truthful.
  hud: {
    nativeDrag: hudNativeDrag,
    windowing: {
      clientPlacement: hudWindowing?.clientPlacement !== false,
      controlDrag: hudWindowing?.controlDrag === true,
      nativeDrag: hudNativeDrag,
      solid: hudWindowing?.solid === true,
      workspaceTransfer: hudWindowing?.workspaceTransfer === true
    },
    open: request => ipcRenderer.invoke('beam:hud:open', request),
    close: () => ipcRenderer.invoke('beam:hud:close'),
    setIgnoreMouse: ignore => ipcRenderer.send('beam:hud:ignore-mouse', ignore),
    beginMove: () => ipcRenderer.send('beam:hud:begin-move'),
    endMove: () => ipcRenderer.send('beam:hud:end-move'),
    moveBy: delta => ipcRenderer.send('beam:hud:move-by', delta),
    setWorkspaceTransfer: transferring => ipcRenderer.send('beam:hud:workspace-transfer', transferring),
    setBounds: bounds => ipcRenderer.send('beam:hud:set-bounds', bounds),
    resetLayout: () => ipcRenderer.invoke('beam:hud:reset-layout'),
    // Whether the band covers the window below the bar. Main pairs it with the
    // user's translucency setting to decide the native frost (macOS vibrancy /
    // Windows 11 DWM backdrop) — see hudFrostFor.
    setFrost: showing => ipcRenderer.invoke('beam:hud:frost', showing),
    // The HUD tells main which session it is on; main hands that back to the
    // app window when the HUD closes, so the app can re-home onto it.
    setSession: sessionId => ipcRenderer.send('beam:hud:session', sessionId),
    onGoto: callback => {
      const listener = (_event, sessionId) => callback(sessionId)
      ipcRenderer.on('beam:hud:goto', listener)

      return () => ipcRenderer.removeListener('beam:hud:goto', listener)
    },
    onChanged: callback => {
      const listener = (_event, state) => callback(state)
      ipcRenderer.on('beam:hud:changed', listener)

      return () => ipcRenderer.removeListener('beam:hud:changed', listener)
    },
    // Linux only, and silent elsewhere: where the cursor is, in page
    // coordinates, or null when it has left the window. Stands in for the
    // mousemove that `setIgnoreMouseEvents(true, { forward: true })` delivers on
    // macOS and Windows but not here.
    onCursor: callback => {
      const listener = (_event, point) => callback(point)
      ipcRenderer.on('beam:hud:cursor', listener)

      return () => ipcRenderer.removeListener('beam:hud:cursor', listener)
    },
    // Main's game-overlay watch: whether a fullscreen app (a game) is under
    // the HUD, so the renderer can step back to the low-opacity overlay
    // treatment while one owns the screen.
    onGameOverlay: callback => {
      const listener = (_event, state) => callback(state)
      ipcRenderer.on('beam:hud:game-overlay', listener)

      return () => ipcRenderer.removeListener('beam:hud:game-overlay', listener)
    },
    // Emergency kill switch / run halt trigger
    stopRun: () => ipcRenderer.invoke('beam:hud:stop-run'),
    // Virtual mouse telemetry event subscription for Ghost HUD overlay
    onVirtualMouse: callback => {
      const listener = (_event, eventData) => callback(eventData)
      ipcRenderer.on('beam:virtual-mouse:event', listener)

      return () => ipcRenderer.removeListener('beam:virtual-mouse:event', listener)
    },
    emitVirtualMouse: eventData => ipcRenderer.send('beam:virtual-mouse:event', eventData),
    onCancelRun: callback => {
      const listener = () => callback()
      ipcRenderer.on('beam:run:cancel', listener)

      return () => ipcRenderer.removeListener('beam:run:cancel', listener)
    }
  },
  hudModifier: {
    getSettings: () => ipcRenderer.invoke('beam:hud-modifier:settings:get'),
    setEnabled: enabled => ipcRenderer.invoke('beam:hud-modifier:settings:set', enabled),
    openPermissionSettings: () => ipcRenderer.invoke('beam:hud-modifier:permission'),
    onStatus: callback => {
      const listener = (_event: Electron.IpcRendererEvent, status: HudModifierStatus) => callback(status)
      ipcRenderer.on('beam:hud-modifier:status', listener)

      return () => ipcRenderer.removeListener('beam:hud-modifier:status', listener)
    }
  } satisfies HudModifierApi,
  // macOS native screenshot gesture; captures require a main-issued request.
  screenshot:
    process.platform === 'darwin'
      ? {
          getSettings: () => ipcRenderer.invoke('beam:screenshot:settings:get'),
          setEnabled: enabled => ipcRenderer.invoke('beam:screenshot:settings:set', enabled),
          openPermissionSettings: kind => ipcRenderer.invoke('beam:screenshot:permission', kind),
          capture: requestId => ipcRenderer.invoke('beam:screenshot:capture', requestId),
          onStatus: callback => {
            const listener = (_event, status) => callback(status)
            ipcRenderer.on('beam:screenshot:status', listener)

            return () => ipcRenderer.removeListener('beam:screenshot:status', listener)
          },
          onRequest: callback => {
            const channel = 'beam:screenshot:request'
            const listener = (_event, requestId) => callback(requestId)

            if (ipcRenderer.listenerCount(channel) === 0) {
              ipcRenderer.send('beam:screenshot:subscribe', true)
            }

            ipcRenderer.on(channel, listener)

            return () => {
              ipcRenderer.removeListener(channel, listener)

              if (ipcRenderer.listenerCount(channel) === 0) {
                ipcRenderer.send('beam:screenshot:subscribe', false)
              }
            }
          }
        }
      : undefined,
  // Quick Entry: the global-hotkey mini composer window. Main owns the OS
  // shortcut + the persisted preference; the quick window only captures text
  // and hands it back, and the primary renderer submits it through the normal
  // prompt path.
  quickEntry: {
    getSettings: () => ipcRenderer.invoke('beam:quick-entry:settings:get'),
    setSettings: patch => ipcRenderer.invoke('beam:quick-entry:settings:set', patch),
    // Invoke returns the delivery result so the draft is not lost (#85590).
    submit: payload => ipcRenderer.invoke('beam:quick-entry:submit', payload),
    // Main cannot invoke the primary renderer, so it receives this ack (#85590).
    ackSubmit: (correlationId, result) => ipcRenderer.send('beam:quick-entry:ack', { correlationId, result }),
    dismiss: () => ipcRenderer.send('beam:quick-entry:dismiss'),
    // Primary renderer → main → quick window: gateway connection state + the
    // recent-session options the target picker offers. Main caches the latest
    // payload so a freshly spawned quick window starts from truth.
    pushState: payload => ipcRenderer.send('beam:quick-entry:state', payload),
    // Quick window subscribes to those pushes.
    onState: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:quick-entry:state', listener)

      return () => ipcRenderer.removeListener('beam:quick-entry:state', listener)
    },
    // Main → primary renderer: a submit captured by the quick window.
    onSubmit: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:quick-entry:submit', listener)

      return () => ipcRenderer.removeListener('beam:quick-entry:submit', listener)
    },
    // Main → quick window: you were just summoned (reset draft + refocus).
    onShown: callback => {
      const listener = () => callback()
      ipcRenderer.on('beam:quick-entry:shown', listener)

      return () => ipcRenderer.removeListener('beam:quick-entry:shown', listener)
    },
    // Main → quick window: the outcome of a submit whose relay already timed
    // out. Delivery is now KNOWN — reconcile the unknown state instead of
    // leaving the user to resend a prompt that may already be delivered.
    onLateResult: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:quick-entry:late-result', listener)

      return () => ipcRenderer.removeListener('beam:quick-entry:late-result', listener)
    }
  },
  getBootProgress: () => ipcRenderer.invoke('beam:boot-progress:get'),
  getConnectionConfig: profile => ipcRenderer.invoke('beam:connection-config:get', profile),
  saveConnectionConfig: payload => ipcRenderer.invoke('beam:connection-config:save', payload),
  applyConnectionConfig: payload => ipcRenderer.invoke('beam:connection-config:apply', payload),
  testConnectionConfig: payload => ipcRenderer.invoke('beam:connection-config:test', payload),
  // Opt-in OS-keychain encryption for stored gateway secrets (default off —
  // see secret-storage-policy.ts). get never touches the OS keychain.
  getSecretStorageEncryption: () => ipcRenderer.invoke('beam:secret-storage:get'),
  setSecretStorageEncryption: (on: boolean) => ipcRenderer.invoke('beam:secret-storage:set', on),
  // v2 multi-connection registry: named agent sources (local / remote / cloud / ssh).
  connections: {
    list: () => ipcRenderer.invoke('beam:connections:list'),
    save: payload => ipcRenderer.invoke('beam:connections:save', payload),
    remove: id => ipcRenderer.invoke('beam:connections:remove', id),
    setPrimary: id => ipcRenderer.invoke('beam:connections:set-primary', id),
    setLaunchMode: mode => ipcRenderer.invoke('beam:connections:set-launch-mode', mode),
    setLastUsed: id => ipcRenderer.invoke('beam:connections:set-last-used', id),
    test: id => ipcRenderer.invoke('beam:connections:test', id),
    updateManaged: id => ipcRenderer.invoke('beam:connections:update-managed', id),
    // Fan out `beam update` to every eligible registered connection.
    // Optional excludeIds skips rows the caller updates through another path.
    updateAll: options => ipcRenderer.invoke('beam:connections:update-all', options),
    // Registry lifecycle push (main → renderer): a connection was removed or
    // materially edited, so secondaries scoped to it must be disposed (and,
    // for edits, re-dialed at the new target).
    onChanged: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:connections:changed', listener)

      return () => ipcRenderer.removeListener('beam:connections:changed', listener)
    }
  },
  sshConfigHosts: () => ipcRenderer.invoke('beam:ssh-config:hosts'),
  sshResolveHost: host => ipcRenderer.invoke('beam:ssh-config:resolve', host),
  probeConnectionConfig: remoteUrl => ipcRenderer.invoke('beam:connection-config:probe', remoteUrl),
  // `options` lets a registry-editor draft sign in BEFORE it is saved: the
  // main process settles the draft's connection id up front so the login
  // window writes into the per-connection cookie jar the saved entry will
  // read (not the legacy shared jar an unsaved URL would fall back to).
  oauthLoginConnectionConfig: (remoteUrl, options) =>
    ipcRenderer.invoke('beam:connection-config:oauth-login', remoteUrl, options),
  oauthLogoutConnectionConfig: remoteUrl => ipcRenderer.invoke('beam:connection-config:oauth-logout', remoteUrl),
  // Beam Cloud: one portal login powers discovery + silent per-agent sign-in
  // (cloud-auto-discovery Phase 3).
  cloud: {
    status: () => ipcRenderer.invoke('beam:cloud:status'),
    login: () => ipcRenderer.invoke('beam:cloud:login'),
    logout: () => ipcRenderer.invoke('beam:cloud:logout'),
    discover: org => ipcRenderer.invoke('beam:cloud:discover', org),
    agentSignIn: dashboardUrl => ipcRenderer.invoke('beam:cloud:agent-sign-in', dashboardUrl)
  },
  profile: {
    getDefault: () => ipcRenderer.invoke('beam:profile:default:get'),
    setDefault: (route: DesktopProfileRoute) => ipcRenderer.invoke('beam:profile:default:set', route),
    onDefaultChanged: (callback: (route: DesktopProfileRoute | null) => void) => {
      const listener = (_event: Electron.IpcRendererEvent, route: DesktopProfileRoute | null) => callback(route)
      ipcRenderer.on('beam:profile:default:changed', listener)

      return () => ipcRenderer.removeListener('beam:profile:default:changed', listener)
    },
    get: () => ipcRenderer.invoke('beam:profile:get'),
    remember: name => ipcRenderer.invoke('beam:profile:remember', name),
    set: name => ipcRenderer.invoke('beam:profile:set', name)
  },
  // The handler resolves an expected 404 with a sentinel instead of rejecting
  // (Electron logs a stack for every rejected invoke). Turn it back into the
  // rejection the renderer expects — see electron/api-expected-404.ts.
  api: request => ipcRenderer.invoke('beam:api', request).then(unwrapExpectedNotFound),
  notify: payload => ipcRenderer.invoke('beam:notify', payload),
  claimStartupLatency: () => ipcRenderer.invoke('beam:startup-latency:claim'),
  requestMicrophoneAccess: () => ipcRenderer.invoke('beam:requestMicrophoneAccess'),
  readWindowBelow: () => ipcRenderer.invoke('beam:window:readBelow'),
  readFileDataUrl: filePath => ipcRenderer.invoke('beam:readFileDataUrl', filePath),
  readFileDataUrlForAttach: filePath => ipcRenderer.invoke('beam:readFileDataUrlForAttach', filePath),
  dataUrlReadMax: {
    get: () => ipcRenderer.invoke('beam:data-url-read-max:get'),
    set: maxMb => ipcRenderer.invoke('beam:data-url-read-max:set', maxMb)
  },
  readFileText: filePath => ipcRenderer.invoke('beam:readFileText', filePath),
  readPluginSource: (filePath: string) => ipcRenderer.invoke('beam:readPluginSource', filePath),
  selectPaths: options => ipcRenderer.invoke('beam:selectPaths', options),
  selectSavePath: options => ipcRenderer.invoke('beam:selectSavePath', options),
  writeClipboard: text => ipcRenderer.invoke('beam:writeClipboard', text),
  readClipboard: () => ipcRenderer.invoke('beam:readClipboard'),
  saveGatewayFile: payload => ipcRenderer.invoke('beam:saveGatewayFile', payload),
  saveImageFromUrl: url => ipcRenderer.invoke('beam:saveImageFromUrl', url),
  contextMenuEdit: command => ipcRenderer.invoke('beam:context-menu:edit', command),
  contextMenuCopyImage: () => ipcRenderer.invoke('beam:context-menu:copy-image'),
  contextMenuSpellcheck: action => ipcRenderer.invoke('beam:context-menu:spellcheck', action),
  contextMenuGuestAddWord: payload => ipcRenderer.invoke('beam:context-menu:guest-add-word', payload),
  onContextMenuSpellcheck: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:context-menu-spellcheck', listener)

    return () => ipcRenderer.removeListener('beam:context-menu-spellcheck', listener)
  },
  saveImageBuffer: (data, ext, name) => ipcRenderer.invoke('beam:saveImageBuffer', { data, ext, name }),
  capturePreview: payload => ipcRenderer.invoke('beam:capturePreview', payload),
  savePastedText: text => ipcRenderer.invoke('beam:savePastedText', { text }),
  saveClipboardImage: () => ipcRenderer.invoke('beam:saveClipboardImage'),
  getPathForFile: file => {
    try {
      return webUtils.getPathForFile(file) || ''
    } catch {
      return ''
    }
  },
  normalizePreviewTarget: (target, baseDir) => ipcRenderer.invoke('beam:normalizePreviewTarget', target, baseDir),
  watchPreviewFile: url => ipcRenderer.invoke('beam:watchPreviewFile', url),
  watchDirectory: dir => ipcRenderer.invoke('beam:watchDirectory', dir),
  stopPreviewFileWatch: id => ipcRenderer.invoke('beam:stopPreviewFileWatch', id),
  setActiveWork: payload => ipcRenderer.send('beam:active-work', payload),
  setTitleBarTheme: payload => ipcRenderer.send('beam:titlebar-theme', payload),
  setNativeTheme: mode => ipcRenderer.send('beam:native-theme', mode),
  setTranslucency: payload => ipcRenderer.send('beam:translucency', payload),
  setKeepAwake: mode => ipcRenderer.send('beam:keep-awake', mode),
  minimizeToTray: {
    get: () => ipcRenderer.invoke('beam:minimize-to-tray:get'),
    set: on => ipcRenderer.invoke('beam:minimize-to-tray:set', on),
    onChanged: callback => {
      const listener = (_event, status) => callback(status)
      ipcRenderer.on('beam:minimize-to-tray:changed', listener)

      return () => ipcRenderer.removeListener('beam:minimize-to-tray:changed', listener)
    }
  },
  setDisableF12: blocked => ipcRenderer.send('beam:devtools:disable-f12', blocked),
  setF12ShortcutActive: active => ipcRenderer.send('beam:f12ShortcutActive', Boolean(active)),
  onF12Shortcut: callback => {
    const listener = (_event, input) => callback(input)
    ipcRenderer.on('beam:f12-shortcut', listener)

    return () => ipcRenderer.removeListener('beam:f12-shortcut', listener)
  },
  setPreviewShortcutActive: active => ipcRenderer.send('beam:previewShortcutActive', Boolean(active)),
  setPreviewGuestHidden: (webContentsId, hidden) =>
    ipcRenderer.send('beam:preview-guest-hidden', { webContentsId, hidden: Boolean(hidden) }),
  openExternal: url => ipcRenderer.invoke('beam:openExternal', url),
  freeTierChallenge: {
    // Load the account service's challenge page in a hidden window (revealed
    // only if the page asks for the human). Resolves with how it ended.
    run: request => ipcRenderer.invoke('beam:freeTierChallenge:run', request)
  },
  mcpOauth: {
    // One-shot loopback listener for MCP OAuth against remote backends: bind
    // on this machine, hand redirectUri to mcp.servers.oauth.start, then wait
    // for the provider redirect and relay code/state via oauth.callback.
    listen: () => ipcRenderer.invoke('beam:mcp-oauth:listen'),
    wait: (id, timeoutMs) => ipcRenderer.invoke('beam:mcp-oauth:wait', id, timeoutMs),
    cancel: id => ipcRenderer.invoke('beam:mcp-oauth:cancel', id)
  },
  openPreviewInBrowser: url => ipcRenderer.invoke('beam:openPreviewInBrowser', url),
  reachPreviewUrl: url => ipcRenderer.invoke('beam:preview:reach', url),
  setActiveConnectionRoute: route => ipcRenderer.send('beam:connection:active-route', route),
  fetchLinkTitle: url => ipcRenderer.invoke('beam:fetchLinkTitle', url),
  resolveFavicon: url => ipcRenderer.invoke('beam:resolveFavicon', url),
  sanitizeWorkspaceCwd: cwd => ipcRenderer.invoke('beam:workspace:sanitize', cwd),
  settings: {
    getDefaultProjectDir: () => ipcRenderer.invoke('beam:setting:defaultProjectDir:get'),
    setDefaultProjectDir: dir => ipcRenderer.invoke('beam:setting:defaultProjectDir:set', dir),
    pickDefaultProjectDir: () => ipcRenderer.invoke('beam:setting:defaultProjectDir:pick')
  },
  zoom: {
    // Current zoom of this window, as { level, percent }.
    get: () => ipcRenderer.invoke('beam:zoom:get'),
    // Synchronous zoom factor (1 = 100%). Coordinate math needs it in the
    // same tick as the event it converts, so no IPC round-trip here.
    factor: () => webFrame.getZoomFactor(),
    setPercent: percent => ipcRenderer.send('beam:zoom:set-percent', percent),
    // Fires on every zoom change, including the Ctrl/Cmd +/-/0 shortcuts,
    // so the settings UI can stay in sync with the keyboard.
    onChanged: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:zoom:changed', listener)

      return () => ipcRenderer.removeListener('beam:zoom:changed', listener)
    }
  },
  revealLogs: () => ipcRenderer.invoke('beam:logs:reveal'),
  getRecentLogs: () => ipcRenderer.invoke('beam:logs:recent'),
  // Fire-and-forget: persists a renderer error-boundary catch (with component
  // stack) to desktop.log so crashes survive the window (#79428).
  reportRendererError: report => ipcRenderer.send('beam:logs:renderer-error', report),
  logLine: (line: string): void => ipcRenderer.send('beam:logs:renderer-line', line),
  readDir: dirPath => ipcRenderer.invoke('beam:fs:readDir', dirPath),
  gitRoot: startPath => ipcRenderer.invoke('beam:fs:gitRoot', startPath),
  revealPath: targetPath => ipcRenderer.invoke('beam:fs:reveal', targetPath),
  openDir: dirPath => ipcRenderer.invoke('beam:fs:openDir', dirPath),
  desktopPluginsRoot: () => ipcRenderer.invoke('beam:fs:desktopPluginsRoot'),
  reconcileDesktopPlugins: () => ipcRenderer.invoke('beam:fs:reconcileDesktopPlugins'),
  logsRoot: (profile?: string) => ipcRenderer.invoke('beam:fs:logsRoot', profile),
  renamePath: (targetPath, newName) => ipcRenderer.invoke('beam:fs:rename', targetPath, newName),
  writeTextFile: (filePath, content) => ipcRenderer.invoke('beam:fs:writeText', filePath, content),
  trashPath: targetPath => ipcRenderer.invoke('beam:fs:trash', targetPath),
  git: {
    worktreeList: repoPath => ipcRenderer.invoke('beam:git:worktreeList', repoPath),
    worktreeAdd: (repoPath, options) => ipcRenderer.invoke('beam:git:worktreeAdd', repoPath, options),
    worktreeRemove: (repoPath, worktreePath, options) =>
      ipcRenderer.invoke('beam:git:worktreeRemove', repoPath, worktreePath, options),
    branchSwitch: (repoPath, branch) => ipcRenderer.invoke('beam:git:branchSwitch', repoPath, branch),
    branchList: repoPath => ipcRenderer.invoke('beam:git:branchList', repoPath),
    baseBranchList: repoPath => ipcRenderer.invoke('beam:git:baseBranchList', repoPath),
    repoStatus: repoPath => ipcRenderer.invoke('beam:git:repoStatus', repoPath),
    fileDiff: (repoPath, filePath) => ipcRenderer.invoke('beam:git:fileDiff', repoPath, filePath),
    scanRepos: (roots, options) => ipcRenderer.invoke('beam:git:scanRepos', roots, options),
    review: {
      list: (repoPath, scope, baseRef) => ipcRenderer.invoke('beam:git:review:list', repoPath, scope, baseRef),
      diff: (repoPath, filePath, scope, baseRef, staged) =>
        ipcRenderer.invoke('beam:git:review:diff', repoPath, filePath, scope, baseRef, staged),
      stage: (repoPath, filePath) => ipcRenderer.invoke('beam:git:review:stage', repoPath, filePath),
      unstage: (repoPath, filePath) => ipcRenderer.invoke('beam:git:review:unstage', repoPath, filePath),
      revert: (repoPath, filePath) => ipcRenderer.invoke('beam:git:review:revert', repoPath, filePath),
      revParse: (repoPath, ref) => ipcRenderer.invoke('beam:git:review:revParse', repoPath, ref),
      commit: (repoPath, message, push) => ipcRenderer.invoke('beam:git:review:commit', repoPath, message, push),
      commitContext: repoPath => ipcRenderer.invoke('beam:git:review:commitContext', repoPath),
      push: repoPath => ipcRenderer.invoke('beam:git:review:push', repoPath),
      shipInfo: repoPath => ipcRenderer.invoke('beam:git:review:shipInfo', repoPath),
      prList: (repoPath, branches, numbers) =>
        ipcRenderer.invoke('beam:git:review:prList', repoPath, branches, numbers),
      createPr: repoPath => ipcRenderer.invoke('beam:git:review:createPr', repoPath)
    }
  },
  terminal: {
    attach: id => ipcRenderer.invoke('beam:terminal:attach', id),
    cwd: id => ipcRenderer.invoke('beam:terminal:cwd', id),
    dispose: id => ipcRenderer.invoke('beam:terminal:dispose', id),
    resize: (id, size) => ipcRenderer.invoke('beam:terminal:resize', id, size),
    start: options => ipcRenderer.invoke('beam:terminal:start', options),
    write: (id, data) => ipcRenderer.invoke('beam:terminal:write', id, data),
    onData: (id, callback) => {
      const channel = `beam:terminal:${id}:data`
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on(channel, listener)

      return () => ipcRenderer.removeListener(channel, listener)
    },
    onExit: (id, callback) => {
      const channel = `beam:terminal:${id}:exit`
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on(channel, listener)

      return () => ipcRenderer.removeListener(channel, listener)
    }
  },
  // Beam Office Pack (optional downloaded editors): main owns install state
  // and the pack's custom protocol; the renderer mirrors status and drives
  // install/uninstall through here.
  officePack: {
    status: () => ipcRenderer.invoke('beam:office-pack:status'),
    install: (sourceUrl?: string) => ipcRenderer.invoke('beam:office-pack:install', sourceUrl),
    uninstall: () => ipcRenderer.invoke('beam:office-pack:uninstall'),
    onProgress: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:office-pack:progress', listener)

      return () => ipcRenderer.removeListener('beam:office-pack:progress', listener)
    }
  },
  // Beam Space: the editors' cross-cutting defaults (identity, save location,
  // language, look). Main owns the file; the guest preload reads it directly.
  officePackSettings: {
    get: () => ipcRenderer.invoke('beam:office-pack-settings:get'),
    set: patch => ipcRenderer.invoke('beam:office-pack-settings:set', patch),
    pickSaveDir: () => ipcRenderer.invoke('beam:office-pack-settings:pickSaveDir')
  },
  // Beam Calendar (local-first): main owns calendar-store.json and the ICS
  // file dialogs; the renderer edits events through here and does the
  // recurrence/layout semantics itself in pure libs.
  calendar: {
    getAll: () => ipcRenderer.invoke('beam:calendar:getAll'),
    create: event => ipcRenderer.invoke('beam:calendar:create', event),
    update: event => ipcRenderer.invoke('beam:calendar:update', event),
    delete: id => ipcRenderer.invoke('beam:calendar:delete', id),
    setCalendars: calendars => ipcRenderer.invoke('beam:calendar:setCalendars', calendars),
    exportIcs: () => ipcRenderer.invoke('beam:calendar:exportIcs'),
    importIcs: () => ipcRenderer.invoke('beam:calendar:importIcs')
  },
  onClosePreviewRequested: callback => {
    const listener = () => callback()
    ipcRenderer.on('beam:close-preview-requested', listener)

    return () => ipcRenderer.removeListener('beam:close-preview-requested', listener)
  },
  onPreviewNav: callback => {
    const listener = (_event, command) => callback(command)
    ipcRenderer.on('beam:preview-nav', listener)

    return () => ipcRenderer.removeListener('beam:preview-nav', listener)
  },
  onOpenFolderRequested: callback => {
    const listener = () => callback()
    ipcRenderer.on('beam:open-folder-requested', listener)

    return () => ipcRenderer.removeListener('beam:open-folder-requested', listener)
  },
  onOpenUpdatesRequested: callback => {
    const listener = () => callback()
    ipcRenderer.on('beam:open-updates', listener)

    return () => ipcRenderer.removeListener('beam:open-updates', listener)
  },
  onDeepLink: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:deep-link', listener)

    return () => ipcRenderer.removeListener('beam:deep-link', listener)
  },
  signalDeepLinkReady: () => ipcRenderer.invoke('beam:deep-link-ready'),
  probePluginRepo: payload => ipcRenderer.invoke('beam:plugin:probe', payload),
  installDesktopPlugin: payload => ipcRenderer.invoke('beam:plugin:installDesktop', payload),
  removeDesktopPlugin: payload => ipcRenderer.invoke('beam:plugin:removeDesktop', payload),
  onWindowStateChanged: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:window-state-changed', listener)

    return () => ipcRenderer.removeListener('beam:window-state-changed', listener)
  },
  onFocusSession: callback => {
    const listener = (_event, sessionId) => callback(sessionId)
    ipcRenderer.on('beam:focus-session', listener)

    return () => ipcRenderer.removeListener('beam:focus-session', listener)
  },
  onNotificationAction: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:notification-action', listener)

    return () => ipcRenderer.removeListener('beam:notification-action', listener)
  },
  onNotificationActivate: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:notification-activate', listener)

    return () => ipcRenderer.removeListener('beam:notification-activate', listener)
  },
  onExternalOpenFailed: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:external-open-failed', listener)

    return () => ipcRenderer.removeListener('beam:external-open-failed', listener)
  },
  onPreviewFileChanged: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:preview-file-changed', listener)

    return () => ipcRenderer.removeListener('beam:preview-file-changed', listener)
  },
  onBackendExit: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:backend-exit', listener)

    return () => ipcRenderer.removeListener('beam:backend-exit', listener)
  },
  // Cooperative pool retirement (main → renderer): the pooled backend under
  // `poolKey` is being stopped for a foreground open. Park that scope; do not
  // redial into the slot it vacated.
  onPoolBackendRetiring: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:pool:retiring', listener)

    return () => ipcRenderer.removeListener('beam:pool:retiring', listener)
  },
  // Soft gateway-mode apply finished tearing down the primary backend. Renderer
  // should wipe session lists + re-dial without a window reload.
  onConnectionApplied: callback => {
    const listener = () => callback()
    ipcRenderer.on('beam:connection:applied', listener)

    return () => ipcRenderer.removeListener('beam:connection:applied', listener)
  },
  onPowerResume: callback => {
    const listener = () => callback()
    ipcRenderer.on('beam:power-resume', listener)

    return () => ipcRenderer.removeListener('beam:power-resume', listener)
  },
  // AC ↔ battery transitions; renderers slow their backstop polls on battery.
  getOnBattery: () => ipcRenderer.invoke('beam:power-battery:get'),
  onBatteryChanged: callback => {
    const listener = (_event, onBattery) => callback(Boolean(onBattery))
    ipcRenderer.on('beam:power-battery', listener)

    return () => ipcRenderer.removeListener('beam:power-battery', listener)
  },
  onBootProgress: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:boot-progress', listener)

    return () => ipcRenderer.removeListener('beam:boot-progress', listener)
  },
  // First-launch bootstrap progress -- emitted by the install.ps1 stage
  // runner in main.ts (apps/desktop/electron/bootstrap-runner.ts).
  // Renderer's install overlay subscribes to live events and queries the
  // current snapshot via getBootstrapState() to recover after a devtools
  // reload mid-bootstrap.
  getBootstrapState: () => ipcRenderer.invoke('beam:bootstrap:get'),
  probeLocalBackend: () => ipcRenderer.invoke('beam:local-backend:probe'),
  continueBootstrapLocal: () => ipcRenderer.invoke('beam:bootstrap:continue-local'),
  recycleBackend: profile => ipcRenderer.invoke('beam:backend:recycle', profile),
  resetBootstrap: () => ipcRenderer.invoke('beam:bootstrap:reset'),
  updateHold: {
    recheck: () => ipcRenderer.invoke('beam:update-hold:recheck'),
    quit: () => ipcRenderer.invoke('beam:update-hold:quit'),
    startAnyway: (request: { holdId: string; confirmed: true }) =>
      ipcRenderer.invoke('beam:update-hold:start-anyway', request)
  },
  repairBootstrap: () => ipcRenderer.invoke('beam:bootstrap:repair'),
  cancelBootstrap: () => ipcRenderer.invoke('beam:bootstrap:cancel'),
  onBootstrapEvent: callback => {
    const listener = (_event, payload) => callback(payload)
    ipcRenderer.on('beam:bootstrap:event', listener)

    return () => ipcRenderer.removeListener('beam:bootstrap:event', listener)
  },
  getVersion: () => ipcRenderer.invoke('beam:version'),
  relaunchApp: () => ipcRenderer.invoke('beam:app:relaunch'),
  getMachineProfile: () => ipcRenderer.invoke('beam:machine:profile'),
  getRemoteDisplayReason: () => ipcRenderer.invoke('beam:get-remote-display-reason'),
  uninstall: {
    summary: () => ipcRenderer.invoke('beam:uninstall:summary'),
    run: mode => ipcRenderer.invoke('beam:uninstall:run', { mode }),
    openAppsSettings: () => ipcRenderer.invoke('beam:uninstall:openAppsSettings')
  },
  updates: {
    check: opts => ipcRenderer.invoke('beam:updates:check', opts),
    apply: opts => ipcRenderer.invoke('beam:updates:apply', opts),
    setChannel: name => ipcRenderer.invoke('beam:updates:channel:set', name),
    onProgress: callback => {
      const listener = (_event, payload) => callback(payload)
      ipcRenderer.on('beam:updates:progress', listener)

      return () => ipcRenderer.removeListener('beam:updates:progress', listener)
    },
    takePendingRun: () => ipcRenderer.invoke('beam:updates:metric:take'),
    ackPendingRun: sent => ipcRenderer.invoke('beam:updates:metric:ack', sent),
    onPendingRun: callback => {
      const listener = () => callback()
      ipcRenderer.on('beam:updates:metric:pending', listener)

      return () => ipcRenderer.removeListener('beam:updates:metric:pending', listener)
    }
  },
  desktopMetrics: {
    setEnabled: (on, profile) => ipcRenderer.invoke('beam:desktop-metrics:set-enabled', on, profile),
    takeRendererCrashes: () => ipcRenderer.invoke('beam:desktop-metrics:crash:take'),
    ackRendererCrashes: sent => ipcRenderer.invoke('beam:desktop-metrics:crash:ack', sent)
  },
  themes: {
    fetchMarketplace: id => ipcRenderer.invoke('beam:vscode-theme:fetch', id),
    searchMarketplace: query => ipcRenderer.invoke('beam:vscode-theme:search', query)
  },
  // Find-in-page (Ctrl/Cmd+F): delegates to Electron's
  // webContents.findInPage on the IPC sender's window so a Cmd+F pressed
  // in a secondary session window searches THAT window, not the primary.
  // `onFoundInPage` returns the unsubscribe fn; the renderer wires it via
  // `initFindInPageListener` in store/find-in-page.ts and tears it down
  // when the FindBar unmounts.
  findInPage: (query, options) => ipcRenderer.invoke('beam:find-in-page', query, options),
  stopFindInPage: () => ipcRenderer.invoke('beam:stop-find-in-page'),
  onFoundInPage: callback => {
    const listener = (_event, result) => callback(result)
    ipcRenderer.on('beam:found-in-page', listener)

    return () => ipcRenderer.removeListener('beam:found-in-page', listener)
  },
  // Main-process `before-input-event` forwards Ctrl/Cmd+F here so renderer
  // can open the FindBar even when the GTK compositor has already grabbed
  // the chord at the windowing layer (#81727).
  onOpenFindBarRequested: callback => {
    const listener = () => callback()
    ipcRenderer.on('beam:open-find-bar', listener)

    return () => ipcRenderer.removeListener('beam:open-find-bar', listener)
  }
})
