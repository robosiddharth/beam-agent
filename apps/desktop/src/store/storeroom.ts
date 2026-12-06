import { atom, computed } from 'nanostores'

export type FileCategory = 'document' | 'image' | 'video' | 'audio' | 'code' | 'archive' | 'folder' | 'other'

export interface FileRelationship {
  targetId: string
  targetKind: 'project' | 'task' | 'meeting' | 'email' | 'chat' | 'file'
  title: string
  description?: string
  connectedAt: number
}

export interface FileVersion {
  versionId: string
  timestamp: number
  sizeBytes: number
  author: string
  hash: string
  changeSummary?: string
}

export interface StoreItem {
  id: string
  name: string
  path: string
  parentId: string | null // null for root items
  isDirectory: boolean
  sizeBytes: number
  mimeType: string
  category: FileCategory
  createdAt: number
  updatedAt: number
  isFavorite: boolean
  isTrash: boolean
  trashedAt?: number
  sha256?: string
  tags: string[]
  relationships: FileRelationship[]
  versions: FileVersion[]
  storageProvider: 'local' | 'external_drive' | 's3' | 'r2' | 'gcs'
}

export interface StorageQuota {
  usedBytes: number
  totalBytes: number // e.g., local disk capacity
}

// Empty store items - always start clean with no dummy files or folders
const INITIAL_ITEMS: StoreItem[] = []

// Stores
export const $storeItems = atom<StoreItem[]>(INITIAL_ITEMS)
export const $currentFolderId = atom<string | null>(null) // null = root
export const $selectedItemIds = atom<string[]>([])
export const $activeDetailItemId = atom<string | null>(null)
export const $storeFilter = atom<string>('')
export const $storeActiveCategory = atom<FileCategory | 'all' | 'favorites' | 'trash'>('all')
export const $storeViewMode = atom<'grid' | 'table'>('table')

// Computed Views
export const $visibleStoreItems = computed(
  [$storeItems, $currentFolderId, $storeFilter, $storeActiveCategory],
  (items, folderId, filter, category) => {
    return items.filter(item => {
      // Trash filtering
      if (category === 'trash') {
        return item.isTrash
      }

      if (item.isTrash) {
        return false
      }

      // Favorites filtering
      if (category === 'favorites') {
        if (!item.isFavorite) {
          return false
        }
      } else if (category !== 'all') {
        if (item.category !== category) {
          return false
        }
      } else if (!filter) {
        // In 'all' without search, enforce hierarchy
        if (item.parentId !== folderId) {
          return false
        }
      }

      // Keyword / Semantic search
      if (filter) {
        const query = filter.toLowerCase()
        const matchesName = item.name.toLowerCase().includes(query)
        const matchesTags = item.tags.some(t => t.toLowerCase().includes(query))
        const matchesRel = item.relationships.some(r => r.title.toLowerCase().includes(query))

        return matchesName || matchesTags || matchesRel
      }

      return true
    })
  }
)

export const $activeDetailItem = computed([$storeItems, $activeDetailItemId], (items, id) => {
  return items.find(i => i.id === id) ?? null
})

export const $storeStorageQuota = computed($storeItems, items => {
  const used = items.reduce((acc, curr) => acc + (curr.isTrash ? 0 : curr.sizeBytes), 0)

  return {
    usedBytes: used,
    totalBytes: 512 * 1024 * 1024 * 1024 // 512 GB capacity
  }
})

// Store Operations
export function toggleFavorite(itemId: string) {
  const items = $storeItems.get()
  $storeItems.set(items.map(item => (item.id === itemId ? { ...item, isFavorite: !item.isFavorite } : item)))
}

export function moveToTrash(itemIds: string[]) {
  const idSet = new Set(itemIds)
  const items = $storeItems.get()
  $storeItems.set(items.map(item => (idSet.has(item.id) ? { ...item, isTrash: true, trashedAt: Date.now() } : item)))
  $selectedItemIds.set([])
}

export function restoreFromTrash(itemIds: string[]) {
  const idSet = new Set(itemIds)
  const items = $storeItems.get()
  $storeItems.set(items.map(item => (idSet.has(item.id) ? { ...item, isTrash: false, trashedAt: undefined } : item)))
  $selectedItemIds.set([])
}

export function permanentDelete(itemIds: string[]) {
  const idSet = new Set(itemIds)
  $storeItems.set($storeItems.get().filter(item => !idSet.has(item.id)))
  $selectedItemIds.set([])
}

export function createFolder(name: string, parentId: string | null = $currentFolderId.get()) {
  const newFolder: StoreItem = {
    id: 'folder-' + Math.random().toString(36).substring(2, 9),
    name: name.trim() || 'New Folder',
    path: '/' + name.trim(),
    parentId,
    isDirectory: true,
    sizeBytes: 0,
    mimeType: 'inode/directory',
    category: 'folder',
    createdAt: Date.now(),
    updatedAt: Date.now(),
    isFavorite: false,
    isTrash: false,
    tags: [],
    relationships: [],
    versions: [],
    storageProvider: 'local'
  }

  $storeItems.set([...$storeItems.get(), newFolder])
}

export function renameItem(itemId: string, newName: string) {
  const items = $storeItems.get()
  $storeItems.set(items.map(item => (item.id === itemId ? { ...item, name: newName, updatedAt: Date.now() } : item)))
}

export function addRelationship(itemId: string, rel: Omit<FileRelationship, 'connectedAt'>) {
  const items = $storeItems.get()
  $storeItems.set(
    items.map(item => {
      if (item.id !== itemId) {
        return item
      }

      return {
        ...item,
        relationships: [...item.relationships, { ...rel, connectedAt: Date.now() }]
      }
    })
  )
}
