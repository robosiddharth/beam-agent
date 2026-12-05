import { useStore } from '@nanostores/react'
import { useState } from 'react'

import { Codicon } from '@/components/ui/codicon'
import {
  $activeDetailItem,
  $activeDetailItemId,
  $currentFolderId,
  $selectedItemIds,
  $storeActiveCategory,
  $storeFilter,
  $storeItems,
  $storeStorageQuota,
  $storeViewMode,
  $visibleStoreItems,
  createFolder,
  moveToTrash,
  permanentDelete,
  restoreFromTrash,
  toggleFavorite,
  type FileCategory,
  type StoreItem
} from '@/store/storeroom'

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i]
}

function getFileIcon(item: StoreItem): string {
  if (item.isDirectory) return 'folder'
  if (item.category === 'image') return 'file-media'
  if (item.category === 'video') return 'device-camera-video'
  if (item.category === 'audio') return 'unmute'
  if (item.category === 'code') return 'file-code'
  if (item.mimeType.includes('pdf')) return 'file-pdf'
  if (item.mimeType.includes('sheet') || item.mimeType.includes('excel')) return 'table'
  return 'file'
}

export function BeamStoreRoomPane() {
  const items = useStore($visibleStoreItems)
  const currentFolderId = useStore($currentFolderId)
  const selectedIds = useStore($selectedItemIds)
  const activeCategory = useStore($storeActiveCategory)
  const filter = useStore($storeFilter)
  const viewMode = useStore($storeViewMode)
  const detailItem = useStore($activeDetailItem)
  const quota = useStore($storeStorageQuota)

  const [isCreatingFolder, setIsCreatingFolder] = useState(false)
  const [newFolderName, setNewFolderName] = useState('')

  const handleSelect = (id: string, e: React.MouseEvent) => {
    if (e.ctrlKey || e.metaKey) {
      if (selectedIds.includes(id)) {
        $selectedItemIds.set(selectedIds.filter(i => i !== id))
      } else {
        $selectedItemIds.set([...selectedIds, id])
      }
    } else {
      $selectedItemIds.set([id])
    }
    $activeDetailItemId.set(id)
  }

  const handleDoubleClick = (item: StoreItem) => {
    if (item.isDirectory) {
      $currentFolderId.set(item.id)
      $selectedItemIds.set([])
      $activeDetailItemId.set(null)
    } else {
      $activeDetailItemId.set(item.id)
      if (item.path && window.beamDesktop?.openExternal) {
        void window.beamDesktop.openExternal(item.path)
      }
    }
  }

  const handleCreateFolder = (e: React.FormEvent) => {
    e.preventDefault()
    if (newFolderName.trim()) {
      createFolder(newFolderName.trim())
      setNewFolderName('')
      setIsCreatingFolder(false)
    }
  }

  return (
    <div className="flex h-full w-full bg-[var(--beam-surface-elevated,#151412)] text-(--beam-text-primary) select-none">
      {/* Category & Nav Rail */}
      <div className="w-[200px] min-w-[180px] h-full border-r border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] bg-[var(--beam-surface-sidebar,#1d1b18)] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-3 py-2.5 border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.08))]">
          <div className="flex items-center gap-1.5 font-semibold text-xs text-(--beam-text-primary)">
            <Codicon name="archive" size="13px" className="text-(--beam-accent)" />
            <span>BEAM Store Room</span>
          </div>
          <button
            onClick={() => setIsCreatingFolder(true)}
            className="p-1 rounded text-(--beam-text-muted) hover:text-(--beam-text-primary) hover:bg-[rgba(242,237,228,0.06)]"
            aria-label="New Folder"
          >
            <Codicon name="new-folder" size="13px" />
          </button>
        </div>

        {/* Categories */}
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          <div className="text-[10px] font-semibold tracking-wider uppercase text-(--beam-text-muted) px-2 py-1">
            Library
          </div>
          {[
            { id: 'all', label: 'All Files', icon: 'files' },
            { id: 'favorites', label: 'Starred', icon: 'star' },
            { id: 'document', label: 'Documents', icon: 'file-text' },
            { id: 'image', label: 'Media & Images', icon: 'file-media' },
            { id: 'code', label: 'Code & Scripts', icon: 'file-code' },
            { id: 'trash', label: 'Trash', icon: 'trash' }
          ].map(cat => (
            <button
              key={cat.id}
              onClick={() => {
                $storeActiveCategory.set(cat.id as FileCategory | 'all' | 'favorites' | 'trash')
                $currentFolderId.set(null)
              }}
              className={`w-full flex items-center gap-2 px-2 py-1.5 rounded text-xs transition-colors ${
                activeCategory === cat.id
                  ? 'bg-[rgba(255,176,32,0.12)] text-(--beam-accent) font-medium'
                  : 'text-(--beam-text-secondary) hover:bg-[rgba(242,237,228,0.06)] hover:text-(--beam-text-primary)'
              }`}
            >
              <Codicon name={cat.icon} size="13px" />
              <span>{cat.label}</span>
            </button>
          ))}

          {/* Storage Capacity Bar */}
          <div className="pt-4 px-2">
            <div className="text-[10px] uppercase font-semibold text-(--beam-text-muted) mb-1.5">Storage Quota</div>
            <div className="h-1.5 w-full bg-[rgba(242,237,228,0.08)] rounded-full overflow-hidden">
              <div
                className="h-full bg-(--beam-accent)"
                style={{ width: `${Math.min(100, (quota.usedBytes / (quota.totalBytes || 1)) * 100)}%` }}
              />
            </div>
            <div className="flex justify-between text-[10px] text-(--beam-text-muted) mt-1">
              <span>{formatBytes(quota.usedBytes)} used</span>
              <span>Local Disk</span>
            </div>
          </div>
        </div>
      </div>

      {/* Main Files Browser */}
      <div className="flex-1 flex flex-col h-full min-w-0">
        {/* Toolbar */}
        <div className="flex items-center justify-between px-4 py-2 border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] gap-3">
          <div className="flex items-center gap-2 flex-1 max-w-md">
            {currentFolderId && (
              <button
                onClick={() => $currentFolderId.set(null)}
                className="p-1 rounded text-(--beam-text-muted) hover:text-(--beam-text-primary) hover:bg-[rgba(242,237,228,0.06)]"
                aria-label="Go to root"
              >
                <Codicon name="arrow-left" size="13px" />
              </button>
            )}
            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-[rgba(242,237,228,0.04)] border border-[rgba(242,237,228,0.08)] flex-1 focus-within:border-(--beam-accent)">
              <Codicon name="search" size="12px" className="text-(--beam-text-muted)" />
              <input
                type="text"
                placeholder="Search files, contents, or AI relations..."
                value={filter}
                onChange={e => $storeFilter.set(e.target.value)}
                className="w-full bg-transparent text-xs text-(--beam-text-primary) outline-none placeholder:text-(--beam-text-muted)"
              />
            </div>
          </div>

          {/* Action Buttons */}
          <div className="flex items-center gap-1">
            {selectedIds.length > 0 && (
              <>
                {activeCategory === 'trash' ? (
                  <>
                    <button
                      onClick={() => restoreFromTrash(selectedIds)}
                      className="px-2 py-1 rounded text-xs bg-emerald-950/50 text-emerald-300 border border-emerald-800/50 hover:bg-emerald-900/60"
                    >
                      Restore ({selectedIds.length})
                    </button>
                    <button
                      onClick={() => permanentDelete(selectedIds)}
                      className="px-2 py-1 rounded text-xs bg-rose-950/50 text-rose-300 border border-rose-800/50 hover:bg-rose-900/60"
                    >
                      Delete Forever
                    </button>
                  </>
                ) : (
                  <button
                    onClick={() => moveToTrash(selectedIds)}
                    className="p-1.5 rounded text-rose-400 hover:bg-rose-950/30"
                    aria-label="Move to Trash"
                  >
                    <Codicon name="trash" size="13px" />
                  </button>
                )}
              </>
            )}

            <button
              onClick={() => $storeViewMode.set(viewMode === 'table' ? 'grid' : 'table')}
              className="p-1.5 rounded text-(--beam-text-muted) hover:text-(--beam-text-primary) hover:bg-[rgba(242,237,228,0.06)]"
              aria-label="Toggle View Mode"
            >
              <Codicon name={viewMode === 'table' ? 'layout-grid' : 'list-unordered'} size="13px" />
            </button>
          </div>
        </div>

        {/* Folder Creation Input */}
        {isCreatingFolder && (
          <form onSubmit={handleCreateFolder} className="px-4 py-2 bg-[rgba(255,176,32,0.06)] flex items-center gap-2 border-b border-[rgba(255,176,32,0.2)]">
            <Codicon name="folder" size="14px" className="text-(--beam-accent)" />
            <input
              type="text"
              autoFocus
              placeholder="Folder Name..."
              value={newFolderName}
              onChange={e => setNewFolderName(e.target.value)}
              className="px-2 py-0.5 rounded bg-black/40 border border-[rgba(242,237,228,0.1)] text-xs text-(--beam-text-primary) outline-none focus:border-(--beam-accent)"
            />
            <button type="submit" className="text-xs px-2 py-0.5 bg-(--beam-accent) text-black rounded font-medium">
              Create
            </button>
            <button
              type="button"
              onClick={() => setIsCreatingFolder(false)}
              className="text-xs text-(--beam-text-muted) hover:text-(--beam-text-primary)"
            >
              Cancel
            </button>
          </form>
        )}

        {/* Items View (Table or Grid) */}
        <div className="flex-1 overflow-y-auto">
          {items.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-full text-(--beam-text-muted) text-xs">
              <Codicon name="folder" size="28px" className="mb-2 opacity-40 text-(--beam-accent)" />
              <p>No files in this view</p>
              <p className="text-[11px] opacity-70 mt-0.5">Drag and drop files here or create a new folder.</p>
            </div>
          ) : viewMode === 'grid' ? (
            <div className="grid grid-cols-[repeat(auto-fill,minmax(130px,1fr))] gap-3 p-4">
              {items.map(item => {
                const isSelected = selectedIds.includes(item.id)
                return (
                  <div
                    key={item.id}
                    onClick={e => handleSelect(item.id, e)}
                    onDoubleClick={() => handleDoubleClick(item)}
                    className={`flex flex-col items-center justify-between p-3 rounded-lg border text-center cursor-pointer transition-colors duration-100 group ${
                      isSelected
                        ? 'bg-[rgba(255,176,32,0.12)] border-(--beam-accent) text-(--beam-accent)'
                        : 'border-[var(--beam-border-hairline,rgba(242,237,228,0.06))] hover:bg-[rgba(242,237,228,0.03)] text-(--beam-text-secondary)'
                    }`}
                  >
                    <div className="w-full flex justify-end">
                      <button
                        onClick={e => {
                          e.stopPropagation()
                          toggleFavorite(item.id)
                        }}
                        className={`hover:scale-110 transition-transform ${item.isFavorite ? 'text-(--beam-accent)' : 'opacity-0 group-hover:opacity-60 text-(--beam-text-muted)'}`}
                      >
                        <Codicon name={item.isFavorite ? 'star-full' : 'star-empty'} size="12px" />
                      </button>
                    </div>
                    <Codicon
                      name={getFileIcon(item)}
                      size="32px"
                      className={`my-1 ${item.isDirectory ? 'text-(--beam-accent)' : 'opacity-75'}`}
                    />
                    <span className="truncate w-full text-xs text-(--beam-text-primary) font-medium mt-1">
                      {item.name}
                    </span>
                    <span className="text-[10px] text-(--beam-text-muted) mt-0.5">
                      {item.isDirectory ? 'Folder' : formatBytes(item.sizeBytes)}
                    </span>
                  </div>
                )
              })}
            </div>
          ) : (
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.06))] text-(--beam-text-muted) text-[11px]">
                  <th className="py-2 px-4 font-normal">Name</th>
                  <th className="py-2 px-4 font-normal w-28">Modified</th>
                  <th className="py-2 px-4 font-normal w-24">Size</th>
                  <th className="py-2 px-4 font-normal w-28">Linked Work</th>
                  <th className="py-2 px-4 font-normal w-12 text-center">★</th>
                </tr>
              </thead>
              <tbody>
                {items.map(item => {
                  const isSelected = selectedIds.includes(item.id)
                  return (
                    <tr
                      key={item.id}
                      onClick={e => handleSelect(item.id, e)}
                      onDoubleClick={() => handleDoubleClick(item)}
                      className={`cursor-pointer transition-colors duration-100 border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.04))] ${
                        isSelected
                          ? 'bg-[rgba(255,176,32,0.12)] text-(--beam-accent)'
                          : 'hover:bg-[rgba(242,237,228,0.03)] text-(--beam-text-secondary)'
                      }`}
                    >
                      <td className="py-2 px-4 flex items-center gap-2">
                        <Codicon name={getFileIcon(item)} size="14px" className={item.isDirectory ? 'text-(--beam-accent)' : 'opacity-70'} />
                        <span className="truncate max-w-xs text-(--beam-text-primary) font-medium">{item.name}</span>
                      </td>
                      <td className="py-2 px-4 text-(--beam-text-muted) text-[11px]">
                        {new Date(item.updatedAt).toLocaleDateString([], { month: 'short', day: 'numeric' })}
                      </td>
                      <td className="py-2 px-4 text-(--beam-text-muted) text-[11px]">
                        {item.isDirectory ? '--' : formatBytes(item.sizeBytes)}
                      </td>
                      <td className="py-2 px-4">
                        {item.relationships.length > 0 ? (
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] bg-[rgba(255,176,32,0.1)] text-(--beam-accent) border border-[rgba(255,176,32,0.2)]">
                            <Codicon name="link" size="10px" />
                            {item.relationships.length} links
                          </span>
                        ) : (
                          <span className="text-(--beam-text-muted)/50 text-[11px]">None</span>
                        )}
                      </td>
                      <td className="py-2 px-4 text-center">
                        <button
                          onClick={e => {
                            e.stopPropagation()
                            toggleFavorite(item.id)
                          }}
                          className={`hover:scale-110 transition-transform ${item.isFavorite ? 'text-(--beam-accent)' : 'text-(--beam-text-muted)/40 hover:text-(--beam-text-muted)'}`}
                        >
                          <Codicon name={item.isFavorite ? 'star-full' : 'star-empty'} size="12px" />
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Differentiator Side Pane: Relationship-Based File Inspector */}
      {detailItem && (
        <div className="w-[280px] min-w-[260px] h-full border-l border-[var(--beam-border-hairline,rgba(242,237,228,0.08))] bg-[var(--beam-surface-sidebar,#1d1b18)] flex flex-col p-4 space-y-4 overflow-y-auto">
          <div className="flex items-center justify-between pb-2 border-b border-[var(--beam-border-hairline,rgba(242,237,228,0.08))]">
            <span className="font-semibold text-xs tracking-wider uppercase text-(--beam-text-muted)">File Inspector</span>
            <button
              onClick={() => $activeDetailItemId.set(null)}
              className="text-(--beam-text-muted) hover:text-(--beam-text-primary) p-0.5"
            >
              <Codicon name="close" size="12px" />
            </button>
          </div>

          {/* Quick Header */}
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Codicon name={getFileIcon(detailItem)} size="20px" className="text-(--beam-accent)" />
              <h3 className="font-semibold text-xs text-(--beam-text-primary) truncate">{detailItem.name}</h3>
            </div>
            <p className="text-[11px] text-(--beam-text-muted)">
              {detailItem.isDirectory ? 'Folder' : `${formatBytes(detailItem.sizeBytes)} · ${detailItem.mimeType}`}
            </p>
          </div>

          {/* Relationships View (Differentiator #4) */}
          <div className="space-y-2 pt-2 border-t border-[var(--beam-border-hairline,rgba(242,237,228,0.06))]">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold text-(--beam-accent) flex items-center gap-1">
                <Codicon name="git-merge" size="12px" /> Connected Work
              </span>
              <span className="text-[10px] text-(--beam-text-muted)">{detailItem.relationships.length} items</span>
            </div>

            {detailItem.relationships.length === 0 ? (
              <p className="text-[11px] text-(--beam-text-muted) italic">No relationships mapped yet.</p>
            ) : (
              <div className="space-y-1.5">
                {detailItem.relationships.map((rel, idx) => (
                  <div
                    key={idx}
                    className="p-2 rounded bg-[rgba(242,237,228,0.03)] border border-[rgba(242,237,228,0.06)] text-xs space-y-0.5"
                  >
                    <div className="flex items-center gap-1.5 text-(--beam-text-primary) font-medium">
                      <Codicon
                        name={
                          rel.targetKind === 'project'
                            ? 'project'
                            : rel.targetKind === 'task'
                            ? 'checklist'
                            : rel.targetKind === 'chat'
                            ? 'comment'
                            : 'organization'
                        }
                        size="12px"
                        className="text-(--beam-accent)"
                      />
                      <span className="truncate">{rel.title}</span>
                    </div>
                    <div className="text-[10px] text-(--beam-text-muted) capitalize">
                      {rel.targetKind} connection
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Version History */}
          {detailItem.versions.length > 0 && (
            <div className="space-y-2 pt-2 border-t border-[var(--beam-border-hairline,rgba(242,237,228,0.06))]">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold text-(--beam-text-primary) flex items-center gap-1">
                  <Codicon name="history" size="12px" /> Version History
                </span>
                <span className="text-[10px] text-(--beam-text-muted)">{detailItem.versions.length} versions</span>
              </div>
              <div className="space-y-1.5">
                {detailItem.versions.map(v => (
                  <div
                    key={v.versionId}
                    className="p-2 rounded bg-[rgba(242,237,228,0.02)] border border-[rgba(242,237,228,0.05)] text-xs space-y-0.5"
                  >
                    <div className="flex items-center justify-between font-medium">
                      <span className="text-(--beam-accent)">{v.versionId}</span>
                      <span className="text-[10px] text-(--beam-text-muted)">
                        {new Date(v.timestamp).toLocaleDateString([], { month: 'short', day: 'numeric' })}
                      </span>
                    </div>
                    {v.changeSummary && (
                      <div className="text-[11px] text-(--beam-text-secondary)">{v.changeSummary}</div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Hash & Security info */}
          {detailItem.sha256 && (
            <div className="space-y-1 pt-2 border-t border-[var(--beam-border-hairline,rgba(242,237,228,0.06))] text-[10px] text-(--beam-text-muted)">
              <div>SHA-256 Checksum:</div>
              <div className="font-mono text-[9px] break-all bg-black/40 p-1.5 rounded text-(--beam-text-secondary)">
                {detailItem.sha256}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
