import { Download, Trash2, X } from 'lucide-react'
import { ClipItem } from '../types'

interface ClipModalProps {
  clip: ClipItem | null
  onClose: () => void
  onDelete: (clip: ClipItem) => void
}

function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function ClipModal({ clip, onClose, onDelete }: ClipModalProps) {
  if (!clip) return null

  const fileUrl = `/api/media/file/${clip.id}`
  const downloadUrl = `/api/media/file/${clip.id}?download=true`

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-4xl border border-activeborder bg-surface"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-hairline px-4 py-3">
          <div>
            <div className="font-mono text-xs font-semibold tracking-wider text-txtprimary">
              {clip.filename}
            </div>
            <div className="font-mono text-[11px] text-txtsecondary">
              {clip.trigger_type} · {clip.created_at.replace('T', ' ')} · {formatBytes(clip.size_bytes)}
              {clip.media_type === 'video' ? ` · ${clip.duration_sec}s` : ''}
            </div>
          </div>
          <button
            onClick={onClose}
            className="border border-hairline p-1.5 text-txtsecondary hover:border-activeborder hover:text-txtprimary"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="bg-void">
          {clip.media_type === 'snapshot' ? (
            <img
              src={fileUrl}
              alt={clip.filename}
              className="mx-auto max-h-[70vh] w-full object-contain"
            />
          ) : (
            <video
              src={fileUrl}
              controls
              autoPlay
              playsInline
              className="mx-auto max-h-[70vh] w-full bg-void"
            />
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-hairline px-4 py-3">
          <a
            href={downloadUrl}
            download={clip.filename}
            className="flex items-center gap-1.5 border border-hairline bg-elevated px-3 py-1.5 font-mono text-xs text-txtprimary hover:border-activeborder"
          >
            <Download className="h-3.5 w-3.5" />
            DOWNLOAD
          </a>
          <button
            onClick={() => onDelete(clip)}
            className="flex items-center gap-1.5 border border-sigrec/50 bg-sigrec/10 px-3 py-1.5 font-mono text-xs text-sigrec hover:bg-sigrec/20"
          >
            <Trash2 className="h-3.5 w-3.5" />
            DELETE
          </button>
        </div>
      </div>
    </div>
  )
}
