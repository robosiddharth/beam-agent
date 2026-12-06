import {
  IconAlertCircle,
  IconBrandAirtable,
  IconBrandAsana,
  IconBrandDiscord,
  IconBrandGithub,
  IconBrandGitlab,
  IconBrandGoogleDrive,
  IconBrandIntercom,
  IconBrandNotion,
  IconBrandSentry,
  IconBrandSlack,
  IconBrandStripe,
  IconBrandTelegram,
  IconBrandTrello,
  IconBrandWhatsapp,
  IconBrandZoom,
  IconCalendar,
  IconCheck,
  IconCreditCard,
  IconDatabase,
  IconExternalLink,
  IconHeadset,
  IconKey,
  IconLayersLinked,
  IconLoader2,
  IconMail,
  IconPlug,
  IconRefresh,
  IconSearch,
  IconSquareCheck,
  IconTrash,
  IconUsers,
  IconX
} from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type React from 'react'
import { useCallback, useEffect, useMemo, useState } from 'react'

import {
  type ComposioAccount,
  connectComposioToolkit,
  createComposioLoginSession,
  disconnectComposioAccount,
  getComposioAccounts,
  getComposioStatus,
  getComposioToolkits,
  pollComposioLoginSession,
  setComposioKey
} from '@/api/composio'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from '@/components/ui/dialog'
import { openExternalLink } from '@/lib/external-link'
import { notify } from '@/store/notifications'

const notifySuccess = (message: string) => notify({ kind: 'success', message })
const notifyInfo = (message: string) => notify({ kind: 'info', message })

const notifyError = (err: unknown, fallback = 'An error occurred') =>
  notify({ kind: 'error', message: err instanceof Error ? err.message : fallback })

const CATEGORIES = [
  'All',
  'Communication',
  'Productivity',
  'Developer Tools',
  'CRM & Sales',
  'Finance & Data',
  'Connected'
] as const

type CategoryFilter = (typeof CATEGORIES)[number]

function getAppIcon(slug: string, className = 'w-6 h-6') {
  switch (slug.toLowerCase()) {
    case 'slack':
      return <IconBrandSlack className={className} />

    case 'github':
      return <IconBrandGithub className={className} />

    case 'gmail':
      return <IconMail className={className} />

    case 'googlecalendar':
      return <IconCalendar className={className} />

    case 'googledrive':
      return <IconBrandGoogleDrive className={className} />

    case 'linear':
      return <IconLayersLinked className={className} />

    case 'notion':
      return <IconBrandNotion className={className} />

    case 'jira':
      return <IconSquareCheck className={className} />

    case 'discord':
      return <IconBrandDiscord className={className} />

    case 'hubspot':

    case 'salesforce':
      return <IconUsers className={className} />

    case 'zendesk':
      return <IconHeadset className={className} />

    case 'stripe':
      return <IconBrandStripe className={className} />

    case 'trello':
      return <IconBrandTrello className={className} />

    case 'asana':
      return <IconBrandAsana className={className} />

    case 'zoom':
      return <IconBrandZoom className={className} />

    case 'gitlab':
      return <IconBrandGitlab className={className} />

    case 'airtable':
      return <IconBrandAirtable className={className} />

    case 'whatsapp':
      return <IconBrandWhatsapp className={className} />

    case 'telegram':
      return <IconBrandTelegram className={className} />

    case 'sentry':
      return <IconBrandSentry className={className} />

    case 'intercom':
      return <IconBrandIntercom className={className} />

    case 'quickbooks':
      return <IconCreditCard className={className} />

    case 'snowflake':
      return <IconDatabase className={className} />

    default:
      return <IconPlug className={className} />
  }
}

export function AppsTab() {
  const queryClient = useQueryClient()
  const [selectedCategory, setSelectedCategory] = useState<CategoryFilter>('All')
  const [searchQuery, setSearchQuery] = useState('')

  // Login session polling state
  const [pendingLoginSession, setPendingLoginSession] = useState<{ id: string; url: string; code?: string } | null>(
    null
  )
  const [apiKeyInputOpen, setApiKeyInputOpen] = useState(false)
  const [customApiKey, setCustomApiKey] = useState('')

  // Disconnect confirmation state
  const [accountToDisconnect, setAccountToDisconnect] = useState<ComposioAccount | null>(null)
  const [connectingSlug, setConnectingSlug] = useState<string | null>(null)

  // 1. Check Composio authentication status
  const { data: status, refetch: refetchStatus } = useQuery({
    queryKey: ['composio', 'status'],
    queryFn: getComposioStatus,
    staleTime: 10_000
  })

  const isAuthenticated = Boolean(status?.authenticated && status?.status !== 'invalid_key')

  // 2. Fetch toolkits / apps directory
  const {
    data: toolkitsData,
    isLoading: toolkitsLoading,
    refetch: refetchToolkits
  } = useQuery({
    queryKey: ['composio', 'toolkits'],
    queryFn: () => getComposioToolkits(undefined, false),
    staleTime: 60_000
  })

  // 3. Fetch user's active connected accounts
  const { data: accountsData, refetch: refetchAccounts } = useQuery({
    queryKey: ['composio', 'accounts'],
    queryFn: getComposioAccounts,
    staleTime: 15_000,
    enabled: isAuthenticated
  })

  const accounts = useMemo(() => accountsData?.accounts ?? [], [accountsData])

  const connectedBySlug = useMemo(() => {
    const map = new Map<string, ComposioAccount>()

    for (const acc of accounts) {
      map.set(acc.toolkit_slug.toLowerCase(), acc)
    }

    return map
  }, [accounts])

  // Poll login session if one is active
  useEffect(() => {
    if (!pendingLoginSession) {
      return
    }

    const interval = setInterval(async () => {
      try {
        const [poll, st] = await Promise.all([pollComposioLoginSession(pendingLoginSession.id), getComposioStatus()])

        if (poll.completed || (st.authenticated && st.status === 'active')) {
          setPendingLoginSession(null)
          notifySuccess('Successfully connected to Composio!')
          await Promise.all([refetchStatus(), refetchAccounts(), refetchToolkits()])
        }
      } catch {
        // Continue polling
      }
    }, 2000)

    return () => clearInterval(interval)
  }, [pendingLoginSession, refetchAccounts, refetchStatus, refetchToolkits])

  const handleCheckLoginStatus = useCallback(async () => {
    if (!pendingLoginSession) {
      return
    }

    try {
      const [poll, st] = await Promise.all([pollComposioLoginSession(pendingLoginSession.id), getComposioStatus()])

      if (poll.completed || (st.authenticated && st.status === 'active')) {
        setPendingLoginSession(null)
        notifySuccess('Successfully connected to Composio!')
        await Promise.all([refetchStatus(), refetchAccounts(), refetchToolkits()])
      } else {
        notifyInfo('Browser authorization is still pending. Complete authorization in your browser tab.')
      }
    } catch (err) {
      notifyError(err instanceof Error ? err : new Error(String(err)))
    }
  }, [pendingLoginSession, refetchAccounts, refetchStatus, refetchToolkits])

  // Poll accounts while an app connection is in progress
  useEffect(() => {
    if (!connectingSlug) {
      return
    }

    const interval = setInterval(async () => {
      try {
        const updated = await getComposioAccounts()
        const found = updated.accounts.some(a => a.toolkit_slug.toLowerCase() === connectingSlug.toLowerCase())

        if (found) {
          setConnectingSlug(null)
          notifySuccess(`${connectingSlug.toUpperCase()} connected successfully!`)
          await Promise.all([refetchAccounts(), refetchToolkits()])
        }
      } catch {
        // Continue polling
      }
    }, 2500)

    // Stop polling after 3 minutes if not completed
    const timeout = setTimeout(() => setConnectingSlug(null), 180_000)

    return () => {
      clearInterval(interval)
      clearTimeout(timeout)
    }
  }, [connectingSlug, refetchAccounts, refetchToolkits])

  // Start browser login flow
  const handleStartLogin = useCallback(async () => {
    try {
      const res = await createComposioLoginSession()

      if (res.success && res.login_url) {
        setPendingLoginSession({ id: res.session_id, url: res.login_url, code: res.code })
        openExternalLink(res.login_url)
        notifyInfo('Opened Composio login in your browser. Authorize to continue.')
      } else {
        notifyError(new Error(res.error || 'Failed to start login session'))
      }
    } catch (err) {
      notifyError(err instanceof Error ? err : new Error(String(err)))
    }
  }, [])

  // Save manual API key
  const handleSaveApiKey = useCallback(async () => {
    if (!customApiKey.trim()) {
      return
    }

    try {
      const res = await setComposioKey(customApiKey.trim())

      if (res.success) {
        setApiKeyInputOpen(false)
        setCustomApiKey('')
        notifySuccess('Composio API key saved.')
        await Promise.all([refetchStatus(), refetchAccounts(), refetchToolkits()])
      }
    } catch (err) {
      notifyError(err instanceof Error ? err : new Error(String(err)))
    }
  }, [customApiKey, refetchAccounts, refetchStatus, refetchToolkits])

  // Connect an app
  const handleConnectApp = useCallback(
    async (toolkitSlug: string) => {
      setConnectingSlug(toolkitSlug)

      try {
        const res = await connectComposioToolkit(toolkitSlug)

        if (res.success && res.redirect_url) {
          openExternalLink(res.redirect_url)
          notifyInfo(`Opened authorization for ${toolkitSlug.toUpperCase()} in your browser.`)
        } else {
          setConnectingSlug(null)

          if (!isAuthenticated || res.error?.includes('not authenticated')) {
            notifyInfo(
              `Composio manages 1-click app authorization. Please authorize Composio first (or enter an API key), then ${toolkitSlug.toUpperCase()} will connect.`
            )
            handleStartLogin()
          } else {
            notifyError(new Error(res.error || 'Failed to initiate authorization'))
          }
        }
      } catch (err) {
        setConnectingSlug(null)
        notifyError(err instanceof Error ? err : new Error(String(err)))
      }
    },
    [handleStartLogin, isAuthenticated]
  )

  // Disconnect an app
  const disconnectMutation = useMutation({
    mutationFn: (connectionId: string) => disconnectComposioAccount(connectionId),
    onSuccess: async () => {
      notifySuccess('App disconnected.')
      setAccountToDisconnect(null)
      await Promise.all([refetchAccounts(), refetchToolkits()])
    },
    onError: err => {
      notifyError(err instanceof Error ? err : new Error(String(err)))
    }
  })

  // Filter toolkits
  const toolkits = toolkitsData?.toolkits ?? []

  const filteredToolkits = useMemo(() => {
    return toolkits.filter(tk => {
      const isConnected = connectedBySlug.has(tk.slug.toLowerCase())

      // Category filter
      if (selectedCategory === 'Connected' && !isConnected) {
        return false
      }

      if (selectedCategory !== 'All' && selectedCategory !== 'Connected') {
        if (tk.category.toLowerCase() !== selectedCategory.toLowerCase()) {
          return false
        }
      }

      // Query filter
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim()
        const matchesName = tk.name.toLowerCase().includes(q)
        const matchesSlug = tk.slug.toLowerCase().includes(q)
        const matchesDesc = tk.description.toLowerCase().includes(q)

        if (!matchesName && !matchesSlug && !matchesDesc) {
          return false
        }
      }

      return true
    })
  }, [toolkits, connectedBySlug, selectedCategory, searchQuery])

  return (
    <div className="flex h-full flex-col overflow-y-auto px-6 py-4 space-y-6">
      {/* Composio Header & Status Banner */}
      {!isAuthenticated ? (
        <div className="flex flex-col md:flex-row items-start md:items-center justify-between rounded-xl border border-primary/20 bg-primary/5 p-5 shadow-sm">
          <div className="space-y-1 max-w-xl">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-base text-foreground tracking-tight">Connect with Composio</span>
              <Badge
                className="text-xs font-medium"
                variant={status?.status === 'invalid_key' ? 'destructive' : 'outline'}
              >
                {status?.status === 'invalid_key' ? 'Key Expired / Invalid' : '250+ Integrations'}
              </Badge>
            </div>
            <p className="text-sm text-muted-foreground leading-relaxed">
              {status?.status === 'invalid_key'
                ? 'Your saved Composio API key is invalid or expired. Sign in via browser or paste a fresh API key from your Composio Dashboard.'
                : 'Integrate external services like Slack, GitHub, Gmail, Linear, Jira, Discord, and Notion directly with your Beam agent in 1 click.'}
            </p>
          </div>
          <div className="flex items-center gap-3 mt-4 md:mt-0 shrink-0">
            {pendingLoginSession ? (
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-background border text-sm text-muted-foreground flex-wrap">
                <IconLoader2 className="w-4 h-4 animate-spin text-primary" />
                <span>Waiting for browser login...</span>
                {pendingLoginSession.code && (
                  <span className="font-mono text-xs px-1.5 py-0.5 rounded bg-muted text-foreground font-semibold">
                    Code: {pendingLoginSession.code}
                  </span>
                )}
                <Button className="h-6 px-2 text-xs" onClick={handleCheckLoginStatus} size="sm" variant="outline">
                  Check status
                </Button>
                <Button
                  aria-label="Re-open browser login page"
                  className="h-6 px-2 text-xs"
                  onClick={() => openExternalLink(pendingLoginSession.url)}
                  size="sm"
                  variant="ghost"
                >
                  Re-open
                </Button>
                <Button
                  className="h-6 w-6 p-0 text-muted-foreground hover:text-foreground"
                  onClick={() => setPendingLoginSession(null)}
                  size="sm"
                  variant="ghost"
                >
                  <IconX className="w-3.5 h-3.5" />
                </Button>
              </div>
            ) : (
              <>
                <Button className="text-xs" onClick={() => setApiKeyInputOpen(true)} size="sm" variant="outline">
                  <IconKey className="w-3.5 h-3.5 mr-1.5" />
                  Enter API Key
                </Button>
                <Button onClick={handleStartLogin} size="sm">
                  <IconPlug className="w-4 h-4 mr-1.5" />
                  Connect Composio
                </Button>
              </>
            )}
          </div>
        </div>
      ) : (
        <div className="flex items-center justify-between rounded-lg border bg-card/60 px-4 py-3 text-xs text-muted-foreground">
          <div className="flex items-center gap-2.5">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
            </span>
            <span className="font-medium text-foreground">Composio Connected</span>
            <span className="text-muted-foreground">
              ({accounts.length} active app{accounts.length === 1 ? '' : 's'})
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              className="h-7 text-xs"
              onClick={() => {
                refetchAccounts()
                refetchToolkits()
              }}
              size="sm"
              variant="ghost"
            >
              <IconRefresh className="w-3.5 h-3.5 mr-1" />
              Sync
            </Button>
          </div>
        </div>
      )}

      {/* Search and Category Filters */}
      <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-center justify-between">
        {/* Category Pills */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 sm:pb-0 scrollbar-none">
          {CATEGORIES.map(category => {
            const isSelected = selectedCategory === category

            return (
              <button
                className={`px-3 py-1.5 rounded-full text-xs font-medium transition-colors shrink-0 ${
                  isSelected
                    ? 'bg-primary text-primary-foreground shadow-xs'
                    : 'bg-muted/60 text-muted-foreground hover:bg-muted hover:text-foreground'
                }`}
                key={category}
                onClick={() => setSelectedCategory(category)}
              >
                {category}
                {category === 'Connected' && accounts.length > 0 && (
                  <span className="ml-1.5 px-1.5 py-0.2 rounded-full bg-primary-foreground/20 text-[10px]">
                    {accounts.length}
                  </span>
                )}
              </button>
            )
          })}
        </div>

        {/* Search Bar */}
        <div className="relative w-full sm:w-64 shrink-0">
          <IconSearch className="absolute left-2.5 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
          <input
            className="w-full pl-9 pr-3 py-1.5 text-xs rounded-lg border bg-background text-foreground placeholder:text-muted-foreground focus:outline-hidden focus:ring-1 focus:ring-primary"
            onChange={e => setSearchQuery(e.target.value)}
            placeholder="Search 250+ integrations..."
            type="text"
            value={searchQuery}
          />
          {searchQuery && (
            <button
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              onClick={() => setSearchQuery('')}
            >
              <IconX className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* App Grid */}
      {toolkitsLoading ? (
        <div className="flex flex-col items-center justify-center py-24 space-y-3">
          <IconLoader2 className="w-8 h-8 animate-spin text-primary" />
          <span className="text-sm text-muted-foreground">Loading Composio apps catalog...</span>
        </div>
      ) : filteredToolkits.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 text-center space-y-2">
          <div className="p-3 rounded-full bg-muted/60 text-muted-foreground">
            <IconAlertCircle className="w-6 h-6" />
          </div>
          <h3 className="font-medium text-sm text-foreground">No integrations found</h3>
          <p className="text-xs text-muted-foreground max-w-sm">
            {selectedCategory === 'Connected'
              ? 'You have not connected any apps yet. Choose an app from the directory to connect.'
              : `No apps matching "${searchQuery}" in category ${selectedCategory}.`}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 pb-12">
          {filteredToolkits.map(app => {
            const connectedAccount = connectedBySlug.get(app.slug.toLowerCase())
            const isConnected = Boolean(connectedAccount)
            const isConnecting = connectingSlug === app.slug

            return (
              <div
                className="group flex flex-col justify-between rounded-xl border bg-card p-4.5 transition-all hover:border-primary/40 hover:shadow-xs space-y-4"
                key={app.slug}
              >
                <div className="space-y-3">
                  {/* Card Header: Icon, Name, Category */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border bg-muted/30 text-foreground group-hover:border-primary/30 transition-colors">
                        {getAppIcon(app.slug)}
                      </div>
                      <div>
                        <div className="flex items-center gap-1.5">
                          <h4 className="font-medium text-sm text-foreground leading-tight">{app.name}</h4>
                          {app.popular && (
                            <span className="px-1.5 py-0.2 rounded text-[10px] font-semibold bg-amber-500/10 text-amber-600 dark:text-amber-400">
                              Popular
                            </span>
                          )}
                        </div>
                        <span className="text-[11px] text-muted-foreground">{app.category}</span>
                      </div>
                    </div>

                    {/* Status Badge */}
                    {isConnected ? (
                      <Badge
                        className="border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 gap-1 text-[11px]"
                        variant="outline"
                      >
                        <IconCheck className="w-3 h-3" />
                        Connected
                      </Badge>
                    ) : null}
                  </div>

                  {/* App Description */}
                  <p className="text-xs text-muted-foreground leading-relaxed line-clamp-2">{app.description}</p>
                </div>

                {/* Card Footer: Action */}
                <div className="flex items-center justify-between pt-2 border-t border-border/50 text-xs">
                  {isConnected ? (
                    <>
                      <span className="text-[11px] text-muted-foreground truncate max-w-[150px]">
                        {connectedAccount?.account_name || 'Active account'}
                      </span>
                      <Button
                        className="h-7 text-xs text-destructive hover:text-destructive hover:bg-destructive/10 px-2"
                        onClick={() => setAccountToDisconnect(connectedAccount!)}
                        size="sm"
                        variant="ghost"
                      >
                        <IconTrash className="w-3.5 h-3.5 mr-1" />
                        Disconnect
                      </Button>
                    </>
                  ) : (
                    <>
                      <span className="text-[11px] text-muted-foreground">1-Click OAuth</span>
                      <Button
                        className="h-7 text-xs font-medium"
                        disabled={isConnecting}
                        onClick={() => handleConnectApp(app.slug)}
                        size="sm"
                        variant="outline"
                      >
                        {isConnecting ? (
                          <>
                            <IconLoader2 className="w-3.5 h-3.5 animate-spin mr-1" />
                            Connecting...
                          </>
                        ) : (
                          <>
                            <IconPlug className="w-3.5 h-3.5 mr-1" />
                            Connect
                          </>
                        )}
                      </Button>
                    </>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Manual API Key Dialog */}
      <Dialog onOpenChange={setApiKeyInputOpen} open={apiKeyInputOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Enter Composio API Key</DialogTitle>
            <DialogDescription className="space-y-2">
              <span className="block">
                Paste your Composio user API key (starts with{' '}
                <code className="text-xs bg-muted px-1 py-0.5 rounded">uak_</code>). You can generate or copy one from
                your Composio Dashboard.
              </span>
              <span className="block pt-1">
                <button
                  className="text-xs text-primary underline hover:text-primary/80 inline-flex items-center gap-1 cursor-pointer"
                  onClick={() => openExternalLink('https://dashboard.composio.dev/settings')}
                  type="button"
                >
                  <IconExternalLink className="w-3 h-3" />
                  Open Composio Settings (dashboard.composio.dev/settings)
                </button>
              </span>
            </DialogDescription>
          </DialogHeader>
          <div className="py-2">
            <input
              className="w-full px-3 py-2 text-sm rounded-lg border bg-background text-foreground focus:outline-hidden focus:ring-1 focus:ring-primary font-mono"
              onChange={e => setCustomApiKey(e.target.value)}
              placeholder="uak_..."
              type="password"
              value={customApiKey}
            />
          </div>
          <DialogFooter>
            <Button onClick={() => setApiKeyInputOpen(false)} variant="ghost">
              Cancel
            </Button>
            <Button disabled={!customApiKey.trim()} onClick={handleSaveApiKey}>
              Save Key
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Disconnect Confirmation Dialog */}
      <Dialog onOpenChange={open => !open && setAccountToDisconnect(null)} open={Boolean(accountToDisconnect)}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Disconnect {accountToDisconnect?.toolkit_name}?</DialogTitle>
            <DialogDescription>
              Your Beam agent will no longer be able to read or execute actions in this account. You can reconnect it
              anytime.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:gap-0">
            <Button onClick={() => setAccountToDisconnect(null)} variant="ghost">
              Keep Connected
            </Button>
            <Button
              disabled={disconnectMutation.isPending}
              onClick={() => {
                if (accountToDisconnect) {
                  disconnectMutation.mutate(accountToDisconnect.id)
                }
              }}
              variant="destructive"
            >
              {disconnectMutation.isPending ? 'Disconnecting...' : 'Disconnect'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
