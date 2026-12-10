import { Camera, Film, HardDrive, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { ClipModal } from '../components/ClipModal'
import { ClipItem, StorageStats } from '../types'

interface GalleryPageProps {
  onToast: (msg: string) => void
}

const FILTERS = ['ALL', 'PERSON', 'DOOR', 'MANUAL', 'TIMELAPSE', 'SNAPSHOT'] as const

function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function GalleryPage({ onToast }: GalleryPageProps) {
  const [clips, setClips] = useState<ClipItem[]>([])
  const [storage, setStorage] = useState<StorageStats | null>(null)
  const [filter, setFilter] = useState<string>('ALL')
  const [date, setDate] = useState<string>('')
  const [loading, setLoading] = useState(true)
  const [selected, setSelected] = useState<ClipItem | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const qs = new URLSearchParams()
      if (filter !== 'ALL') qs.set('trigger', filter)
      if (date) qs.set('date', date)
      const res = await api.get<{ clips: ClipItem[]; storage: StorageStats }>(
        `/api/media/clips?${qs.toString()}`
      )
      setClips(res.clips)
      setStorage(res.storage)
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to load recordings')
    } finally {
      setLoading(false)
    }
  }, [filter, date, onToast])

  useEffect(() => {
    load()
  }, [load])

  const handleDelete = async (clip: ClipItem) => {
    try {
      const res = await api.del<{ storage: StorageStats }>(`/api/media/clips/${clip.id}`)
      setClips((prev) => prev.filter((c) => c.id !== clip.id))
      setStorage(res.storage)
      setSelected(null)
      onToast(`Deleted ${clip.filename}`)
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Delete failed')
    }
  }

  return (
    <div className="space-y-4">
      {/* Storage Quota Bar */}
      <div className="border border-hairline bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-xs">
          <div className="flex items-center gap-2 text-txtprimary">
            <HardDrive className="h-4 w-4 text-txtsecondary" />
            <span>ROLLING STORAGE QUOTA</span>
          </div>
          <div className="text-txtsecondary">
            {storage
              ? `${storage.used_gb.toFixed(2)} GB / ${storage.max_gb.toFixed(1)} GB · Auto-cleanup ${storage.retention_days}d`
              : 'Calculating...'}
          </div>
        </div>
        <div className="mt-2.5 h-1.5 w-full bg-void border border-hairline">
          <div
            className="h-full bg-txtprimary transition-all"
            style={{ width: `${storage?.percent ?? 0}%` }}
          />
        </div>
      </div>

      {/* Filters & Date Search */}
      <div className="flex flex-wrap items-center justify-between gap-3 border border-hairline bg-surface p-3">
        <div className="flex flex-wrap items-center gap-1">
          {FILTERS.map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`border px-3 py-1.5 font-mono text-xs tracking-wider transition ${
                filter === f
                  ? 'border-activeborder bg-elevated text-txtprimary'
                  : 'border-transparent text-txtsecondary hover:border-hairline hover:text-txtprimary'
              }`}
            >
              {f}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <input
            type="date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
            className="border border-hairline bg-void px-2.5 py-1.5 font-mono text-xs text-txtprimary focus:border-activeborder focus:outline-none"
          />
          {date && (
            <button
              onClick={() => setDate('')}
              className="border border-hairline px-2 py-1.5 font-mono text-xs text-txtsecondary hover:text-txtprimary"
            >
              CLEAR
            </button>
          )}
          <button
            onClick={load}
            className="flex items-center gap-1.5 border border-hairline bg-void px-2.5 py-1.5 font-mono text-xs text-txtsecondary hover:border-activeborder hover:text-txtprimary"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Media Grid */}
      {loading ? (
        <div className="border border-hairline bg-surface p-12 text-center font-mono text-xs text-txtmuted">
          LOADING ARCHIVE...
        </div>
      ) : clips.length === 0 ? (
        <div className="border border-hairline bg-surface p-12 text-center font-mono text-xs text-txtmuted">
          NO RECORDINGS OR SNAPSHOTS MATCH THIS FILTER
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {clips.map((clip) => (
            <button
              key={clip.id}
              onClick={() => setSelected(clip)}
              className="group overflow-hidden border border-hairline bg-surface text-left transition hover:border-activeborder"
            >
              <div className="relative aspect-video w-full bg-void overflow-hidden">
                <img
                  src={`/api/media/thumb/${clip.id}`}
                  alt={clip.filename}
                  loading="lazy"
                  className="h-full w-full object-cover opacity-90 transition group-hover:scale-[1.02] group-hover:opacity-100"
                />
                <span className="absolute left-2 top-2 border border-hairline bg-void/85 px-1.5 py-0.5 font-mono text-[10px] text-txtprimary">
                  {clip.trigger_type}
                </span>
                <span className="absolute bottom-2 right-2 flex items-center gap-1 border border-hairline bg-void/85 px-1.5 py-0.5 font-mono text-[10px] text-txtsecondary">
                  {clip.media_type === 'snapshot' ? (
                    <>
                      <Camera className="h-3 w-3" /> JPG
                    </>
                  ) : (
                    <>
                      <Film className="h-3 w-3" /> {clip.duration_sec}s
                    </>
                  )}
                </span>
              </div>
              <div className="p-2.5 font-mono">
                <div className="truncate text-xs text-txtprimary">{clip.filename}</div>
                <div className="mt-1 flex items-center justify-between text-[10px] text-txtsecondary">
                  <span>{clip.created_at.replace('T', ' ').slice(0, 19)}</span>
                  <span>{formatSize(clip.size_bytes)}</span>
                </div>
              </div>
            </button>
          ))}
        </div>
      )}

      <ClipModal clip={selected} onClose={() => setSelected(null)} onDelete={handleDelete} />
    </div>
  )
}
