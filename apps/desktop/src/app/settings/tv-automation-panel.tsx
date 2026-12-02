import { useCallback, useEffect, useMemo, useState } from 'react'

import {
  discoverTvDevices,
  dispatchTvAction,
  getTvCatalog,
  listTvDevices,
  pairTvDevice,
  removeTvDevice,
  setActiveTvDevice,
  type TvCatalogEntryDto,
  type TvDeviceDto
} from '@/api/tv'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  AlertTriangle,
  Check,
  ChevronRight,
  ExternalLink,
  Info,
  Loader2,
  Lock,
  Monitor,
  MonitorPlay,
  Play,
  Plus,
  Power,
  RefreshCw,
  Search,
  ShieldLock,
  SlidersHorizontal,
  Trash2,
  Volume2,
  VolumeX,
  Zap
} from '@/lib/icons'
import { notify, notifyError } from '@/store/notifications'

import { ListRow, Pill } from './primitives'

export type TVBrandType = 'lg_webos' | 'samsung_tizen' | 'android_tv' | 'roku' | 'vizio'

export interface TVCatalogItem {
  id: string
  brandName: string
  displayTitle: string
  osProtocol: TVBrandType
  osDisplayName: string
  pairingType: 'pin' | 'screen_prompt' | 'instant'
  pairingInstructions: string
  badgeColor: string
  popularModels: string[]
  keywords: string[]
}

export interface TVDeviceUI {
  id: string
  brand: TVBrandType
  brandName: string
  name: string
  ip: string
  mac?: string
  room?: string
  modelSeries?: string
  pairingType: 'pin' | 'screen_prompt' | 'instant'
  isPaired: boolean
  isActive: boolean
}

interface TVAutomationPanelProps {
  onConfiguredChange?: () => void
}

export const TV_CATALOG: TVCatalogItem[] = [
  {
    id: 'samsung',
    brandName: 'Samsung',
    displayTitle: 'Samsung Smart TV',
    osProtocol: 'samsung_tizen',
    osDisplayName: 'Samsung Tizen OS',
    pairingType: 'screen_prompt',
    pairingInstructions: "A pop-up notification will appear at the top of your TV. Select 'Allow' using your Samsung physical remote.",
    badgeColor: 'bg-blue-500/15 text-blue-400 border-blue-500/30',
    popularModels: [
      'Neo QLED (QN900, QN90, QN85)',
      'OLED Series (S95D, S90D, S95C)',
      'The Frame / The Serif / The Sero',
      'Crystal UHD 4K (CU8000, AU8000)',
      'QLED 4K (Q80C, Q70C, Q60C)'
    ],
    keywords: ['samsung', 'the frame', 'tizen', 'neo qled', 'crystal', 'qled']
  },
  {
    id: 'lg',
    brandName: 'LG',
    displayTitle: 'LG Smart TV (OLED / QNED / NanoCell)',
    osProtocol: 'lg_webos',
    osDisplayName: 'LG webOS',
    pairingType: 'screen_prompt',
    pairingInstructions: "A prompt will appear: 'A device wants to connect to your TV'. Click 'Accept' with your LG Magic Remote.",
    badgeColor: 'bg-red-500/15 text-red-400 border-red-500/30',
    popularModels: [
      'LG OLED G-Series (G4, G3 Gallery Edition)',
      'LG OLED C-Series (C4, C3, C2, C1, CX)',
      'LG OLED B-Series (B4, B3, B2)',
      'LG QNED Mini-LED (QNED90, QNED85)',
      'LG NanoCell & UHD 4K'
    ],
    keywords: ['lg', 'oled', 'webos', 'qned', 'nanocell', 'c3', 'c4', 'g3', 'g4']
  },
  {
    id: 'sony',
    brandName: 'Sony',
    displayTitle: 'Sony Bravia (Google TV / Android TV)',
    osProtocol: 'android_tv',
    osDisplayName: 'Google TV / Android TV',
    pairingType: 'pin',
    pairingInstructions: 'A 6-character code will appear on your Sony screen. Enter it here in Beam to complete pairing.',
    badgeColor: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    popularModels: [
      'Sony Bravia 9 / 8 / 7 (2024 Flagship)',
      'Sony Bravia XR Master Series (A95L, A90K)',
      'Sony Bravia XR OLED (A80L, A80K)',
      'Sony Bravia XR Full Array (X90L, X95L)',
      'Sony 4K LED (X85L, X80L)'
    ],
    keywords: ['sony', 'bravia', 'xr', 'a95l', 'x90l', 'google tv', 'android']
  },
  {
    id: 'tcl_google',
    brandName: 'TCL',
    displayTitle: 'TCL Smart TV (Google TV)',
    osProtocol: 'android_tv',
    osDisplayName: 'Google TV',
    pairingType: 'pin',
    pairingInstructions: 'A 6-character code will appear on your TV screen. Enter it in Beam.',
    badgeColor: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    popularModels: [
      'TCL QM8 / QM7 Mini-LED',
      'TCL Q7 / Q6 QLED 4K',
      'TCL 6-Series (R646 Google Edition)',
      'TCL C-Series (C845, C745 Global)'
    ],
    keywords: ['tcl', 'qm8', 'qm7', 'c845', 'google tv']
  },
  {
    id: 'tcl_roku',
    brandName: 'TCL',
    displayTitle: 'TCL Roku TV',
    osProtocol: 'roku',
    osDisplayName: 'Roku OS',
    pairingType: 'instant',
    pairingInstructions: "Connects instantly over your local Wi-Fi. (Ensure 'Settings → System → Advanced → Control by mobile apps' is enabled).",
    badgeColor: 'bg-purple-500/15 text-purple-400 border-purple-500/30',
    popularModels: [
      'TCL 6-Series Roku TV (R635)',
      'TCL 5-Series Roku TV (S535)',
      'TCL 4-Series Roku TV (S435, S425)'
    ],
    keywords: ['tcl roku', 'roku tv', 'r635', 's535']
  },
  {
    id: 'hisense_google',
    brandName: 'Hisense',
    displayTitle: 'Hisense Smart TV (Google TV)',
    osProtocol: 'android_tv',
    osDisplayName: 'Google TV',
    pairingType: 'pin',
    pairingInstructions: 'A 6-character code will appear on your Hisense screen. Enter it in Beam.',
    badgeColor: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    popularModels: [
      'Hisense U8 Series Mini-LED (U8N, U8K)',
      'Hisense U7 Series 144Hz Gaming (U7N, U7K)',
      'Hisense U6 Series QLED',
      'Hisense A6 Series 4K UHD'
    ],
    keywords: ['hisense', 'u8k', 'u7k', 'u8n', 'uled', 'google tv']
  },
  {
    id: 'roku_brand',
    brandName: 'Roku',
    displayTitle: 'Roku Smart TV / Streaming Stick / Ultra',
    osProtocol: 'roku',
    osDisplayName: 'Roku OS',
    pairingType: 'instant',
    pairingInstructions: 'Connects instantly over your local Wi-Fi without entering pairing codes.',
    badgeColor: 'bg-purple-500/15 text-purple-400 border-purple-500/30',
    popularModels: [
      'Roku Plus Series 4K QLED TV',
      'Roku Select Series 4K Smart TV',
      'Roku Ultra / Ultra LT 4K',
      'Roku Streaming Stick 4K / 4K+',
      'Roku Express 4K+'
    ],
    keywords: ['roku', 'streaming stick', 'roku ultra', 'roku plus']
  },
  {
    id: 'vizio',
    brandName: 'Vizio',
    displayTitle: 'Vizio SmartCast / VIZIO OS',
    osProtocol: 'vizio',
    osDisplayName: 'VIZIO OS (SmartCast)',
    pairingType: 'pin',
    pairingInstructions: 'A 4-digit PIN will appear on your Vizio screen. Enter it in Beam.',
    badgeColor: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
    popularModels: [
      'Vizio Quantum Pro 4K QLED',
      'Vizio OLED Series',
      'Vizio M-Series Quantum',
      'Vizio V-Series 4K UHD'
    ],
    keywords: ['vizio', 'smartcast', 'vizio os', 'm-series', 'v-series']
  },
  {
    id: 'xiaomi',
    brandName: 'Xiaomi',
    displayTitle: 'Xiaomi Smart TV / Mi Box',
    osProtocol: 'android_tv',
    osDisplayName: 'Google TV / Android TV',
    pairingType: 'pin',
    pairingInstructions: 'Enter the 6-character PIN shown on your Xiaomi screen.',
    badgeColor: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    popularModels: [
      'Xiaomi TV S Pro Mini LED',
      'Xiaomi TV Q2 4K QLED',
      'Xiaomi Smart TV X Pro 4K',
      'Mi TV 4A / 4S / 5X Horizon',
      'Xiaomi TV Box S (2nd Gen)'
    ],
    keywords: ['xiaomi', 'mi tv', 'patchwall', 'redmi tv', 'mi box']
  },
  {
    id: 'oneplus',
    brandName: 'OnePlus',
    displayTitle: 'OnePlus TV (Android TV)',
    osProtocol: 'android_tv',
    osDisplayName: 'Android TV (OxygenPlay)',
    pairingType: 'pin',
    pairingInstructions: 'Enter the 6-character PIN shown on your OnePlus TV screen.',
    badgeColor: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    popularModels: [
      'OnePlus TV Q1 / Q1 Pro 4K QLED',
      'OnePlus TV U1S Series (65, 55, 50)',
      'OnePlus TV Y1S Pro 4K'
    ],
    keywords: ['oneplus', 'oneplus tv', 'q1', 'u1s', 'y1s']
  },
  {
    id: 'philips',
    brandName: 'Philips',
    displayTitle: 'Philips Ambilight (Google TV / OLED)',
    osProtocol: 'android_tv',
    osDisplayName: 'Google TV / Android TV',
    pairingType: 'pin',
    pairingInstructions: 'Enter the 6-character PIN shown on your Philips Ambilight screen.',
    badgeColor: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    popularModels: [
      'Philips OLED+ 908 / 907 Ambilight',
      'Philips OLED 808 / 807 Series',
      'Philips The One (PUS8808 Performance)'
    ],
    keywords: ['philips', 'ambilight', 'the one', 'philips oled']
  },
  {
    id: 'google',
    brandName: 'Google',
    displayTitle: 'Google TV Streamer / Chromecast with Google TV',
    osProtocol: 'android_tv',
    osDisplayName: 'Google TV',
    pairingType: 'pin',
    pairingInstructions: 'Enter the 6-character PIN shown on your Google TV screen.',
    badgeColor: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    popularModels: [
      'Google TV Streamer 4K (2024)',
      'Chromecast with Google TV (4K)',
      'Chromecast with Google TV (HD)'
    ],
    keywords: ['google', 'chromecast', 'google tv streamer']
  },
  {
    id: 'nvidia',
    brandName: 'NVIDIA',
    displayTitle: 'NVIDIA Shield TV / Pro',
    osProtocol: 'android_tv',
    osDisplayName: 'Android TV',
    pairingType: 'pin',
    pairingInstructions: 'Enter the 6-character PIN displayed on your Shield TV.',
    badgeColor: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    popularModels: [
      'NVIDIA Shield TV Pro (4K HDR)',
      'NVIDIA Shield TV (Tube)'
    ],
    keywords: ['nvidia', 'shield', 'shield tv', 'shield pro']
  }
]

const DEFAULT_DEVICES: TVDeviceUI[] = []

function mapCatalogEntry(entry: TvCatalogEntryDto): TVCatalogItem {
  return {
    id: entry.id,
    brandName: entry.brand_name,
    displayTitle: entry.display_title,
    osProtocol: entry.os_protocol,
    osDisplayName: entry.os_display_name,
    pairingType: entry.pairing_type,
    pairingInstructions: entry.pairing_instructions,
    badgeColor: entry.badge_color,
    popularModels: entry.popular_models,
    keywords: entry.keywords
  }
}

function mapDeviceDto(dev: TvDeviceDto, catalog: TVCatalogItem[], activeId: string | null, isPaired: boolean): TVDeviceUI {
  const match = catalog.find(c => c.osProtocol === dev.brand)
  return {
    id: dev.id,
    brand: dev.brand,
    brandName: match?.brandName ?? dev.brand,
    name: dev.name,
    ip: dev.ip,
    mac: dev.mac ?? undefined,
    room: dev.room ?? undefined,
    modelSeries: dev.model ?? undefined,
    pairingType: match?.pairingType ?? 'pin',
    isPaired: dev.is_paired ?? isPaired,
    isActive: dev.is_active ?? (activeId ? dev.id === activeId : false)
  }
}

export function TVAutomationPanel({ onConfiguredChange }: TVAutomationPanelProps) {
  const [catalog, setCatalog] = useState<TVCatalogItem[]>(TV_CATALOG)
  const [devices, setDevices] = useState<TVDeviceUI[]>(DEFAULT_DEVICES)
  const [loadingDevices, setLoadingDevices] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [scanning, setScanning] = useState(false)
  const [activeTab, setActiveTab] = useState<'devices' | 'quick_test' | 'catalog'>('devices')
  const [catalogSearch, setCatalogSearch] = useState('')

  // Interactive Pairing Wizard Modal State
  const [pairingModalOpen, setPairingModalOpen] = useState(false)
  const [pairingStep, setPairingStep] = useState<'details' | 'handshake' | 'verified'>('details')
  const [selectedCatalogItem, setSelectedCatalogItem] = useState<TVCatalogItem>(TV_CATALOG[0])
  const [pairingIp, setPairingIp] = useState('')
  const [pairingName, setPairingName] = useState('')
  const [pairingMac, setPairingMac] = useState('')
  const [pairingRoom, setPairingRoom] = useState('living_room')
  const [enteredPin, setEnteredPin] = useState('')
  const [pairingInProgress, setPairingInProgress] = useState(false)

  // Quick Action Test state
  const [testActionRunning, setTestActionRunning] = useState<string | null>(null)
  const [lastActionResult, setLastActionResult] = useState<string | null>(null)

  const refreshDevices = useCallback(async (activeCatalog: TVCatalogItem[]) => {
    const res = await listTvDevices()
    setDevices(res.devices.map(d => mapDeviceDto(d, activeCatalog, res.active_id, true)))
  }, [])

  useEffect(() => {
    let cancelled = false

    const hydrate = async () => {
      setLoadingDevices(true)
      setLoadError(null)
      try {
        const [catalogRes, devicesRes] = await Promise.all([
          getTvCatalog().catch(() => null),
          listTvDevices()
        ])
        if (cancelled) return

        const nextCatalog = catalogRes?.catalog?.length ? catalogRes.catalog.map(mapCatalogEntry) : TV_CATALOG
        setCatalog(nextCatalog)
        setDevices(devicesRes.devices.map(d => mapDeviceDto(d, nextCatalog, devicesRes.active_id, true)))
      } catch (err) {
        if (!cancelled) {
          setLoadError(err instanceof Error ? err.message : 'Failed to load TV devices')
        }
      } finally {
        if (!cancelled) {
          setLoadingDevices(false)
        }
      }
    }

    void hydrate()
    return () => {
      cancelled = true
    }
  }, [])

  const activeDevice = devices.find(d => d.isActive) || devices[0]

  // Filtered TV Catalog for search
  const filteredCatalog = useMemo(() => {
    if (!catalogSearch.trim()) return catalog
    const query = catalogSearch.toLowerCase()
    return catalog.filter(
      item =>
        item.brandName.toLowerCase().includes(query) ||
        item.displayTitle.toLowerCase().includes(query) ||
        item.popularModels.some(m => m.toLowerCase().includes(query)) ||
        item.keywords.some(k => k.toLowerCase().includes(query))
    )
  }, [catalog, catalogSearch])

  const handleScan = useCallback(async () => {
    setScanning(true)
    try {
      const res = await discoverTvDevices(4.0)
      if (res.devices.length > 0) {
        setDevices(prev => {
          const existingIps = new Set(prev.map(d => d.ip))
          const discovered = res.devices
            .filter(d => !existingIps.has(d.ip))
            .map(d => mapDeviceDto(d, catalog, null, false))
          return [...prev, ...discovered]
        })
      }
      notify({
        kind: 'info',
        title: 'Scan Complete',
        message:
          res.count > 0
            ? `Discovered ${res.count} Smart TV${res.count === 1 ? '' : 's'} on your local network.`
            : 'Local Wi-Fi subnet scanned via mDNS & SSDP. If your TV was not auto-detected, connect directly via Connect New TV.'
      })
    } catch (err) {
      notifyError(err, 'Failed to scan local network for TVs')
    } finally {
      setScanning(false)
      onConfiguredChange?.()
    }
  }, [catalog, onConfiguredChange])

  const handleSetActive = async (id: string) => {
    try {
      await setActiveTvDevice(id)
      setDevices(prev =>
        prev.map(d => ({
          ...d,
          isActive: d.id === id
        }))
      )
      notify({
        kind: 'info',
        title: 'Active TV Updated',
        message: `Beam AI agent will now direct entertainment automations to ${devices.find(d => d.id === id)?.name || id}.`
      })
    } catch (err) {
      notifyError(err, 'Failed to set active TV')
    }
  }

  const handleDeleteDevice = async (id: string) => {
    const target = devices.find(d => d.id === id)
    try {
      if (target?.isPaired) {
        await removeTvDevice(id)
      }
      setDevices(prev => {
        const remaining = prev.filter(d => d.id !== id)
        if (remaining.length > 0 && !remaining.some(d => d.isActive)) {
          return remaining.map((d, idx) => (idx === 0 ? { ...d, isActive: true } : d))
        }
        return remaining
      })
      notify({
        kind: 'info',
        title: 'TV Removed',
        message: 'Television removed from vault.'
      })
      onConfiguredChange?.()
    } catch (err) {
      notifyError(err, 'Failed to remove TV')
    }
  }

  // Open Pairing Wizard with selected Catalog Model or Discovered TV
  const startPairingWizard = (catalogItem: TVCatalogItem, prefilledIp = '', prefilledName = '') => {
    setSelectedCatalogItem(catalogItem)
    setPairingIp(prefilledIp || '192.168.1.')
    setPairingName(prefilledName || `${catalogItem.brandName} Smart TV`)
    setPairingMac('')
    setPairingRoom('living_room')
    setEnteredPin('')
    setPairingStep('details')
    setPairingModalOpen(true)
  }

  const executePairing = async (pin?: string) => {
    const res = await pairTvDevice({
      device: pairingIp.trim(),
      pin,
      brand: selectedCatalogItem.osProtocol,
      name: pairingName.trim(),
      room: pairingRoom.trim() || 'living_room'
    })
    if (!res.success) {
      throw new Error(res.message || 'TV pairing failed')
    }
    await refreshDevices(catalog).catch(() => {
      const devId = res.device_id || pairingName.toLowerCase().replace(/[^a-z0-9]/g, '_')
      const newDev: TVDeviceUI = {
        id: devId,
        brand: selectedCatalogItem.osProtocol,
        brandName: selectedCatalogItem.brandName,
        name: pairingName.trim(),
        ip: pairingIp.trim(),
        mac: pairingMac.trim() || undefined,
        room: pairingRoom,
        modelSeries: selectedCatalogItem.popularModels[0] || selectedCatalogItem.displayTitle,
        pairingType: selectedCatalogItem.pairingType,
        isPaired: true,
        isActive: devices.length === 0
      }
      setDevices(prev => [...prev.filter(d => d.id !== newDev.id && d.ip !== newDev.ip), newDev])
    })
    setPairingStep('verified')
    notify({
      kind: 'info',
      title: 'TV Successfully Paired!',
      message: `Mutual credentials verified. ${pairingName.trim()} is ready for silent agent automation.`
    })
    onConfiguredChange?.()
  }

  // Execute Protocol Handshake Step
  const handleInitiatePairing = async () => {
    if (!pairingIp.trim() || !pairingName.trim()) {
      notify({
        kind: 'error',
        title: 'Missing Details',
        message: 'Please provide both a TV Name and IP Address.'
      })
      return
    }

    setPairingInProgress(true)
    try {
      if (selectedCatalogItem.pairingType === 'instant') {
        await executePairing()
      } else {
        setPairingStep('handshake')
      }
    } catch (err) {
      notifyError(err, 'Failed to pair TV')
    } finally {
      setPairingInProgress(false)
    }
  }

  // Finalize after PIN entry or On-screen Accept confirmation
  const handleConfirmPairing = async () => {
    if (selectedCatalogItem.pairingType === 'pin' && !enteredPin.trim()) {
      notify({
        kind: 'error',
        title: 'PIN Required',
        message: 'Please enter the PIN code displayed on your TV screen.'
      })
      return
    }

    setPairingInProgress(true)
    try {
      await executePairing(enteredPin.trim() || undefined)
    } catch (err) {
      notifyError(err, 'Failed to complete TV pairing')
    } finally {
      setPairingInProgress(false)
    }
  }

  const runQuickAction = async (action: string, execute: () => Promise<string>) => {
    setTestActionRunning(action)
    setLastActionResult(null)
    try {
      const result = await execute()
      setLastActionResult(result)
      notify({
        kind: 'info',
        title: 'Command Dispatched',
        message: result
      })
    } catch (err) {
      setLastActionResult(`Error: ${(err as Error).message}`)
    } finally {
      setTestActionRunning(null)
    }
  }

  return (
    <div className="grid gap-3">
      {/* Zero D-Pad Architecture Banner */}
      <div className="rounded-xl border border-primary/20 bg-primary/5 p-3.5">
        <div className="flex items-center gap-2">
          <Zap className="size-4 text-primary" />
          <span className="text-xs font-semibold uppercase tracking-wider text-primary">
            Beam Television Interface Engine (BTIE)
          </span>
          <Pill tone="primary">Zero D-Pad Architecture</Pill>
        </div>
        <p className="mt-1 text-xs text-muted-foreground leading-relaxed">
          High-level intent automation: deep-linking directly into movies, shows, in-app search, and Wake-on-LAN power routines.
          Navigational arrow keys (<code className="text-[0.7rem] bg-background/50 px-1 py-0.5 rounded">UP</code>,{' '}
          <code className="text-[0.7rem] bg-background/50 px-1 py-0.5 rounded">DOWN</code>,{' '}
          <code className="text-[0.7rem] bg-background/50 px-1 py-0.5 rounded">LEFT</code>,{' '}
          <code className="text-[0.7rem] bg-background/50 px-1 py-0.5 rounded">RIGHT</code>) are strictly excluded from the AI
          context to prevent hallucinated navigation trees and guarantee instant, token-efficient execution.
        </p>
      </div>

      {/* Tabs */}
      <div className="flex items-center justify-between gap-2 border-b border-border/50 pb-2">
        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            variant={activeTab === 'devices' ? 'secondary' : 'ghost'}
            onClick={() => setActiveTab('devices')}
            className="text-xs h-7"
          >
            <Monitor className="size-3.5 mr-1" />
            Registered TVs ({devices.length})
          </Button>
          <Button
            size="sm"
            variant={activeTab === 'catalog' ? 'secondary' : 'ghost'}
            onClick={() => setActiveTab('catalog')}
            className="text-xs h-7"
          >
            <Search className="size-3.5 mr-1" />
            Smart TV Catalog ({catalog.length} Brands)
          </Button>
          <Button
            size="sm"
            variant={activeTab === 'quick_test' ? 'secondary' : 'ghost'}
            onClick={() => setActiveTab('quick_test')}
            className="text-xs h-7"
          >
            <SlidersHorizontal className="size-3.5 mr-1" />
            Instant Intent Test Suite
          </Button>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            variant="outline"
            onClick={handleScan}
            disabled={scanning}
            className="text-xs h-7"
          >
            {scanning ? <Loader2 className="size-3 animate-spin mr-1" /> : <RefreshCw className="size-3 mr-1" />}
            Auto-Detect on Wi-Fi
          </Button>
          <Button
            size="sm"
            variant="default"
            onClick={() => startPairingWizard(catalog[0])}
            className="text-xs h-7"
          >
            <Plus className="size-3 mr-1" />
            Connect New TV
          </Button>
        </div>
      </div>

      {/* MAIN VIEW: Registered Devices */}
      {activeTab === 'devices' && (
        loadingDevices ? (
          <div className="flex items-center justify-center gap-2 rounded-xl border border-border/50 bg-background/30 p-8 text-xs text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            Loading connected Smart TVs...
          </div>
        ) : loadError ? (
          <div className="rounded-xl border border-destructive/30 bg-destructive/10 p-4 text-xs text-destructive">
            {loadError}
          </div>
        ) : devices.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border/60 bg-background/30 p-8 text-center">
            <div className="flex size-12 items-center justify-center rounded-full bg-primary/10 text-primary mb-3">
              <Monitor className="size-6" />
            </div>
            <h3 className="text-sm font-semibold text-foreground">No Smart TVs Connected</h3>
            <p className="mt-1 max-w-sm text-xs text-muted-foreground">
              Connect your Smart TV to enable entertainment automations, instant streaming, and voice control.
            </p>
            <div className="mt-4 flex items-center gap-2">
              <Button size="sm" variant="default" onClick={() => startPairingWizard(catalog[0])} className="text-xs">
                <Plus className="size-3.5 mr-1" />
                Connect New TV
              </Button>
              <Button size="sm" variant="outline" onClick={() => setActiveTab('catalog')} className="text-xs">
                <Search className="size-3.5 mr-1" />
                Browse TV Catalog
              </Button>
            </div>
          </div>
        ) : (
          <div className="grid gap-2">
            {devices.map(device => {
              const isTarget = device.isActive
              const catalogItem =
                catalog.find(c => c.brandName.toLowerCase() === device.brandName.toLowerCase()) ||
                catalog.find(c => c.osProtocol === device.brand) ||
                catalog[0]
              return (
                <div
                  key={device.id}
                  className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3 transition ${
                    isTarget
                      ? 'border-primary/40 bg-primary/5'
                      : 'border-border/40 bg-background/50 hover:bg-accent/30'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <div className={`flex size-10 items-center justify-center rounded-lg border ${catalogItem.badgeColor}`}>
                      <Monitor className="size-5" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-medium text-foreground">{device.name}</span>
                        <span className={`text-[0.65rem] px-1.5 py-0.5 rounded border font-medium ${catalogItem.badgeColor}`}>
                          {catalogItem.displayTitle}
                        </span>
                        {device.isPaired ? (
                          <span className="flex items-center gap-1 text-[0.68rem] text-emerald-400 font-medium">
                            <Check className="size-3" />
                            Authenticated
                          </span>
                        ) : (
                          <span className="flex items-center gap-1 text-[0.68rem] text-amber-400 font-medium">
                            <AlertTriangle className="size-3" />
                            Needs Pairing
                          </span>
                        )}
                        {isTarget && (
                          <Pill tone="primary">
                            <Check className="size-2.5 mr-0.5" />
                            Active AI Target
                          </Pill>
                        )}
                      </div>
                      <div className="mt-0.5 flex flex-wrap gap-3 text-[0.7rem] text-muted-foreground">
                        <span>IP: <strong className="text-foreground">{device.ip}</strong></span>
                        {device.mac && <span>MAC (WoL): {device.mac}</span>}
                        {device.room && <span>Room: {device.room}</span>}
                        {device.modelSeries && <span>Model: {device.modelSeries}</span>}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {!device.isPaired && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => startPairingWizard(catalogItem, device.ip, device.name)}
                        className="text-xs h-7 border border-primary/30"
                      >
                        <Lock className="size-3 mr-1" />
                        Pair TV
                      </Button>
                    )}
                    {!isTarget && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleSetActive(device.id)}
                        className="text-xs h-7"
                      >
                        Set Active
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => handleDeleteDevice(device.id)}
                      className="text-xs h-7 text-muted-foreground hover:text-destructive"
                    >
                      <Trash2 className="size-3" />
                    </Button>
                  </div>
                </div>
              )
            })}
          </div>
        )
      )}

      {/* MAIN VIEW: Smart TV Catalog (Non-Technical Brand Browser) */}
      {activeTab === 'catalog' && (
        <div className="grid gap-2.5">
          <div className="flex items-center justify-between gap-3">
            <div className="relative flex-1">
              <Search className="size-3.5 absolute left-2.5 top-2.5 text-muted-foreground" />
              <Input
                placeholder="Search TV brands or models (e.g. Sony Bravia, Samsung The Frame, LG OLED, TCL QM8, Hisense U8, Roku, Xiaomi)..."
                className="pl-8 text-xs h-8"
                value={catalogSearch}
                onChange={e => setCatalogSearch(e.target.value)}
              />
            </div>
            <span className="text-[0.7rem] text-muted-foreground shrink-0">
              Showing {filteredCatalog.length} brand profiles
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            {filteredCatalog.map(item => (
              <div
                key={item.id}
                className="flex flex-col justify-between rounded-xl border border-border/50 bg-background/50 p-3 hover:border-primary/40 hover:bg-accent/20 transition"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-xs text-foreground">{item.displayTitle}</span>
                    <span className={`text-[0.62rem] px-1.5 py-0.5 rounded border font-medium ${item.badgeColor}`}>
                      {item.osDisplayName}
                    </span>
                  </div>
                  <div className="mt-1 text-[0.68rem] text-muted-foreground">
                    Pairing: <strong className="text-foreground capitalize">{item.pairingType.replace('_', ' ')}</strong>
                  </div>
                  <div className="mt-2">
                    <span className="text-[0.65rem] text-muted-foreground block font-medium">Popular Series:</span>
                    <ul className="mt-0.5 space-y-0.5 text-[0.65rem] text-muted-foreground/80 list-disc list-inside">
                      {item.popularModels.slice(0, 3).map((m, i) => (
                        <li key={i} className="truncate">{m}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="mt-3 pt-2 border-t border-border/40 flex justify-end">
                  <Button
                    size="sm"
                    variant="outline"
                    className="text-xs h-7 w-full justify-between"
                    onClick={() => startPairingWizard(item)}
                  >
                    <span>Connect {item.brandName}</span>
                    <ChevronRight className="size-3 text-muted-foreground" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* MAIN VIEW: Instant Intent Test Suite */}
      {activeTab === 'quick_test' && (
        <div className="grid gap-2.5">
          <div className="rounded-lg bg-background/50 p-2.5 text-xs text-muted-foreground">
            Testing against active target:{' '}
            <strong className="text-foreground">{activeDevice?.name || 'None'}</strong> (
            {activeDevice ? activeDevice.brandName : 'None'}) at {activeDevice?.ip || 'N/A'}.
          </div>

          <div className="grid grid-cols-2 gap-2">
            {/* Action 1: Power ON */}
            <div className="flex items-center justify-between rounded-lg border border-border/40 bg-background/40 p-2.5">
              <div>
                <div className="font-medium text-xs">Wake-on-LAN Power ON</div>
                <div className="text-[0.7rem] text-muted-foreground">Broadcast magic packet x3</div>
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={!activeDevice || testActionRunning !== null}
                className="text-xs h-7"
                onClick={() =>
                  runQuickAction('power_on', async () => {
                    const res = await dispatchTvAction({ action: 'power', state: 'on', device: activeDevice?.id })
                    return res.message || `Turned ON ${activeDevice?.name || 'TV'} via Wake-on-LAN.`
                  })
                }
              >
                {testActionRunning === 'power_on' ? (
                  <Loader2 className="size-3 animate-spin mr-1" />
                ) : (
                  <Power className="size-3 mr-1 text-green-400" />
                )}
                Wake
              </Button>
            </div>

            {/* Action 2: Power OFF */}
            <div className="flex items-center justify-between rounded-lg border border-border/40 bg-background/40 p-2.5">
              <div>
                <div className="font-medium text-xs">Power OFF / Standby</div>
                <div className="text-[0.7rem] text-muted-foreground">Discrete shutdown command</div>
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={!activeDevice || testActionRunning !== null}
                className="text-xs h-7"
                onClick={() =>
                  runQuickAction('power_off', async () => {
                    const res = await dispatchTvAction({ action: 'power', state: 'off', device: activeDevice?.id })
                    return res.message || `Turned OFF ${activeDevice?.name || 'TV'}.`
                  })
                }
              >
                {testActionRunning === 'power_off' ? (
                  <Loader2 className="size-3 animate-spin mr-1" />
                ) : (
                  <Power className="size-3 mr-1 text-red-400" />
                )}
                Sleep
              </Button>
            </div>

            {/* Action 3: Deep Link Netflix */}
            <div className="flex items-center justify-between rounded-lg border border-border/40 bg-background/40 p-2.5">
              <div>
                <div className="font-medium text-xs">Play 'Stranger Things'</div>
                <div className="text-[0.7rem] text-muted-foreground">Direct Netflix title ID 80057281</div>
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={!activeDevice || testActionRunning !== null}
                className="text-xs h-7"
                onClick={() =>
                  runQuickAction('play_netflix', async () => {
                    const res = await dispatchTvAction({
                      action: 'play',
                      title_or_link: 'https://www.netflix.com/title/80057281',
                      app: 'netflix',
                      device: activeDevice?.id
                    })
                    return res.message || `Playing 'Stranger Things' on ${activeDevice?.name || 'TV'}.`
                  })
                }
              >
                {testActionRunning === 'play_netflix' ? (
                  <Loader2 className="size-3 animate-spin mr-1" />
                ) : (
                  <Play className="size-3 mr-1 text-red-400" />
                )}
                Launch
              </Button>
            </div>

            {/* Action 4: Deep Link YouTube */}
            <div className="flex items-center justify-between rounded-lg border border-border/40 bg-background/40 p-2.5">
              <div>
                <div className="font-medium text-xs">Play 'Lofi Beats'</div>
                <div className="text-[0.7rem] text-muted-foreground">In-app search deep link URI</div>
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={!activeDevice || testActionRunning !== null}
                className="text-xs h-7"
                onClick={() =>
                  runQuickAction('search_youtube', async () => {
                    const res = await dispatchTvAction({
                      action: 'search',
                      query: 'lofi beats',
                      app: 'youtube',
                      device: activeDevice?.id
                    })
                    return res.message || `Searched for 'lofi beats' inside YouTube on ${activeDevice?.name || 'TV'}.`
                  })
                }
              >
                {testActionRunning === 'search_youtube' ? (
                  <Loader2 className="size-3 animate-spin mr-1" />
                ) : (
                  <Search className="size-3 mr-1 text-red-400" />
                )}
                Search
              </Button>
            </div>

            {/* Action 5: Volume 30 */}
            <div className="flex items-center justify-between rounded-lg border border-border/40 bg-background/40 p-2.5">
              <div>
                <div className="font-medium text-xs">Set Volume 30%</div>
                <div className="text-[0.7rem] text-muted-foreground">Discrete level assignment</div>
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={!activeDevice || testActionRunning !== null}
                className="text-xs h-7"
                onClick={() =>
                  runQuickAction('volume_30', async () => {
                    const res = await dispatchTvAction({ action: 'volume', level: 30, device: activeDevice?.id })
                    return res.message || `Set volume to 30 on ${activeDevice?.name || 'TV'}.`
                  })
                }
              >
                {testActionRunning === 'volume_30' ? (
                  <Loader2 className="size-3 animate-spin mr-1" />
                ) : (
                  <Volume2 className="size-3 mr-1 text-primary" />
                )}
                Set
              </Button>
            </div>

            {/* Action 6: Switch HDMI 2 */}
            <div className="flex items-center justify-between rounded-lg border border-border/40 bg-background/40 p-2.5">
              <div>
                <div className="font-medium text-xs">Switch Input to HDMI 2</div>
                <div className="text-[0.7rem] text-muted-foreground">Discrete port routing</div>
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={!activeDevice || testActionRunning !== null}
                className="text-xs h-7"
                onClick={() =>
                  runQuickAction('input_hdmi2', async () => {
                    const res = await dispatchTvAction({ action: 'input', source: 'HDMI 2', device: activeDevice?.id })
                    return res.message || `Switched ${activeDevice?.name || 'TV'} input to HDMI 2.`
                  })
                }
              >
                {testActionRunning === 'input_hdmi2' ? (
                  <Loader2 className="size-3 animate-spin mr-1" />
                ) : (
                  <MonitorPlay className="size-3 mr-1 text-primary" />
                )}
                Switch
              </Button>
            </div>
          </div>

          {lastActionResult && (
            <div className="rounded-lg border border-primary/30 bg-primary/10 p-2.5 text-xs text-foreground font-mono">
              [Status Verification]: {lastActionResult}
            </div>
          )}
        </div>
      )}

      {/* PAIRING WIZARD MODAL */}
      {pairingModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="w-full max-w-md rounded-2xl border border-border/60 bg-background/95 p-5 shadow-2xl">
            <div className="flex items-center justify-between border-b border-border/50 pb-3">
              <div className="flex items-center gap-2">
                <Monitor className="size-4 text-primary" />
                <span className="font-semibold text-sm">Connect {selectedCatalogItem.brandName} Smart TV</span>
              </div>
              <Pill tone="primary">{selectedCatalogItem.osDisplayName}</Pill>
            </div>

            {/* Step 1: Network & Name Details */}
            {pairingStep === 'details' && (
              <div className="grid gap-3 py-4 text-xs">
                <div>
                  <label className="text-[0.7rem] text-muted-foreground block mb-1">TV Friendly Name</label>
                  <Input
                    className="h-8 text-xs"
                    value={pairingName}
                    onChange={e => setPairingName(e.target.value)}
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="text-[0.7rem] text-muted-foreground block mb-1">IP Address</label>
                    <Input
                      placeholder="192.168.1.100"
                      className="h-8 text-xs"
                      value={pairingIp}
                      onChange={e => setPairingIp(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="text-[0.7rem] text-muted-foreground block mb-1">Room</label>
                    <Input
                      placeholder="living_room"
                      className="h-8 text-xs"
                      value={pairingRoom}
                      onChange={e => setPairingRoom(e.target.value)}
                    />
                  </div>
                </div>
                <div>
                  <label className="text-[0.7rem] text-muted-foreground block mb-1">
                    MAC Address (Optional, for Wake-on-LAN cold wake)
                  </label>
                  <Input
                    placeholder="AA:BB:CC:DD:EE:FF"
                    className="h-8 text-xs"
                    value={pairingMac}
                    onChange={e => setPairingMac(e.target.value)}
                  />
                </div>

                <div className="rounded-lg bg-muted/30 p-2.5 text-[0.7rem] text-muted-foreground flex gap-2 items-start">
                  <Info className="size-3.5 text-primary shrink-0 mt-0.5" />
                  <span>{selectedCatalogItem.pairingInstructions}</span>
                </div>

                <div className="flex justify-end gap-2 pt-2">
                  <Button size="sm" variant="ghost" onClick={() => setPairingModalOpen(false)} className="text-xs h-8">
                    Cancel
                  </Button>
                  <Button
                    size="sm"
                    variant="default"
                    disabled={pairingInProgress}
                    onClick={handleInitiatePairing}
                    className="text-xs h-8"
                  >
                    {pairingInProgress && <Loader2 className="size-3 animate-spin mr-1" />}
                    Next: Initiate Pairing
                  </Button>
                </div>
              </div>
            )}

            {/* Step 2: Handshake (PIN or Prompt Confirmation) */}
            {pairingStep === 'handshake' && (
              <div className="grid gap-3 py-4 text-xs">
                {selectedCatalogItem.pairingType === 'pin' ? (
                  <div>
                    <div className="font-medium text-xs mb-1">Enter On-Screen PIN</div>
                    <p className="text-[0.72rem] text-muted-foreground mb-3">
                      A pairing prompt is currently being displayed on your {selectedCatalogItem.brandName} TV.
                      Please enter the code shown on the screen:
                    </p>
                    <Input
                      placeholder="e.g. 849201"
                      className="h-9 text-center font-mono text-sm tracking-widest uppercase"
                      value={enteredPin}
                      onChange={e => setEnteredPin(e.target.value)}
                    />
                  </div>
                ) : (
                  <div className="rounded-xl border border-primary/30 bg-primary/5 p-4 text-center">
                    <MonitorPlay className="size-8 mx-auto text-primary mb-2 animate-pulse" />
                    <div className="font-semibold text-sm mb-1">Check Your TV Screen</div>
                    <p className="text-xs text-muted-foreground leading-relaxed">
                      Your {selectedCatalogItem.brandName} TV is displaying a connection authorization pop-up.
                      Click <strong className="text-foreground">'Allow'</strong> or <strong className="text-foreground">'Accept'</strong> with
                      your physical TV remote control now.
                    </p>
                  </div>
                )}

                <div className="flex justify-end gap-2 pt-2">
                  <Button size="sm" variant="ghost" onClick={() => setPairingStep('details')} className="text-xs h-8">
                    Back
                  </Button>
                  <Button
                    size="sm"
                    variant="default"
                    disabled={pairingInProgress}
                    onClick={handleConfirmPairing}
                    className="text-xs h-8"
                  >
                    {pairingInProgress && <Loader2 className="size-3 animate-spin mr-1" />}
                    Confirm & Complete Pairing
                  </Button>
                </div>
              </div>
            )}

            {/* Step 3: Verified */}
            {pairingStep === 'verified' && (
              <div className="grid gap-3 py-4 text-center text-xs">
                <div className="size-12 rounded-full bg-emerald-500/20 text-emerald-400 mx-auto flex items-center justify-center">
                  <Check className="size-6" />
                </div>
                <div className="font-semibold text-sm">Pairing Complete & Encrypted!</div>
                <p className="text-xs text-muted-foreground">
                  Credentials for <strong>{pairingName}</strong> are stored in the device vault.
                  Beam AI agent can now issue deep-link commands and wake the TV silently.
                </p>

                <div className="pt-2">
                  <Button
                    size="sm"
                    variant="default"
                    onClick={() => setPairingModalOpen(false)}
                    className="w-full text-xs h-8"
                  >
                    Done
                  </Button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
